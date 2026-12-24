"""Build B21 for the FW1.1.1 player (research/investigations/B21.md): no burst of noise after an MP3 seek.

Usage (repository root): python -E -P research/work/B21/scripts/gen_b21.py [<stock player>] [<out dir>] [--no-emu]
       [--extra=<file.mp3>,<its ffmpeg f32le decode>]   (one more MP3 for the seek emulation, e.g. the owner's)
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/B21.  Writes <out dir>/patch.json and
gen_output.txt; the emulation (b21_emu.py) makes its synthetic test files in research/work/B21/tmp with ffmpeg.

Checks: the stock words at every site, no branch into a replaced word other than a site's first, the cave is dead
(no call, branch, lui/addiu pair, GOT entry, GOT + addiu pair or stored pointer reaches it) and not in the code
cave table of research/HANDOFF.md, no overlap with src/mods.c, any research/work/*/patch.json or B1's lossy sites.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
import b21_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead, branch_targets, mods_ranges
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4), (0x4936c8, 0x49439f - 0x4936c8)]   # sites + caves
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def handoff_caves():
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = t.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    out = []
    for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', sec):
        out.append((int(m.group(1), 16), int(m.group(2), 16) + 1))
    return out


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'B21' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va'], hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    for a, b in g.mods_ranges(os.path.join(REPO, 'src', 'mods.c')):
        out += [('src/mods.c', hex(a + BASE), hex(lo_)) for lo_, hi_ in rs if lo_ - BASE < b and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    for a, b in handoff_caves():
        out += [('HANDOFF cave', hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'B21')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
            assert got == want, (hex(va), got)
    elf = ELFFile(open(player, 'rb'))
    ins = b19.text_instrs(elf)
    # no branch lands inside a replaced site after its first word (the old mute words 0x91c340-0x91c35c may be
    # reached by nothing but the stock code before 0x91c360, which now jumps over them)
    for va, new, want, _ in ed[:3]:
        assert not g.branch_targets(ins, va + 4, va + len(new), (0, 0)), hex(va)
    inner = [x for x in g.branch_targets(ins, 0x91c340, 0x91c360, (0, 0)) if not 0x91c330 <= int(x[0], 16) < 0x91c360]
    assert not inner, inner
    # the cave: the whole of id3tag_set_track
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['id3tag_set_track']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.CAVE
    starts = {s['st_value'] for s in sym.values() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]}
    g.check_dead(stock, ins, segs, A.CAVE[0], A.CAVE[1], starts)
    bad = b19.check_got(ins, b19.got_words(player), *A.CAVE)
    assert not bad, bad
    log(f'cave id3tag_set_track {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, '
        f'GOT + addiu pair or pointer); {len(ed[3][1])} of {A.CAVE[1] - A.CAVE[0]} bytes used')
    ov = overlaps(ed)
    assert not ov, ov
    log('overlap: none with src/mods.c, research/work/*/patch.json, B1\'s lossy sites and caves, HANDOFF caves')
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for va, new, _, note in ed:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    if '--no-emu' not in sys.argv:
        import b21_emu
        ex = [a.split('=', 1)[1].split(',') for a in sys.argv if a.startswith('--extra=')]
        ok = b21_emu.emulate(player, os.path.join(out_dir, 'tmp'), extra=tuple(ex[0]) if ex else None, log=log)
        assert ok, 'emulation failed'
    spec = {'target': 'usr/project/bin/player', 'id': 'B21',
            'description': 'No burst of noise after an MP3 seek: the frames decoded without their bit reservoir '
                           'are silenced, then the sound fades in',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + B21 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
