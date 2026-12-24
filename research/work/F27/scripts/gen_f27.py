"""Build F27 (the lock screen without the playing song, or without its buttons) for the FW1.1.1 player
(research/investigations/F27.md).

Usage (repository root): python -E -P research/work/F27/scripts/gen_f27.py
Writes research/work/F27/patch.json (both bits on) and gen_output.txt.  Checks: the stock words at every site, the cave
query_all_table is dead (no call, branch, address pair, GOT entry, GOT + addiu pair, stored pointer or dynamic symbol),
no overlap with src/mods.c, any other research/work/*/patch.json, B1's lossy sites and the HANDOFF caves; then a short
emulation of ls_status, ls_any and ls_ctrl with the player's own code around them stubbed.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import f27_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402
import gen_b19 as b19                                        # noqa: E402
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
PLAYER = os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F27' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va']) for lo_, hi_ in rs if lo_ < b and a < hi_]
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_LOCKUI\w*\[\] = \{.*?\n\};', '', t, flags=re.S)
    for a, n in [(int(m.group(1), 16), int(m.group(2))) for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
        out += [('src/mods.c', hex(a + BASE)) for lo_, hi_ in rs if lo_ - BASE < a + n and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    sec = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read().split('## Code caves in use', 1)[1]
    for line in sec.split('\n## ', 1)[0].split('\n'):
        if not line.startswith('|') or 'F27' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            a, b = int(m.group(1), 16), int(m.group(2), 16) + 1
            out += [('HANDOFF', hex(a)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


def emulate(log):
    import mipsemu
    ok = True
    lab = A.labels()
    for flags in (0, A.HIDE_SONG, A.HIDE_CTRL, A.HIDE_SONG | A.HIDE_CTRL):
        m = mipsemu.Machine(PLAYER)
        A.apply(m, flags)
        def gps(): m.r[2] = 1                     # playing
        hidden = []
        def dtl(): m.r[2] = 0
        m.stubs[A.GPS] = gps; m.stubs[A.DTL] = dtl
        st = m.call(lab['ls_status']); an = m.call(lab['ls_any'])
        views = [m.malloc(0x120) for _ in range(3)]
        for v in views: m.sw(v + 0x9c, 1)
        fr = m.malloc(0x100)
        m.sw(fr + 0x24, views[0]); m.sw(fr + 0x28, views[1]); m.sw(fr + 0x18, views[2])
        m.r[30] = fr
        m.call(lab['ls_ctrl'])
        m.r[30] = 0
        vis = [m.lw(v + 0x9c) for v in views]
        want_st = 3 if flags & A.HIDE_SONG else 1
        want_an = 3 if flags else 1
        want_vis = [0, 0, 0] if flags & A.HIDE_CTRL else [1, 1, 1]
        good = st == want_st and an == want_an and vis == want_vis
        ok &= good
        log(('ok   ' if good else 'FAIL ') + f'flags {flags:#x}: ls_status {st}, ls_any {an}, buttons visible {vis}')
    return ok


def main():
    stock = open(PLAYER, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            assert dis(stock[va - BASE:va - BASE + 4 * len(want)], va) == want, hex(va)
    log('stock words at the sites: as expected')
    elf = ELFFile(open(PLAYER, 'rb'))
    ins = b19.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['query_all_table']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.CAVE, (hex(z['st_value']), z['st_size'])
    g.check_dead(stock, ins, segs, A.CAVE[0], A.CAVE[1], {A.CAVE[0]})
    assert not b19.check_got(ins, b19.got_words(PLAYER), *A.CAVE)
    assert not [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]]
    log(f'cave query_all_table {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead; {len(ed[-1][1])} of {A.CAVE[1] - A.CAVE[0]} bytes used')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, research/work/*/patch.json, B1's lossy sites, HANDOFF caves")
    for va, new, _, note in ed[:-1]:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)) + f'  ({note})')
    assert emulate(log), 'emulation failed'
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    spec = {'target': 'usr/project/bin/player', 'id': 'F27',
            'description': 'Lock screen: without the playing song (flag 0x10), or with it but without its buttons (0x20); '
                           'the flags word is the first word of the cave (both on here)',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(bytes(fixed)).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(REPO, 'research', 'work', 'F27', 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F27 -> {spec["patched_md5"]}')
    open(os.path.join(REPO, 'research', 'work', 'F27', 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
