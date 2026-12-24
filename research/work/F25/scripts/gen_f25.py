"""Build F25 (date and time formats on the display) for the FW1.1.1 player (research/investigations/F25.md).

Usage (repository root): python -E -P research/work/F25/scripts/gen_f25.py [<stock player>] [<out dir>] [--no-emu]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/F25.  Writes <out dir>/patch.json (the factory
settings block: stock-looking times, follow the player's 24-hour switch, stock date lines) and gen_output.txt.
m3pfix writes the same bytes with its own settings block (the first 296 bytes of the cave; f25_asm.settings_block).

Checks: the PLT names, the stock words at every site, no branch into a displaced word (or into toolbar_format_time
after its entry), the cave is dead (no call, branch, lui/addiu pair, GOT entry, GOT + addiu pair, stored pointer or
dynamic symbol reaches print_audio_cue_list) and not a code cave in use in research/HANDOFF.md, the .bss data are past
every symbol, inside the zeroed tail of the data segment and in the free range 0xb29c00-0xb29dff, no overlap with
src/mods.c, any research/work/*/patch.json, B1's lossy sites or the HANDOFF caves; then the emulation.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
import f25_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead, branch_targets
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]    # B1's sites that only B1 may change
FREE_BSS = (0xb29c00, 0xb29e00)
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def handoff_caves():
    t = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = t.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    out = []
    for line in sec.split('\n'):
        if not line.startswith('|') or 'F25' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            out.append((int(m.group(1), 16), int(m.group(2), 16) + 1))
    return out


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed] + [(A.DATA, A.DATA_END)]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F25' or not os.path.exists(f): continue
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


def plt_names(elf):
    s = elf.get_section_by_name('.plt')
    ds = list(elf.get_section_by_name('.dynsym').iter_symbols())
    rel = list(elf.get_section_by_name('.rel.plt').iter_relocations())
    return {a: ds[rel[(a - s['sh_addr'] - 32) // 16]['r_info_sym']].name for a in A.PLT.values()}


def layout_lines():
    L = ['settings block at %#x (%d bytes; m3pfix writes it):' % (A.BLOCK, A.BLOCK_SIZE),
         '  +0x000 u32 flags: bit0 FOLLOW (player 24-hour switch), bit1 FORCE12 (when bit0 = 0), bit2 BAR_SEC, '
         'bit3 LOCK_SEC',
         '  +0x004 u32 bar_width (px, stock 60)']
    for slot, name in enumerate(('T_BAR', 'T_LOCK', 'D_LOCK')):
        L.append('  ' + ', '.join(f'+{A.fmt_addr(slot, v) - A.BLOCK:#05x} {name}[{w}]' for v, w in
                                  enumerate(('24 h', '12 h AM', '12 h PM'))) + f' ({A.FS} bytes each)')
    return L


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'F25')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    elf = ELFFile(open(player, 'rb'))
    pn = plt_names(elf)
    assert all(pn[v] == k for k, v in A.PLT.items()), pn
    log('PLT: ' + ', '.join(f'{v:#x} {pn[v]}' for v in A.PLT.values()))
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
            assert got == want, (hex(va), got)
    log('stock words at the sites: as expected')
    ins = b19.text_instrs(elf)
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    for va, new, want, _ in ed:
        if want is not None and len(want) >= 2 and va != A.SITE_TBF:
            bt = g.branch_targets(ins, va + 4, va + 4 * len(want), (0, 0))
            assert not bt, (hex(va), bt)
    tf = sym['toolbar_format_time']
    assert tf['st_value'] == A.SITE_TBF and tf['st_size'] == A.TBF_SIZE
    bt = g.branch_targets(ins, A.SITE_TBF + 4, A.SITE_TBF + A.TBF_SIZE, (A.SITE_TBF, A.SITE_TBF + A.TBF_SIZE))
    assert not bt, bt
    log('no branch into a displaced word, nor into toolbar_format_time after its entry')
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    z = sym['print_audio_cue_list']
    assert z['st_value'] == A.CAVE[0] and A.CAVE[1] == z['st_value'] + z['st_size'], (hex(z['st_value']), z['st_size'])
    starts = {s['st_value'] for s in sym.values() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]}
    g.check_dead(stock, ins, segs, A.CAVE[0], A.CAVE[1], starts | {A.CAVE[0]})
    bad = b19.check_got(ins, b19.got_words(player), A.CAVE[0], A.CAVE[1])
    assert not bad, bad
    dyn = [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.CAVE[0] <= s['st_value'] < A.CAVE[1]]
    assert not dyn, dyn
    cave_len = len(ed[-1][1])
    log(f'cave print_audio_cue_list {A.CAVE[0]:#x}-{A.CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, '
        f'GOT + addiu pair, stored pointer or dynamic symbol), not a HANDOFF cave in use; {cave_len} of '
        f'{A.CAVE[1] - A.CAVE[0]} bytes used ({A.BLOCK_SIZE} settings block + {cave_len - A.BLOCK_SIZE} code)')
    log(f'toolbar_format_time {A.SITE_TBF:#x}: rewritten, {len(ed[0][1])} of {A.TBF_SIZE} bytes (dt_bar, draw_dial1 '
        'fallbacks); its stock tail stays and is unreachable')
    lo_, hi_ = A.DATA, A.DATA_END
    assert FREE_BSS[0] <= lo_ and hi_ <= FREE_BSS[1]
    data_seg = [p for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD' and p['p_vaddr'] + p['p_memsz'] <= lo_
                and hi_ <= (p['p_vaddr'] + p['p_memsz'] + 0xfff) & ~0xfff]
    assert data_seg, 'data not in the page tail of the data segment'
    near = [(s.name, hex(s['st_value'])) for s in sym.values() if s['st_value'] < hi_ and lo_ < s['st_value'] + max(s['st_size'], 1)]
    assert not near, near
    log(f'data {lo_:#x}-{hi_ - 1:#x} (status-bar text 32, strftime buffer 96, tick timer handle, last second of the '
        f'status bar and of the lock screen): in the zeroed page tail after .bss (ends '
        f'{data_seg[0]["p_vaddr"] + data_seg[0]["p_memsz"]:#x}), no symbol there, inside HANDOFF\'s free 0xb29c00-0xb29dff')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, research/work/*/patch.json, B1's lossy sites, HANDOFF caves")
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for va, new, _, note in ed[1:-1]:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    lab = A.labels()
    log('code: ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda kv: kv[1])
                             if k.startswith(('dt_', 't_', 'fb_', 'd1_font'))))
    for s in layout_lines(): log(s)
    log('factory settings: ' + json.dumps(A.DEFAULT, ensure_ascii=False))
    if '--no-emu' not in sys.argv:
        import f25_emu
        ok = f25_emu.checks(log=log)
        assert ok, 'emulation failed'
    spec = {'target': 'usr/project/bin/player', 'id': 'F25',
            'description': 'Date and time formats on the display: the status-bar clock and the lock-screen clock faces '
                           'are formatted with strftime strings from a settings block (12/24 h variants, AM/PM text, '
                           'seconds with a per-second refresh), written by m3pfix; factory block: stock look',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'settings_block': {'va': hex(A.BLOCK), 'file_offset': hex(A.BLOCK - BASE), 'size': A.BLOCK_SIZE,
                               'layout': layout_lines()[1:], 'factory': A.DEFAULT},
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
    log(f'stock {STOCK_MD5} + F25 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
