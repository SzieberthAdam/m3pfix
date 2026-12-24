"""Build F26 (instant lock screen: Home item 9 and a fourth Settings row) for the FW1.1.1 player
(research/investigations/F26.md).

Usage (repository root): python -E -P research/work/F26/scripts/gen_f26.py [<stock player>] [<out dir>] [--no-emu]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/F26.  Writes <out dir>/patch.json (all three
groups, English "Lock screen" in all 11 table fields; every edit has its "group") and gen_output.txt.  The home table
words of the slot that holds item 9 are not in patch.json: m3pfix's home_write writes them (f26_asm.HOME_BLOCKS).

Checks: the stock words at the in-place sites and the stock code of the two rewritten ranges, no branch from outside
into a rewritten range, the strings and the title_with_tools data the code uses, print_db_list is dead (no call,
branch, lui/addiu pair, GOT entry, GOT + addiu pair, stored pointer or dynamic symbol), no overlap with src/mods.c,
any other research/work/*/patch.json, B1's lossy sites, the code caves in use (HANDOFF), the F24 caves and the areas
F25 uses (print_audio_cue_list, .bss 0xb29c00-0xb29dff); then the emulation.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
import f26_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead, branch_targets
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
DATA_DELTA = 0x410000                                       # .data: file = VA - 0x410000
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]
F24_CAVES = [(0x493e68, 0x4943a0), (0x522710, 0x5228b8), (0xb29a68, 0xb29c00)]
F25_AREAS = [(0x516e48, 0x516e48 + 1460), (0xb29c00, 0xb29e00)]
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def handoff_caves():
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = t.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    out = []
    for line in sec.split('\n'):
        if not line.startswith('|') or 'F26' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            out.append((int(m.group(1), 16), int(m.group(2), 16) + 1))
    return out


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        d = os.path.join(REPO, 'research', 'work', p)
        if p == 'F26' or not os.path.isdir(d): continue
        for f in sorted(os.listdir(d)):
            if not (f.startswith('patch') and f.endswith('.json')): continue
            for e in json.load(open(os.path.join(d, f))).get('edits', []):
                a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
                out += [(p + '/' + f, e['va'], hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_LOCK\w*\[\] = \{.*?\n\};', '', t, flags=re.S)   # F26's own rows
    for a, b in [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
                 for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
        out += [('src/mods.c', hex(a + BASE), hex(lo_)) for lo_, hi_ in rs if lo_ - BASE < b and a < hi_ - BASE]
    named = [('B1 lossy', a, a + n) for a, n in B1_LOSSY] + [('HANDOFF cave', a, b) for a, b in handoff_caves()]
    named += [('F24', a, b) for a, b in F24_CAVES] + [('F25', a, b) for a, b in F25_AREAS]
    # home tables (m3pfix's home_write) and the empty-slot stub
    named += [('home table', t_, t_ + 36) for t_ in A.HOME_TABLES] + [('home stub', 0x530b28, 0x530b3c)]
    for name, a, b in named:
        out += [(name, hex(a), hex(lo_)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


def cstr_at(img, va):
    o = va - BASE
    return img[o:img.index(b'\0', o)]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'F26')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    groups = {k: A.edits(k) for k in A.GROUPS}
    ed = [e for k in A.GROUPS for e in groups[k]]

    # stock words and code
    for va, new, want, _ in ed:
        if want is not None:
            got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
            assert got == want, (hex(va), got)
    t = dis(stock[A.T0 - BASE:A.TEND - BASE], A.T0)
    assert t[0] == 'sw $zero, 0x30($fp)' and t[3] == 'jal 0x54565c' and t[-1] == 'sw $v0, 0x30($fp)' and len(t) == 50, t
    assert dis(stock[A.TEND - BASE:A.TEND - BASE + 4], A.TEND) == ['lw $v0, 0x5c($fp)']
    b = dis(stock[A.B0 - BASE:A.BEND - BASE], A.B0)
    assert b[0] == 'lw $v0, 0x3c($fp)' and b[1] == 'lw $v0, 0x84($v0)' and b[-1] == 'nop' and len(b) == 30, b
    assert dis(stock[A.BEND - BASE:A.BEND - BASE + 8], A.BEND) == ['lw $v1, 0x40($fp)', 'lw $v0, 0x20($fp)']
    assert dis(stock[0x56c618 - BASE:0x56c61c - BASE], 0x56c618) == ['nop']
    log('stock words at the sites and the stock code of the two rewritten ranges: as expected')
    assert cstr_at(stock, A.S_TOOL) == b'tool' and cstr_at(stock, A.S_SETTINGS) == b'settings'
    o = A.TITLE_WITH_TOOLS - DATA_DELTA
    tw = [int.from_bytes(stock[o + 4 * k:o + 4 * k + 4], 'little') for k in range(4)]
    assert [cstr_at(stock, x) for x in tw] == [b'update_ml', b'play_settings', b'sys_settings', b'tool'], tw
    for t_, k in zip(A.HOME_TABLES, range(3)):
        assert int.from_bytes(stock[t_ - BASE:t_ - BASE + 4], 'little') == (0x5ad6b4, 0x5adc54, 0x5ae060)[k]
    log('strings "tool", "settings", title_with_tools (update_ml, play_settings, sys_settings, tool), home tables: as expected')

    elf = ELFFile(open(player, 'rb'))
    ins = b19.text_instrs(elf)
    for lo_, hi_ in [(A.T0, A.TEND), (A.B0, A.BEND)]:
        bt = g.branch_targets(ins, lo_ + 4, hi_, (lo_, hi_))
        assert not bt, ('branch into a rewritten range', bt)
    # the in-place range starts are reached only by falling through
    assert not g.branch_targets(ins, A.T0, A.T0 + 4, (0, 0)) and not g.branch_targets(ins, A.B0, A.B0 + 4, (0, 0))
    bt614 = g.branch_targets(ins, 0x56c614, 0x56c61c, (0, 0))
    assert sorted(x[0] for x in bt614) == ['0x56c594', '0x56c5b4', '0x56c5fc', '0x56c60c'], bt614
    log('no branch from outside into the rewritten title and bitmap ranges; 0x56c614 is reached from 0x56c594 and '
        '0x56c5b4 (rows other than 0..4), 0x56c618 from the tool block (0x56c5fc, 0x56c60c)')

    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['print_db_list']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.CAVE, (hex(z['st_value']), z['st_size'])
    starts = {s['st_value'] for s in sym.values() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]}
    g.check_dead(stock, ins, segs, A.CAVE[0], A.CAVE[1], starts | {A.CAVE[0]})
    bad = b19.check_got(ins, b19.got_words(player), A.CAVE[0], A.CAVE[1])
    assert not bad, bad
    dyn = [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]]
    assert not dyn, dyn
    used = groups['home'][0][0] + len(groups['home'][0][1]) - A.CAVE[0]
    log(f'cave print_db_list {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, GOT + addiu '
        f'pair, stored pointer or dynamic symbol); {used} of {A.CAVE[1] - A.CAVE[0]} bytes used')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, research/work/*/patch*.json, B1's lossy sites, HANDOFF caves, F24, F25 "
        '(print_audio_cue_list, .bss 0xb29c00-0xb29dff), the home tables and the empty-slot stub')

    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for k in A.GROUPS:
        n = sum(len(e[1]) for e in groups[k])
        log(f'group {k.upper()}: {len(groups[k])} site(s), {n} bytes')
        for va, new, _, _ in groups[k]:
            log(f'  {va:#x} (file {va - BASE:#x}), {len(new)} bytes')
    log(f'table {A.TABLE:#x} (file {A.TABLE_OFF:#x}), {A.NLANG} fields of {A.FIELD} bytes; f26_title {A.TITLE_FN:#x}')
    log('home item 9 blocks (table words for the slot): ' + ', '.join(f'{k} {v:#x}' for k, v in A.HOME_BLOCKS.items()))
    log(f'paths: {A.PATH96} at {A.HOME_BASE + 0x38:#x}, {A.PATH52} at {A.P52_VA:#x}')
    for k in A.GROUPS:
        for va, new, _, _ in groups[k]:
            if k == 'common':
                new = new[:A.TABLE - A.TITLE_FN]
            elif k == 'home':
                new = new[:0x38]
            log(f'{va:#x}:')
            for i, s in enumerate(dis(new, va)):
                if s != 'nop' or va not in (A.T0, A.B0):
                    log(f'    {va + 4 * i:#x}: {s}')
    if '--no-emu' not in sys.argv:
        import f26_emu
        ok = f26_emu.checks(log=log)
        assert ok, 'emulation failed'
    spec = {'target': 'usr/project/bin/player', 'id': 'F26',
            'description': 'Instant lock screen: Home item 9 (three code blocks; the slot table words are written by '
                           'm3pfix home_write) and a fourth Settings row (Lock screen; the factory tool row becomes '
                           'row 5). Three groups: common (f26_title and the 11 x 48-byte title table, needed by both), '
                           'home, settings. Table here: "Lock screen" in all 11 places.',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'home_blocks': {k: hex(v) for k, v in A.HOME_BLOCKS.items()},
            'table': {'va': hex(A.TABLE), 'file_offset': hex(A.TABLE_OFF), 'fields': A.NLANG, 'field_bytes': A.FIELD},
            'files': {A.PATH96: 'research/work/F26/m3pfix_lock96.png', A.PATH52: 'research/work/F26/m3pfix_lock52.png'},
            'edits': [{'group': k, 'va': hex(va), 'file_offset': hex(va - BASE),
                       'orig': stock[va - BASE:va - BASE + len(new)].hex(), 'new': new.hex(), 'note': note}
                      for k in A.GROUPS for va, new, _, note in groups[k]]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F26 (all groups) -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
