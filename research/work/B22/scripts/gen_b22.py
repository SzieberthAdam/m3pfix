"""Build B22 (version 2) for the FW1.1.1 player (research/investigations/B22.md): the new track's cover comes
quickly, with a black cover while it loads, no decode of the cover already on show, and a decode still running at a
track change cancelled.

Usage (repository root): python -E -P research/work/B22/scripts/gen_b22.py [<stock player>] [<out dir>] [--no-emu]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/B22.  Writes <out dir>/patch.json and
gen_output.txt.  The emulation (b22_emu.py checks) runs read_jpeg, load_image (b22_limg) and read_png/small_scale
with the cancel flag, b22_black, load_image_action (same picture, other picture, failed and cancelled loads, B15 off
and on), b22_wait and load_image_callback; the long speed measurement is b22_emu.py's main (measure.txt).

Checks: the stock words at every site, no branch into a replaced site after its first word, nothing outside the
dead "watcher count is" log block branches into it, the cave is dead (no call, branch, lui/addiu pair, GOT entry,
GOT + addiu pair or stored pointer reaches it) and not in the code cave table of research/HANDOFF.md, the .bss data
are past every symbol and inside the zeroed tail of the data segment, no overlap with src/mods.c, any
research/work/*/patch.json or B1's lossy sites.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
import b22_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead, branch_targets, mods_ranges
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4), (0x4936c8, 0x49439f - 0x4936c8)]   # sites + caves
LOGBLOCK = (A.SITE_WAIT2, A.WAIT2_NEXT)                      # the "watcher count is" log block, dead with B22
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def handoff_caves():
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = t.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    out = []
    for line in sec.split('\n'):
        if line.startswith('Still free'): continue                     # the list of free space, not a use
        if 'B22' in line.split('|')[-2:-1][0] if line.startswith('|') else False: continue   # B22's own row
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line):
            out.append((int(m.group(1), 16), int(m.group(2), 16) + 1))
    return out


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed] + [LOGBLOCK]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'B22' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va'], hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    # src/mods.c without B22's own rows (E_COVERFAST, version 1 or 2)
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_COVERFAST\[\] = \{.*?\n\};', '', t, flags=re.S)
    for a, b in [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
                 for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
        out += [('src/mods.c', hex(a + BASE), hex(lo_)) for lo_, hi_ in rs if lo_ - BASE < b and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    for a, b in handoff_caves():                                       # code caves and .bss rows in use
        out += [('HANDOFF cave', hex(a), hex(lo_)) for lo_, hi_ in rs + [(A.DATA, A.SIZE + 4)] if lo_ < b and a < hi_]
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'B22')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
            assert got == want, (hex(va), got)
    log('stock words at the sites: as expected')
    elf = ELFFile(open(player, 'rb'))
    ins = b19.text_instrs(elf)
    for va, new, want, _ in ed[:-1]:
        if va == A.SITE_WAIT2: continue
        assert not g.branch_targets(ins, va + 4, va + len(new), (0, 0)), hex(va)
    # the log block: only its own words branch into it (its skip of the second print); the first word is the
    # branch target of the watcher test (0x4cff48 blez -> 0x4d05b4), which B22's first word keeps
    inner = [x for x in g.branch_targets(ins, LOGBLOCK[0] + 4, LOGBLOCK[1], LOGBLOCK)]
    assert not inner, inner
    into = g.branch_targets(ins, LOGBLOCK[0], LOGBLOCK[0] + 4, LOGBLOCK)
    log(f'log block {LOGBLOCK[0]:#x}-{LOGBLOCK[1]:#x}: reached only at its first word ({into})')
    # the stock words at the "no cover view" site are the start of that log block
    assert dis(stock[0x4cff48 - BASE:0x4cff4c - BASE], 0x4cff48) == ['blez $v0, 0x4d05b4']
    # the cave
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['print_m3u_list']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.CAVE, (hex(z['st_value']), z['st_size'])
    starts = {s['st_value'] for s in sym.values() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]}
    g.check_dead(stock, ins, segs, A.CAVE[0], A.CAVE[1], starts)
    bad = b19.check_got(ins, b19.got_words(player), *A.CAVE)
    assert not bad, bad
    # also the .dynsym: an exported function could be reached from a shared library
    dyn = [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]]
    assert not dyn, dyn
    log(f'cave print_m3u_list {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, '
        f'GOT + addiu pair, stored pointer or dynamic symbol); {len(ed[-1][1])} of {A.CAVE[1] - A.CAVE[0]} bytes used')
    # the data: 16 bytes in the zeroed page tail after .bss (the last page of the data segment), past every symbol
    lo_, hi_ = A.DATA, A.SIZE + 4
    data_seg = [p for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD' and p['p_vaddr'] + p['p_memsz'] <= lo_
                and hi_ <= (p['p_vaddr'] + p['p_memsz'] + 0xfff) & ~0xfff]
    assert data_seg, 'data not in the page tail of the data segment'
    near = [(s.name, hex(s['st_value'])) for s in sym.values() if s['st_value'] < hi_ and lo_ < s['st_value'] + max(s['st_size'], 1)]
    assert not near, near
    log(f'data {lo_:#x}-{hi_ - 1:#x} (b22_cancel, key kind, hash, size): in the zeroed page tail after .bss '
        f'(ends {data_seg[0]["p_vaddr"] + data_seg[0]["p_memsz"]:#x}), no symbol there; HANDOFF lists 0xb29a58- as free')
    ov = overlaps(ed)
    assert not ov, ov
    log('overlap: none with src/mods.c, research/work/*/patch.json, B1\'s lossy sites and caves, HANDOFF caves')
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for va, new, _, note in ed[:-1]:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    lab = A.labels()
    log('cave: ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda kv: kv[1]) if k.startswith('b22')))
    if '--no-emu' not in sys.argv:
        import b22_emu
        ok = b22_emu.checks(log=log)
        assert ok, 'emulation failed'
    spec = {'target': 'usr/project/bin/player', 'id': 'B22',
            'description': 'The new track\'s cover comes quickly: JPEGs decoded at the smallest M/8 size that covers it, '
                           'a black cover while one loads, the cover on show not decoded again (same directory and '
                           'embedded size, or same folder picture), a running decode cancelled at a track change, '
                           'no late load of an earlier track',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + B22 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
