"""Build B15 for the FW1.1.1 player: a placeholder cover that says the embedded cover was too large
(research/investigations/B15.md).

Usage: python -E -P gen_b15.py <stock player> <out patch.json>

Stock: the MP4 reader (mov_read_udta_string, 0x8cf928) skips a covr picture larger than 0x180000 bytes (1.5 MiB)
and prints "pic data too large!"; the song then has no inner cover, the Now Playing screen looks for a picture
file in the folder (get_out_side_cover), and without one it shows the theme's default cover: nothing tells the
owner that the song does have a cover.

B15 (a flag in .bss, and a placeholder picture that m3pfix copies to the player, PLACEHOLDER below):
  1. 0x8cf958  mov_read_udta_string, the "pic data too large!" print: jalr t9 -> jal b15_big.  b15_big sets
               BIG = 1 when the picture is really larger than 1.5 MiB (s3 > 0x180000; the same print also
               follows a skip by the reader's own flag), then jumps to t9 (the print, ra already set).
  2. 0x4b42e4  copy_code_info: jal print_media_info -> jal b15_info
  3. 0x4bc1b8  decoding: jal print_media_info -> jal b15_info.  Both run for the song being played, after its
               file is open: b15_info sets TRACK = BIG and BIG = 0, then jumps to print_media_info.
  4. 0x4d1d54  load_image_action, "none inner cover": jal get_out_side_cover -> jal b15_outside.
               b15_outside calls get_out_side_cover; when it finds no picture and TRACK is set, it returns
               PLACEHOLDER, which the stock code then loads like a picture file of the folder (the large
               cover and the 68-pixel one).  The returned path is never freed (it belongs to the image map).
  5. 0x4d1d94  load_image_action, the folder picture's load: jal load_image -> jal b15_load.
               get_out_side_cover falls back to a picture of the folder (the owner's album.jpg), so step 4 is
               not reached when the folder has any picture; a large progressive JPEG there fails to load
               (load_image = -1).  b15_load calls load_image; when it fails and TRACK is set, it stores
               PLACEHOLDER in load_image_action's path variable (0x70($fp)), so that the second load (the
               68-pixel cover) takes it too, and loads it with the same arguments.
A missing placeholder file only makes load_image fail, and the stock default cover is shown.
"""
import hashlib
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(here, '..', '..', 'B12', 'scripts'))
import gen_cue_folder as g
import gen_b12 as b12
from elftools.elf.elffile import ELFFile

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
le, hi, lo = g.le, g.hi, g.lo

E_BIG, E_INFO1, E_INFO2, E_OUTSIDE, E_LOAD = 0x8cf958, 0x4b42e4, 0x4bc1b8, 0x4d1d54, 0x4d1d94
PRINT_MEDIA_INFO, GET_OUT_SIDE_COVER, LOAD_IMAGE = 0x4b9348, 0x453dbc, 0x64627c
CAVE2 = 0x683b10                       # b15_load, after the other functions in the same cave
LIMIT = 0x180000
CAVE = (0x683a70, 0x683bc4)            # show_view_pager_test: no caller, no pointer (checked below)
BIG, TRACK = 0xb29a28, 0xb29a2c        # .bss page tail (zero at start)
PLACEHOLDER = b'/usr/project/res/m3pfix_cover_too_large.png\0'


def gen_cave():
    a = b12.Asm(CAVE[0])
    # b15_big: s3 = the picture's size; t9 = the print (keep it: PIC code computes $gp from t9)
    a.L('b15_big')
    a.lui('t0', (LIMIT + 1) >> 16)
    a.ori('t0', 't0', (LIMIT + 1) & 0xffff)
    a.slt('t0', 's3', 't0')
    a.bnez('t0', 'big_print')
    a.addiu('t1', 'zero', 1)
    a.lui('t0', hi(BIG))
    a.sw('t1', lo(BIG), 't0')
    a.L('big_print')
    a.jr('t9')
    a.nop()
    # b15_info: TRACK = BIG; BIG = 0; then print_media_info with the caller's arguments
    a.L('b15_info')
    a.lui('t0', hi(BIG))
    a.lw('t1', lo(BIG), 't0')
    a.sw('zero', lo(BIG), 't0')
    a.lui('t0', hi(TRACK))
    a.j(PRINT_MEDIA_INFO)
    a.sw('t1', lo(TRACK), 't0')
    # b15_outside(dir_key): get_out_side_cover, or the placeholder after a skipped cover
    a.L('b15_outside')
    a.addiu('sp', 'sp', -24)
    a.sw('ra', 20, 'sp')
    a.jal(GET_OUT_SIDE_COVER)
    a.nop()
    a.bnez('v0', 'out_ret')
    a.lui('t0', hi(TRACK))
    a.lw('t0', lo(TRACK), 't0')
    a.beqz('t0', 'out_ret')
    a.nop()
    a.la_l('v0', 'path')
    a.L('out_ret')
    a.lw('ra', 20, 'sp')
    a.jr('ra')
    a.addiu('sp', 'sp', 24)
    a.L('path')
    code = a.code()
    code += PLACEHOLDER + b'\0' * (-len(PLACEHOLDER) % 4)
    return code, a.lab


def gen_load(path_va):
    a = b12.Asm(CAVE2)
    a.L('b15_load')
    a.addiu('sp', 'sp', -40)
    a.sw('ra', 36, 'sp')
    a.sw('a1', 24, 'sp')
    a.sw('a2', 28, 'sp')
    a.sw('a3', 32, 'sp')
    a.lw('t0', 40 + 16, 'sp')                # the caller's fifth argument
    a.sw('t0', 20, 'sp')
    a.jal(LOAD_IMAGE)
    a.sw('t0', 16, 'sp')                     # (delay) passed on
    a.beqz('v0', 'ret')                      # loaded
    a.lui('t0', hi(TRACK))
    a.lw('t0', lo(TRACK), 't0')
    a.beqz('t0', 'ret')                      # failed, but no skipped cover: as stock
    a.lui('a0', hi(path_va))
    a.addiu('a0', 'a0', lo(path_va))
    a.sw('a0', 0x70, 'fp')                   # load_image_action's path: the 68-pixel load takes it too
    a.lw('a1', 24, 'sp')
    a.lw('a2', 28, 'sp')
    a.lw('a3', 32, 'sp')
    a.lw('t0', 20, 'sp')
    a.jal(LOAD_IMAGE)
    a.sw('t0', 16, 'sp')
    a.L('ret')
    a.lw('ra', 36, 'sp')
    a.jr('ra')
    a.addiu('sp', 'sp', 40)
    return a.code(), a.lab


def hook(va, target):
    a = b12.Asm(va)
    a.jal(target)
    return a.code()


def emulate(img, lab):
    u = lambda x: x & 0xffffffff
    PRINT = 0x7f300000
    # b15_big: sets BIG only above the limit, then the print with its argument
    for size, want in ((LIMIT + 1, 1), (2985012, 1), (LIMIT, 0), (0x100, 0)):
        c = b12.Interp(img)
        calls = []
        c.stubs[PRINT] = lambda cpu: calls.append(cpu.r[4]) or 0
        c.r[29], c.r[31] = 0x7fe00000, g.RET     # run directly: Interp.call would overwrite s3
        c.r[4], c.r[19], c.r[25] = 0x1234, size, PRINT   # a0, s3 (the picture's size), t9 (the print)
        c.run(lab['b15_big'])
        assert c.r[19] == size and c.r[25] == PRINT and c.r[29] == 0x7fe00000, 's3, t9, sp kept'
        assert c.m.r32(BIG) == want and calls == [0x1234], (size, c.m.r32(BIG), calls)
    # b15_info: TRACK = BIG, BIG = 0, print_media_info gets the arguments
    for big in (0, 1):
        c = b12.Interp(img)
        c.m.w32(BIG, big); c.m.w32(TRACK, 1 - big)
        got = []
        c.stubs[PRINT_MEDIA_INFO] = lambda cpu: got.append((cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7])) or 5
        v = c.call(lab['b15_info'], 1, 2, 3, 4)
        assert c.m.r32(TRACK) == big and c.m.r32(BIG) == 0 and got == [(1, 2, 3, 4)] and v == 5, (big, got)
    # b15_load: a failed folder picture with TRACK set is replaced by the placeholder
    for first_ok, track in ((True, 1), (False, 0), (False, 1)):
        c = b12.Interp(img)
        c.m.w32(TRACK, track)
        fp = 0x7fd00000
        c.m.w32(fp + 0x70, 0x51000000)
        loads = []
        def stub(cpu):
            loads.append((cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7], cpu.m.r32(cpu.r[29] + 16)))
            return 0 if (first_ok or len(loads) == 2) else u(-1)
        c.stubs[LOAD_IMAGE] = stub
        c.r[29], c.r[31], c.r[30] = 0x7fe00000, g.RET, fp
        c.m.w32(0x7fe00000 + 16, 0x77)                        # the caller's fifth argument
        c.r[4:8] = [0x51000000, 0x52000000, 314, 314]
        c.run(lab['b15_load'])
        v = c.r[2]
        assert c.r[29] == 0x7fe00000 and c.r[30] == fp, 'sp, fp kept'
        assert loads[0] == (0x51000000, 0x52000000, 314, 314, 0x77), loads
        if first_ok or not track:
            assert len(loads) == 1 and c.m.r32(fp + 0x70) == 0x51000000, (first_ok, track, loads)
            assert v == (0 if first_ok else u(-1)), hex(v)
        else:
            ph = c.m.cstr(loads[1][0])
            assert len(loads) == 2 and ph == PLACEHOLDER[:-1].decode() and loads[1][1:] == loads[0][1:], loads
            assert c.m.r32(fp + 0x70) == loads[1][0] and v == 0, hex(v)
    # b15_outside
    for found, track, want in ((0x50000000, 1, 0x50000000), (0x50000000, 0, 0x50000000), (0, 0, 0), (0, 1, 'path')):
        c = b12.Interp(img)
        c.m.w32(TRACK, track)
        keys = []
        c.stubs[GET_OUT_SIDE_COVER] = lambda cpu: keys.append(cpu.r[4]) or found
        v = c.call(lab['b15_outside'], 0x60000000)
        assert keys == [0x60000000], keys
        if want == 'path':
            assert c.m.cstr(v) == PLACEHOLDER[:-1].decode(), hex(v)
        else:
            assert v == want, (found, track, hex(v))


def main():
    player, out = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    g.check_dead(stock, ins, segs, CAVE[0], CAVE[1], {CAVE[0]})
    bad = g.check_bss_unused(ins, BIG, TRACK + 4)
    assert not bad, bad
    def word(va): return int.from_bytes(stock[va - BASE:va - BASE + 4], 'little')
    def jal(t): return 3 << 26 | (t >> 2) & 0x03ffffff
    assert word(E_BIG) == 0x0320f809, 'jalr t9 (the print)'
    assert word(E_BIG + 4) & 0xffff0000 == 0x24840000, 'delay slot: addiu a0,a0,<"pic data too large! ">'
    assert word(0x8cf928) == 0x3c020018 and word(0x8cf92c) == 0x24420001 and word(0x8cf930) == 0x0262102a, \
        'the 1.5 MiB test on s3 (lui v0,0x18; addiu v0,v0,1; slt v0,s3,v0)'
    assert word(E_INFO1) == jal(PRINT_MEDIA_INFO) and word(E_INFO2) == jal(PRINT_MEDIA_INFO)
    assert word(E_OUTSIDE) == jal(GET_OUT_SIDE_COVER)
    code, lab = gen_cave()
    assert CAVE[0] + len(code) <= CAVE2, len(code)
    code2, lab2 = gen_load(lab['path'])
    assert CAVE2 + len(code2) <= CAVE[1], len(code2)
    lab.update(lab2)
    assert word(E_LOAD) == jal(LOAD_IMAGE) and word(E_LOAD - 0xc) == 0x8fc40070, 'load_image_action: lw a0,0x70(fp); ...; jal load_image'
    edits = [(E_BIG, hook(E_BIG, lab['b15_big']), 'mov_read_udta_string: jalr t9 (the "pic data too large!" print) -> jal b15_big'),
             (E_INFO1, hook(E_INFO1, lab['b15_info']), 'copy_code_info: jal print_media_info -> jal b15_info'),
             (E_INFO2, hook(E_INFO2, lab['b15_info']), 'decoding: jal print_media_info -> jal b15_info'),
             (E_OUTSIDE, hook(E_OUTSIDE, lab['b15_outside']), 'load_image_action: jal get_out_side_cover -> jal b15_outside'),
             (CAVE[0], code, f'b15_big, b15_info, b15_outside and the placeholder path (cave, {len(code)} bytes)'),
             (E_LOAD, hook(E_LOAD, lab['b15_load']), 'load_image_action: jal load_image (the folder picture) -> jal b15_load'),
             (CAVE2, code2, f'b15_load (cave, {len(code2)} bytes)')]
    rng = g.mods_ranges(os.path.join(here, '..', '..', '..', '..', 'src', 'mods.c'))
    own = {(va - BASE, va - BASE + len(c)) for va, c, _ in edits}   # this mod's own rows, once it is in src/mods.c
    for va, c, _ in edits:
        o = va - BASE
        for a_, b_ in rng:
            assert (a_, b_) in own or not (a_ < o + len(c) and o < b_), f'overlap {va:#x} with {a_ + BASE:#x}'
    img = bytearray(stock)
    for va, c, _ in edits:
        img[va - BASE:va - BASE + len(c)] = c
    img = bytes(img)
    emulate(img, lab)
    spec = {'target': 'usr/project/bin/player', 'id': 'B15',
            'description': 'A placeholder cover says that the embedded cover was too large (over 1.5 MB)',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'placeholder': PLACEHOLDER[:-1].decode(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(c)].hex(),
                       'new': c.hex(), 'note': n} for va, c, n in edits]}
    json.dump(spec, open(out, 'w', newline='\n'), indent=2)
    print('B15', spec['patched_md5'], {k: hex(v) for k, v in lab.items() if k.startswith('b15')})


if __name__ == '__main__':
    main()
