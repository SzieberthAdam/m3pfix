"""Build F20: track numbers in cue sheet rows of the file browser (FW1.1.1 player).

Usage: python -E -P gen_track_numbers.py <stock player> <out patch.json> [<out patched player>]

Every cue entry row the file browser lists shows the sheet's TRACK number before its title ("01 Title", "100 Title"),
with F19 on (sheet pages) and off (stock entry rows at the end of a directory).  Only the text drawn for the row
changes: the row's name buffer keeps the title, because add_file finds a tapped entry in the play list by that name
(0x44c3f8, 0x44bdd0); the play list, the Now Playing screen, tags and sort codes are untouched.

  1. 0x5e7150  insert_cue_to_file_queue (the browser's only insert callback for cue entries: handle_file_cue, F19's
     f19_ins and sheet page): its first two words -> `j f20_ins; nop`.  f20_ins writes, after the title's NUL in the
     0x202-byte name buffer, a marker (FF 'F' '2' '0') and the display string "%02d " + title (cut to fit, never
     inside a UTF-8 character), then runs the two displaced words and jumps back to 0x5e7158.
  2. 0x5e8774  sds_get_title (the data set's row text callback): `lw v0,(v0); lw v0,(v0); addiu v0,v0,2` ->
     `jal f20_title; lw a0,(v0); nop`: a cue entry with the marker gets the display string, every other row its name.
  3. cave 0x682960.. in the dead show_scroll_list_view_test group (after F19's code, before N3b).
F20 needs no F19 code and touches no F19 range, so the two switch independently.
"""
import glob, hashlib, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'F19', 'scripts'))
import gen_cue_folder as g                     # Asm, emulator, World model, dead-group and overlap checks
from gen_cue_folder import Asm, le, hi, lo, R, BASE, STOCK_MD5, STRLEN, INS_Q, LOAD, UNLOAD
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

SPRINTF = 0xac6c30
E_INS, E_TITLE = 0x5e7150, 0x5e8774
INS_BACK = 0x5e7158
GET_TITLE = 0x5e86ec
CAVE_LO, CAVE_END = 0x682960, 0x682ba0        # N3b starts at 0x682ba0
MAGIC = b'\xffF20'


def gen_cave():
    a = Asm(CAVE_LO)
    regs = ['s0', 's1', 's2', 's3', 's4']
    # f20_ins(a0 = row node, a1 = data): entered by `j` from insert_cue_to_file_queue's first word; $ra = its caller
    a.L('f20_ins')
    a.enter(64, regs)                      # 0x10..0x1f: the number text
    a.move('s0', 'a0'); a.move('s1', 'a1')
    a.beqz('s0', 'fi_done'); a.nop()
    a.lbu('t0', 8, 's0'); a.addiu('t1', 'zero', 1)
    a.bne('t0', 't1', 'fi_done'); a.nop()  # not a cue entry
    a.lw('t0', 0x14, 's0')                 # struct cue
    a.beqz('t0', 'fi_done'); a.nop()
    a.lw('s2', 0, 's0')                    # name buffer: [0] d_type, [1] category, [2..] title
    a.beqz('s2', 'fi_done'); a.nop()
    a.addiu('a0', 'sp', 0x10)
    a.la_l('a1', 'fmt')
    a.jal(SPRINTF); a.lw('a2', 0x14, 't0')  # "%02d ", cue->track (the sheet's TRACK number)
    a.move('s3', 'v0')                     # n
    a.jal(STRLEN); a.addiu('a0', 's2', 2)
    a.move('s4', 'v0')                     # L
    a.addiu('t0', 's4', 3)                 # the marker: after the title's NUL
    a.addiu('t1', 't0', 4)                 # the display string
    a.addiu('t2', 'zero', 0x201)
    a.subu('t2', 't2', 't1')
    a.subu('t2', 't2', 's3')               # room for title bytes: display string + NUL ends at 0x201 at most
    a.slt('t3', 't2', 'zero')
    a.bnez('t3', 'fi_done'); a.nop()       # no room: the row keeps its plain title
    a.move('t4', 's4')
    a.slt('t3', 't2', 's4')
    a.beqz('t3', 'fi_copy'); a.nop()
    a.move('t4', 't2')                     # cut the title ...
    a.L('fi_back')                         # ... never inside a UTF-8 character
    a.beqz('t4', 'fi_copy'); a.nop()
    a.addu('t5', 's2', 't4'); a.lbu('t5', 2, 't5')
    a.andi('t5', 't5', 0xc0); a.addiu('t6', 'zero', 0x80)
    a.bne('t5', 't6', 'fi_copy'); a.nop()
    a.b('fi_back'); a.addiu('t4', 't4', -1)
    a.L('fi_copy')
    a.addu('t5', 's2', 't0')
    for k, b in enumerate(MAGIC):
        a.addiu('t6', 'zero', b); a.sb('t6', k, 't5')
    a.addiu('t5', 't5', 4)
    a.addiu('t7', 'sp', 0x10); a.move('t8', 's3')
    a.L('fi_l1')
    a.beqz('t8', 'fi_l1e'); a.nop()
    a.lbu('t9', 0, 't7'); a.sb('t9', 0, 't5'); a.addiu('t7', 't7', 1); a.addiu('t5', 't5', 1)
    a.b('fi_l1'); a.addiu('t8', 't8', -1)
    a.L('fi_l1e')
    a.addiu('t7', 's2', 2); a.move('t8', 't4')
    a.L('fi_l2')
    a.beqz('t8', 'fi_l2e'); a.nop()
    a.lbu('t9', 0, 't7'); a.sb('t9', 0, 't5'); a.addiu('t7', 't7', 1); a.addiu('t5', 't5', 1)
    a.b('fi_l2'); a.addiu('t8', 't8', -1)
    a.L('fi_l2e')
    a.sb('zero', 0, 't5')
    a.L('fi_done')
    a.move('a0', 's0'); a.move('a1', 's1')
    a.lw('ra', 60, 'sp')
    for k, r in enumerate(regs): a.lw(r, 56 - 4 * k, 'sp')
    a.addiu('sp', 'sp', 64)
    a.addiu('sp', 'sp', -0x18)             # the two displaced words of insert_cue_to_file_queue
    a.j(INS_BACK); a.sw('fp', 0x14, 'sp')

    # f20_title(a0 = row node) -> v0: the text for the row (sds_get_title)
    a.L('f20_title')
    a.enter(32, ['s0', 's1'])
    a.move('s1', 'a0')
    a.lw('s0', 0, 'a0')
    a.jal(STRLEN); a.addiu('a0', 's0', 2)
    a.addiu('t0', 'v0', 3)
    a.addiu('t1', 't0', 4)
    a.sltiu('t2', 't1', 0x202)
    a.beqz('t2', 'ft_plain'); a.nop()      # a marker would not fit: no display string
    a.lbu('t2', 8, 's1'); a.addiu('t3', 'zero', 1)
    a.bne('t2', 't3', 'ft_plain'); a.nop()
    a.addu('t4', 's0', 't0')
    for k, b in enumerate(MAGIC):
        a.lbu('t2', k, 't4'); a.addiu('t3', 'zero', b)
        a.bne('t2', 't3', 'ft_plain'); a.nop()
    a.b('ft_ret'); a.addu('v0', 's0', 't1')
    a.L('ft_plain')
    a.addiu('v0', 's0', 2)
    a.L('ft_ret')
    a.leave(32, ['s0', 's1'])
    a.L('fmt')
    for k in range(0, 8, 4):
        a.w.append(int.from_bytes(b'%02d \0\0\0'[k:k + 4], 'little'))
    return a.code(), a.lab


# ---------------------------------------------------------------- emulation

class World(g.World):
    """F19's browser model plus sprintf (only "%02d " is used here)."""
    def __init__(self, img, sheets, f18=True):
        super().__init__(img, sheets, f18)
        c = self.c
        def sprintf(c):
            assert c.m.cstr(c.r[5]) == '%02d '
            v = c.r[6]; v = v - (1 << 32) if v & 0x80000000 else v
            c.m.wstr(c.r[4], '%02d ' % v); return len('%02d ' % v)
        c.stubs[SPRINTF] = sprintf

def titles(w, data):
    """Each row: (row name, text sds_get_title returns)."""
    c, m, out = w.c, w.c.m, []
    n = m.r32(data + 0xe0)
    flag = c.alloc(4)
    while n:
        x = c.alloc(4); m.w32(x, n); item = c.alloc(0x10); m.w32(item + 8, x)
        out.append((m.cstr(m.r32(n) + 2), m.cstr(c.call(GET_TITLE, item, flag))))
        n = m.r32(n + 0x1c)
    return out


def load(img, sheets, path, d, dirs, m3us, files, cues):
    w = World(img, sheets)
    w.dir_listing(d, dirs, m3us, files, cues)
    ds, data = w.new_ds()
    w.c.m.wstr(0x7f000000, path)
    w.c.call(LOAD, ds, 0x7f000000)
    t = titles(w, data)
    w.c.call(UNLOAD, ds, 0)
    return t


def emulate(stock, img, both, labels):
    g.LABELS.clear(); g.LABELS.update(labels)
    # direct: insert_cue_to_file_queue + sds_get_title on single nodes, with a guard after the 0x202 buffer
    w = World(img, {})
    c, m = w.c, w.c.m
    ds, data = w.new_ds()
    def entry(title, track, cue=True):
        n = c.alloc(0x2c); buf = c.alloc(0x210)
        m.wb(buf, 8)
        tb = title.encode('utf-8')
        for k, b in enumerate(tb): m.wb(buf + 2 + k, b)
        for k in range(0x202, 0x210): m.wb(buf + k, 0xaa)
        m.w32(n, buf)
        if cue:
            q = c.alloc(0x20); m.w32(q + 0x14, track); m.wb(n + 8, 1); m.w32(n + 0x14, q)
        assert c.call(INS_Q, n, data) == 1
        assert all(m.rb(buf + k) == 0xaa for k in range(0x202, 0x210)), 'write beyond the name buffer'
        name = bytes(m.rb(buf + 2 + k) for k in range(len(tb)))
        assert name == tb and m.rb(buf + 2 + len(tb)) == 0, 'the name changed'
        x = c.alloc(4); m.w32(x, n); item = c.alloc(0x10); m.w32(item + 8, x)
        t = c.call(GET_TITLE, item, c.alloc(4))
        out = bytearray()
        while m.rb(t): out.append(m.rb(t)); t += 1
        assert t < buf + 0x202
        return out.decode('utf-8')
    for k in range(1, 13):
        assert entry(f'Track {k}', k) == f'{k:02d} Track {k}'
    assert entry('Hundred', 100) == '100 Hundred' and entry('Zero', 0) == '00 Zero'
    assert entry('3.Album.flac', 3) == '03 3.Album.flac'          # no TITLE: the stock "%d.<file name>" name
    assert entry('Plain.flac', 0, cue=False) == 'Plain.flac'       # not a cue entry
    long_ = 'x' * 0x1f0
    t = entry(long_, 7)
    assert t.startswith('07 xx') and len(t) < len(long_) + 3, len(t)
    assert entry('y' * 0x1ff, 8) == 'y' * 0x1ff                   # no room for a marker: the plain title
    u = 'Á' * 0xf8                                                 # 0x1f0 bytes of 2-byte UTF-8 characters
    t = entry(u, 9)
    assert t.startswith('09 ÁÁ') and set(t[3:]) == {'Á'}           # decodes: never cut inside a character
    print('insert + sds_get_title: TRACK 01..12, 100, 0; "%d.<file name>" names; long titles cut inside the '
          '0x202-byte buffer (also between UTF-8 characters), guard bytes intact; the name itself unchanged; '
          'plain rows unchanged')
    assert len(w.c.live) > 0

    D = '/mnt/sd_0/Albums/'
    sheets = {D + 'Album.cue': [(f'Song {k}', 'Album.flac', k) for k in range(1, 13)] +
                               [('13.Album.flac', 'Album.flac', 13)],
              D + 'Gazel.cue': [('Gel', 'Gazel 01.flac', 1), ('Kalk', 'Gazel 02.flac', 2)]}
    listing = dict(d=D, dirs=['Bonus'], m3us=[], files=['Album.flac', 'Gazel 01.flac', 'Gazel 02.flac', 'x.mp3'],
                   cues=['Album.cue', 'Gazel.cue'])
    want = [f'{k:02d} Song {k}' for k in range(1, 13)] + ['13 13.Album.flac']
    # F19 off, F20 on: the stock entry rows at the end of the directory
    t = load(img, sheets, D, **listing)
    assert [x[1] for x in t] == ['Bonus', 'x.mp3'] + want + ['01 Gel', '02 Kalk'], t
    assert [x[0] for x in t][2:4] == ['Song 1', 'Song 2']
    print('F19 off + F20: directory rows', [x[1] for x in t][:4], '...')
    # stock: the same rows without numbers
    t0 = load(stock, sheets, D, **listing)
    assert [x[1] for x in t0] == [x[0] for x in t]
    # F19 + F20: the directory page (no entry rows, nothing numbered) and a sheet page
    t = load(both, sheets, D, **listing)
    assert [x[1] for x in t] == ['Bonus', 'Album.cue', 'Gazel.cue', 'Album.flac', 'Gazel 01.flac', 'Gazel 02.flac',
                                 'x.mp3'], t
    t = load(both, sheets, D + 'Album.cue/', **listing)
    assert [x[1] for x in t] == want and [x[0] for x in t][0] == 'Song 1', t
    t = load(both, sheets, D + 'Gazel.cue/', **listing)
    assert [x[1] for x in t] == ['01 Gel', '02 Kalk']
    print('F19 + F20: directory page unchanged; sheet page', [x[1] for x in t])


def main():
    player, out = sys.argv[1], sys.argv[2]
    out_bin = sys.argv[3] if len(sys.argv) > 3 else None
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    D = lambda va, n: dis(stock[va - BASE:va + n - BASE], va)

    assert D(E_INS, 12) == ['addiu $sp, $sp, -0x18', 'sw $fp, 0x14($sp)', 'move $fp, $sp']
    assert D(E_TITLE - 4, 0x10) == ['lw $v0, 0x18($fp)', 'lw $v0, ($v0)', 'lw $v0, ($v0)', 'addiu $v0, $v0, 2']
    assert D(GET_TITLE, 8) == ['addiu $sp, $sp, -0x28', 'sw $ra, 0x24($sp)']         # sds_get_title saves $ra
    assert not g.branch_targets(ins, E_INS + 4, E_INS + 8, exclude=(0, 0))
    assert not g.branch_targets(ins, E_TITLE, E_TITLE + 12, exclude=(0, 0))
    assert [x for x in g.branch_targets(ins, E_TITLE - 4, E_TITLE, exclude=(0, 0))]    # 0x5e8770 stays a target
    print('stock bytes as expected; nothing branches to 0x5e7154 or 0x5e8774..0x5e877f (0x5e8770 keeps its word)')
    fs = sorted((s['st_value'], s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
                if s['st_info']['type'] == 'STT_FUNC' and g.GROUP[0] <= s['st_value'] < g.GROUP[1])
    g.check_dead(stock, ins, segs, *g.GROUP, {f[0] for f in fs})
    print(f'dead group {g.GROUP[0]:#x}-{g.GROUP[1] - 1:#x}: no reference from outside')

    cave, labels = gen_cave()
    assert CAVE_LO + len(cave) <= CAVE_END
    edits, new = [], bytearray(stock)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': stock[off:off + len(b)].hex(), 'new': b.hex(),
                      'note': note})
        new[off:off + len(b)] = b
    J = lambda t: le(3 << 26 | (t >> 2) & 0x03ffffff)
    add(E_INS, le(2 << 26 | (labels['f20_ins'] >> 2) & 0x03ffffff) + le(0),
        'insert_cue_to_file_queue: `addiu sp,sp,-0x18; sw fp,0x14(sp)` -> `j f20_ins; nop` (the display string)')
    add(E_TITLE, J(labels['f20_title']) + le(0x23 << 26 | R['v0'] << 21 | R['a0'] << 16) + le(0),
        'sds_get_title: `lw v0,(v0); lw v0,(v0); addiu v0,v0,2` -> `jal f20_title; lw a0,(v0); nop`')
    add(CAVE_LO, cave, 'F20 code in the dead show_scroll_list_view_test group: f20_ins, f20_title, "%02d "')

    # with F19 for the combined test
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(out))))   # research/
    f19 = json.load(open(os.path.join(root, 'work', 'F19', 'patch.json')))
    both = bytearray(new)
    for e in f19['edits']:
        o = int(e['file_offset'], 16); both[o:o + len(e['new']) // 2] = bytes.fromhex(e['new'])
    labels19 = {k: int(v, 16) for k, v in f19['functions'].items()}
    emulate(stock, bytes(new), bytes(both), {**labels19, **labels})

    # overlaps with every other spec (F19 included), src/mods.c and B11
    others = []
    for p in sorted(glob.glob(os.path.join(root, 'work', '*', 'patch.json'))):
        if os.path.abspath(p) == os.path.abspath(out):
            continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, os.path.relpath(p, root)))
    mr = g.mods_ranges(os.path.join(os.path.dirname(root), 'src', 'mods.c'))
    others += [(a, b, 'src/mods.c') for a, b in mr]
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    own = {(int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2) for e in edits}
    others = [x for x in others if (x[0], x[1]) not in own]   # this mod's own rows (its patch.json, src/mods.c)
    clash = [(e['va'], hex(c), hex(d), p) for e in edits for c, d, p in others
             if int(e['file_offset'], 16) < d and c < int(e['file_offset'], 16) + len(e['new']) // 2]
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges ({len({x[2] for x in others if x[2].endswith('.json')})} other patch.json files incl. F19, '
          f'{len(mr)} src/mods.c ranges, B11)')

    md5_new = hashlib.md5(new).hexdigest()
    names = {v: k for k, v in labels.items() if not re.match(r'(fi|ft)_', k)}
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        if va == CAVE_LO: before = before[:3] + ['...']
        for k in range(max(len(before), len(after))):
            a_ = va + 4 * k
            tag = f'{names[a_]}:' if a_ in names else ''
            print(f'  {a_:x}: {before[k] if k < len(before) else "":28} -> {tag:14}{after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F20',
               'description': 'Track numbers in cue sheets: every cue entry row of the file browser shows the sheet\'s '
                              'TRACK number before its title ("01 Title"); only the row text changes',
               'cave': f'{CAVE_LO:#x}-{CAVE_LO + len(cave) - 1:#x} ({len(cave)} bytes of the dead '
                       f'show_scroll_list_view_test group {g.GROUP[0]:#x}-{g.GROUP[1] - 1:#x})',
               'bss': 'none',
               'functions': {k: hex(v) for k, v in labels.items() if v in names},
               'stock_md5': STOCK_MD5, 'patched_md5': md5_new, 'edits': edits}, open(out, 'w'), indent=2)
    print('\nwrote', out, '; stock + F20 md5', md5_new)
    if out_bin:
        open(out_bin, 'wb').write(new); print('wrote', out_bin)


if __name__ == '__main__':
    main()
