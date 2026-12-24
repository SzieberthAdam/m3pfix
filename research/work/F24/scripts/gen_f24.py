"""Build F24 (ping-pong scrolling of texts that do not fit) for the FW1.1.1 player (research/investigations/F24.md).

Usage (repository root): python -E -P research/work/F24/scripts/gen_f24.py [<stock player>] [<out dir>] [--no-emu]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/F24.  Writes <out dir>/patch.json (mask 15, all
parts on) and gen_output.txt.  m3pfix writes the same bytes with its own mask word (the last word of the cave).

Checks: the stock words at both sites, no branch into the second word of the walk site, the cave is dead (no call,
branch, lui/addiu pair, GOT entry, GOT + addiu pair, stored pointer or dynamic symbol reaches it) and listed as free
in research/HANDOFF.md, the .bss data are past every symbol and inside the zeroed tail of the data segment, no overlap
with src/mods.c, any research/work/*/patch.json, B1's lossy sites or the code caves in use; then the emulation.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
import f24_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead, branch_targets
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]    # B1's sites that only B1 may change
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def handoff_caves():
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = t.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    out = []
    for line in sec.split('\n'):
        if not line.startswith('|') or 'F24' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            out.append((int(m.group(1), 16), int(m.group(2), 16) + 1))
    return out


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed] + [(A.DATA, A.DATA_END)]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F24' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va'], hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_MARQUEE\w*\[\] = \{.*?\n\};', '', t, flags=re.S)
    for a, b in [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
                 for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
        out += [('src/mods.c', hex(a + BASE), hex(lo_)) for lo_, hi_ in rs if lo_ - BASE < b and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    for a, b in handoff_caves():
        out += [('HANDOFF cave', hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'F24')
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
    assert not g.branch_targets(ins, A.SITE_WALK + 4, A.SITE_WALK + 8, (0, 0)), 'branch into the walk site'
    log('no branch into the second word of the walk site')
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['delete_all_song_list']
    assert z['st_value'] < A.CAVE[0] and A.CAVE[1] == z['st_value'] + z['st_size'], (hex(z['st_value']), z['st_size'])
    starts = {s['st_value'] for s in sym.values() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]}
    g.check_dead(stock, ins, segs, z['st_value'], A.CAVE[1], starts | {z['st_value']})
    bad = b19.check_got(ins, b19.got_words(player), z['st_value'], A.CAVE[1])
    assert not bad, bad
    dyn = [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if z['st_value'] <= s['st_value'] < A.CAVE[1]]
    assert not dyn, dyn
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    assert '| rest of `delete_all_song_list` 0x493e68–0x49439f | F24' in t   # was listed as free before F24
    z2 = sym['print_m3u_list']
    assert z2['st_value'] < A.CAVE2[0] and A.CAVE2[1] == z2['st_value'] + z2['st_size'], (hex(z2['st_value']), z2['st_size'])
    g.check_dead(stock, ins, segs, z2['st_value'], A.CAVE2[1], {z2['st_value']})
    assert not b19.check_got(ins, b19.got_words(player), z2['st_value'], A.CAVE2[1])
    assert '| rest of `print_m3u_list` 0x522710–0x5228b7 | F24' in t
    log(f'cave print_m3u_list {A.CAVE2[0]:#x}-{A.CAVE2[1]:#x}: dead, the F24 row in HANDOFF (free before, after B22); {len(ed[1 if False else -2][1])} bytes used')
    z3 = sym['query_all_table']
    assert z3['st_value'] < A.CAVE3[0] and A.CAVE3[1] == z3['st_value'] + z3['st_size']
    g.check_dead(stock, ins, segs, z3['st_value'], A.CAVE3[1], {z3['st_value']})
    log(f'cave query_all_table {A.CAVE3[0]:#x}-{A.CAVE3[1]:#x}: dead; {len(ed[-4][1])} bytes used')
    z4 = sym['print_db_list']
    assert z4['st_value'] < A.CAVE4[0] and A.CAVE4[1] == z4['st_value'] + z4['st_size'], (hex(z4['st_value']), z4['st_size'])
    g.check_dead(stock, ins, segs, z4['st_value'], A.CAVE4[1], {z4['st_value']})
    assert not b19.check_got(ins, b19.got_words(player), z4['st_value'], A.CAVE4[1])
    log(f'cave print_db_list {A.CAVE4[0]:#x}-{A.CAVE4[1]:#x}: dead (after F26); {len(ed[-3][1])} bytes used')
    log(f'cave delete_all_song_list {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, GOT + '
        f'addiu pair, stored pointer or dynamic symbol), the F24 row in HANDOFF (free before); {len(ed[-1][1])} of {A.CAVE[1] - A.CAVE[0]} '
        'bytes used')
    lo_, hi_ = A.DATA, A.DATA_END
    data_seg = [p for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD' and p['p_vaddr'] + p['p_memsz'] <= lo_
                and hi_ <= (p['p_vaddr'] + p['p_memsz'] + 0xfff) & ~0xfff]
    assert data_seg, 'data not in the page tail of the data segment'
    near = [(s.name, hex(s['st_value'])) for s in sym.values() if s['st_value'] < hi_ and lo_ < s['st_value'] + max(s['st_size'], 1)]
    assert not near, near
    log(f'data {lo_:#x}-{hi_ - 1:#x} (tick, seen, timer, pending, walk count, 16-entry table): in the zeroed page tail '
        f'after .bss (ends {data_seg[0]["p_vaddr"] + data_seg[0]["p_memsz"]:#x}), no symbol there')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, research/work/*/patch.json, B1's lossy sites, HANDOFF caves")
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for va, new, _, note in ed[:-4]:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    lab = A.labels()
    log('cave: ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda kv: kv[1]) if k.startswith('f24')))
    if '--no-emu' not in sys.argv:
        import f24_emu
        ok = f24_emu.checks(log=log)
        assert ok, 'emulation failed'
    spec = {'target': 'usr/project/bin/player', 'id': 'F24',
            'description': 'Texts that do not fit scroll ping-pong (start 3 s, 25 px/s, end 1.5 s): Now Playing title '
                           'and artist, Song info rows, file browser rows, other text fields (mask word, all on here)',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed],
            'letterbar_off': {k: {'va': hex(va), 'file_offset': hex(va - BASE), 'on': on.hex(), 'off': off.hex()}
                              for k, (va, on, off) in A.letterbar_off_words().items()},
            'letterbar_off_note': "m3pfix's Slider block, letter bar off (F9's LB word): the name box ends 12 px before "
                                  "the row's right edge (stock) and a moved row is blitted up to the slider column, x 336"}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F24 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
