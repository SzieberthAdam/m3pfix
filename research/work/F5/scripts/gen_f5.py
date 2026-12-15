"""Build F5 for the FW1.1.1 player: the average bitrate in Track Info (research/investigations/F5.md).

Usage: python -E -P gen_f5.py <stock player> <out patch.json>

Stock: Track Info (show_new_play_info_win, item_view_draw 0x588864) shows eight rows: title, artist, album, genre,
sample rate, bit depth, duration and file size ("%.1fMB", sprintf at 0x588cec); no bitrate.  The decoder's media
information has none either.

F5: the file size row's sprintf goes through f5_size, which appends the average bitrate, "%.1fMB  %ukbps":
  file size (get_file_size of the song's path, info+0) * 8 / duration (info+8, milliseconds), in integer arithmetic:
  s = size >> 7 (128-byte units; a file up to 512 GB), and for a duration under 2^22 ms (70 minutes)
  kbps = (s / ms) * 1024 + ((s % ms) * 1024) / ms, otherwise s / (ms >> 10).
The bitrate is shown only when it is plausible for one file: at most 9/8 of uncompressed stereo PCM at the song's
sample rate (info+0x10, Hz) and bit depth (info+0x14, a byte; 32 when 0).  A cue sheet track has the whole file's
size but only its own duration, so its average is several times too high: it gets the plain size, as in stock.
A zero or 64-bit duration gets the plain size too.

Hook: 0x588cec  item_view_draw, the file size row: jal sprintf -> jal f5_size (the delay slot is the stock nop).
Code: the dead bignum_isqrt (0x6d3ee0, 504 bytes; nothing calls, addresses or points to it).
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

E_SIZE = 0x588cec
SPRINTF, GET_FILE_SIZE = 0xac6c30, 0x53fa88
CAVE = (0x6d3ee0, 0x6d40d8)          # bignum_isqrt
FMT = b'%.1fMB  %ukbps\0'


def gen_cave():
    a = b12.Asm(CAVE[0])
    a.L('f5_size')
    a.addiu('sp', 'sp', -48)
    a.sw('ra', 44, 'sp'); a.sw('s0', 40, 'sp'); a.sw('s1', 36, 'sp')
    a.sw('a0', 20, 'sp'); a.sw('a1', 24, 'sp'); a.sw('a2', 28, 'sp'); a.sw('a3', 32, 'sp')
    a.lw('s0', 0x40, 'fp')                       # item_view_draw's song info
    a.lw('t1', 0xc, 's0')
    a.bnez('t1', 'plain')                        # a duration over 2^32 ms: nothing sensible
    a.lw('t0', 8, 's0')
    a.blez('t0', 'plain')                        # no duration (or over 2^31 ms)
    a.nop()
    a.jal(GET_FILE_SIZE)
    a.lw('a0', 0, 's0')                          # (delay) the song's path
    a.srl('t3', 'v1', 7)
    a.bnez('t3', 'plain')                        # 512 GB or more
    a.srl('t2', 'v0', 7)
    a.sll('t3', 'v1', 25)
    a.or_('t2', 't2', 't3')                      # s = size / 128
    a.lw('t0', 8, 's0')                          # ms (again: the call clobbered t0)
    a.lui('t4', 0x40)                            # 2^22
    a.sltu('t5', 't0', 't4')
    a.beqz('t5', 'long')
    a.nop()
    a.divu('t2', 't0')
    a.mflo('t6')
    a.mfhi('t7')
    a.sll('t6', 't6', 10)
    a.sll('t7', 't7', 10)
    a.divu('t7', 't0')
    a.mflo('t7')
    a.b('ceiling')
    a.addu('s1', 't6', 't7')                     # (delay) kbps
    a.L('long')
    a.srl('t0', 't0', 10)
    a.divu('t2', 't0')
    a.mflo('s1')                                 # kbps
    a.L('ceiling')
    a.lw('t0', 0x10, 's0')                       # sample rate, Hz
    a.lbu('t1', 0x14, 's0')                      # bit depth
    a.bnez('t1', 'bits')
    a.nop()
    a.addiu('t1', 'zero', 32)
    a.L('bits')
    a.mul('t2', 't0', 't1')
    a.sll('t2', 't2', 1)                         # stereo PCM, bit/s
    a.addiu('t3', 'zero', 9)
    a.mul('t2', 't2', 't3')                      # * 9
    a.addiu('t3', 'zero', 8000)
    a.mul('t3', 's1', 't3')                      # kbps * 8000 (= kbps * 1000 * 8)
    a.sltu('t4', 't2', 't3')
    a.bnez('t4', 'plain')                        # more than 9/8 of PCM: a cue sheet track
    a.nop()
    a.lw('a0', 20, 'sp')
    a.la_l('a1', 'fmt')
    a.lw('a2', 28, 'sp')
    a.lw('a3', 32, 'sp')
    a.jal(SPRINTF)
    a.sw('s1', 16, 'sp')                         # (delay) the int after the double
    a.b('ret')
    a.nop()
    a.L('plain')
    a.lw('a0', 20, 'sp'); a.lw('a1', 24, 'sp'); a.lw('a2', 28, 'sp')
    a.jal(SPRINTF)
    a.lw('a3', 32, 'sp')
    a.L('ret')
    a.lw('ra', 44, 'sp'); a.lw('s0', 40, 'sp'); a.lw('s1', 36, 'sp')
    a.jr('ra')
    a.addiu('sp', 'sp', 48)
    a.L('fmt')
    code = a.code()
    return code + FMT + b'\0' * (-len(FMT) % 4), a.lab


def expect(size, ms, sr, bits):
    """None for the plain size, else the kbps f5_size must print."""
    if ms <= 0 or ms >= 1 << 31 or size >> 39:
        return None
    s = size >> 7
    kbps = (s // ms) * 1024 + ((s % ms) * 1024 & 0xffffffff) // ms if ms < 1 << 22 else s // (ms >> 10)
    kbps &= 0xffffffff
    pcm = (sr * (bits or 32) * 2 * 9) & 0xffffffff
    return None if pcm < (kbps * 8000 & 0xffffffff) else kbps


def emulate(img, lab):
    cases = [  # size bytes, duration ms, sample rate, bits, what it is
        (31_457_280, 240_000, 44100, 16, 'FLAC 44.1/16, 4 min'),
        (9_600_000, 240_000, 44100, 16, 'MP3 320 kbps'),
        (300_000_000, 240_000, 44100, 16, 'cue sheet track: the whole file, one track'),
        (3_400_000_000, 4_800_000, 2822400, 1, 'DSD64, 80 min (long)'),
        (70_636_153, 1_014_000, 96000, 24, 'ALAC 96/24, 17 min'),
        (5_000_000_000, 7_000_000, 192000, 24, '5 GB, 117 min'),
        (1000, 0, 44100, 16, 'no duration'),
        (2_000_000, 120_000, 44100, 0, 'no bit depth'),
    ]
    for size, ms, sr, bits, what in cases:
        c = b12.Interp(img)
        info, path, buf = c.alloc(0x40), c.alloc(16), c.alloc(64)
        c.m.w32(info, path); c.m.w32(info + 8, ms); c.m.w32(info + 0xc, 0)
        c.m.w32(info + 0x10, sr); c.m.wb(info + 0x14, bits)
        fp = 0x7fd00000
        c.m.w32(fp + 0x40, info)
        calls = []
        def fsize(cpu):
            assert cpu.r[4] == path
            cpu.r[3] = size >> 32
            return size & 0xffffffff
        def spr(cpu):
            calls.append((cpu.r[4], cpu.m.cstr(cpu.r[5]), cpu.r[6], cpu.r[7], cpu.m.r32(cpu.r[29] + 16)))
            return 0
        c.stubs[GET_FILE_SIZE] = fsize
        c.stubs[SPRINTF] = spr
        c.r[29], c.r[31], c.r[30] = 0x7fe00000, g.RET, fp
        for k in (16, 17): c.r[k] = 0x5a5a0000 + k
        c.r[4:8] = [buf, 0xa160a4, 0x11112222, 0x33334444]
        c.run(lab['f5_size'])
        assert c.r[29] == 0x7fe00000 and c.r[30] == fp and c.r[16] == 0x5a5a0010 and c.r[17] == 0x5a5a0011, what
        assert len(calls) == 1 and calls[0][0] == buf and calls[0][2:4] == (0x11112222, 0x33334444), (what, calls)
        want = expect(size, ms, sr, bits)
        if want is None:
            assert calls[0][1] != FMT[:-1].decode(), (what, calls)
            print(f'  {what}: size only')
        else:
            assert calls[0][1] == FMT[:-1].decode() and calls[0][4] == want, (what, calls, want)
            print(f'  {what}: {want} kbps (exact {size * 8 / ms:.1f})')


def main():
    player, out = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_filesz'] + p['p_offset']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    g.check_dead(stock, ins, segs, CAVE[0], CAVE[1], {CAVE[0]})
    def word(va): return int.from_bytes(stock[va - BASE:va - BASE + 4], 'little')
    assert word(E_SIZE) == 3 << 26 | SPRINTF >> 2, 'jal sprintf'
    assert word(E_SIZE + 4) == 0, 'delay slot nop'
    assert word(E_SIZE - 0xc) == 0x24a560a4 and stock[0xa160a4 - BASE:0xa160a4 - BASE + 7] == b'%.1fMB\0', '"%.1fMB"'
    code, lab = gen_cave()
    assert CAVE[0] + len(code) <= CAVE[1], len(code)
    a = b12.Asm(E_SIZE); a.jal(lab['f5_size']); hook = a.code()
    edits = [(E_SIZE, hook, 'item_view_draw, the file size row: jal sprintf -> jal f5_size'),
             (CAVE[0], code, f'f5_size and its format (cave, {len(code)} bytes)')]
    rng = g.mods_ranges(os.path.join(here, '..', '..', '..', '..', 'src', 'mods.c'))
    own = {(va - BASE, va - BASE + len(c)) for va, c, _ in edits}
    for va, c, _ in edits:
        o = va - BASE
        for a_, b_ in rng:
            assert (a_, b_) in own or not (a_ < o + len(c) and o < b_), f'overlap {va:#x} with {a_ + BASE:#x}'
    img = bytearray(stock)
    for va, c, _ in edits:
        img[va - BASE:va - BASE + len(c)] = c
    img = bytes(img)
    emulate(img, lab)
    spec = {'target': 'usr/project/bin/player', 'id': 'F5', 'description': 'The average bitrate in Track Info',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(c)].hex(),
                       'new': c.hex(), 'note': n} for va, c, n in edits]}
    json.dump(spec, open(out, 'w', newline='\n'), indent=2)
    print('F5', spec['patched_md5'], len(code), 'bytes of code')


if __name__ == '__main__':
    main()
