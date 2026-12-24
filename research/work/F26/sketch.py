"""Sketch of the lock-screen patch words (survey only; nothing is written to the repository).
usage: python -E -P sketch.py <repo root>"""
import sys, os
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, 'research', 'work', 'F19', 'scripts'))
import gen_cue_folder as g
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

ELF = os.path.join(root, 'firmware/rootfs/out/usr/project/bin/player')
img = open(ELF, 'rb').read()
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
off = lambda va: va - 0x400000

SHOW_LOCK, GET_TEXT, LOAD_BMP = 0x666ee0, 0x51fad0, 0x53b898
S_SYSSET, S_LSCLOCK, S_SETTINGS, S_TOOL = 0xa14ac0, 0xa14b7c, 0xa14a94, 0xa14a8c
P96 = b'/usr/project/res/m3pfix_lock96.png\0'
P52 = b'/usr/project/res/m3pfix_lock52.png\0'


def pad4(b): return b + b'\0' * (-len(b) % 4)


def show(title, base, code, orig=True):
    print(f'== {title} @ {base:#x} ({len(code)} bytes)')
    for i in md.disasm(code, base):
        o = img[off(i.address):off(i.address) + 4].hex() if orig else ''
        print(f'  {i.address:08x}: {bytes(i.bytes).hex()}  {i.mnemonic:8s} {i.op_str:30s} {"(was " + o + ")" if orig else ""}')


# ---- home item 9: three blocks + the 96 px path, in the free rest of the dead gapless group (0x4b0008-0x4b00d3)
CAVE = 0x4b0008
a = g.Asm(CAVE)
a.lab.update({'icon_exit': 0x5ad6cc, 'click_exit': 0x5adc54, 'title_exit': 0x5ae064})
a.L('icon')                                  # inside main_item_draw's frame; BITMAP at 0x38($fp) already zeroed
a.lui('a1', 0); a.fix.append((len(a.w) - 1, 'p96', 'h'))
a.addiu('a1', 'a1', 0); a.fix.append((len(a.w) - 1, 'p96', 'l'))
a.jal(LOAD_BMP); a.addiu('a0', 'fp', 0x38)
a.j(0x5ad6cc); a.nop()
a.L('click')                                 # inside main_item_click's frame
a.jal(SHOW_LOCK); a.nop()
a.j(0x5adc54); a.nop()
a.L('title')                                 # inside main_item_get_name's frame; result at 0x18($fp)
a.la('a0', S_SYSSET)
a.lui('a1', g.hi(S_LSCLOCK))
a.jal(GET_TEXT); a.addiu('a1', 'a1', g.lo(S_LSCLOCK))
a.j(0x5ae064); a.sw('v0', 0x18, 'fp')
a.L('p96')
code = a.code()
blob = code + pad4(P96)
show('home cave code', CAVE, code)
print('  labels:', {k: hex(v) for k, v in a.lab.items() if k in ('icon', 'click', 'title', 'p96')}, 'total', len(blob), 'bytes, ends', hex(CAVE + len(blob)))
assert CAVE + len(blob) <= 0x4b00d4

# ---- Settings fourth row (in place, m5_setting_win.c)
edits = []
def word(va, w): edits.append((va, g.le(w)))
word(0x56c200, 0x24020005)                   # get_setting_count, SD file present: li v0,4 -> 5
word(0x56c20c, 0x24020004)                   # get_setting_count, normal: li v0,3 -> 4
word(0x56c5a8, 0x24030004)                   # on_item_click: tool row is now row 4
t = g.Asm(0x56c614); t.jal(SHOW_LOCK)         # on_item_click: the out-of-range exit (row 3) calls show_lock_screen; 0x56c618 nop = delay
edits.append((0x56c614, t.code()))

# item_view_draw title, 0x56c818..0x56c8df rewritten in place (50 words); the 52 px path is stored at its end
T0, TEND = 0x56c818, 0x56c8e0
t = g.Asm(T0)
t.lab['after'] = TEND
t.lw('v0', 0x5c, 'fp'); t.lw('v1', 0x84, 'v0')          # row
t.sltiu('v0', 'v1', 3); t.beqz('v0', 'ge3'); t.sll('v0', 'v1', 2)
t.lui('a1', 0xae); t.addu('a1', 'a1', 'v0'); t.lw('a1', 0xe83c - 0x10000, 'a1')  # title_with_tools[row] (0xade83c)
t.lui('a0', 0xa1); t.b('call'); t.addiu('a0', 'a0', g.lo(S_SETTINGS))
t.L('ge3'); t.addiu('v0', 'v1', -3); t.bnez('v0', 'tool'); t.lui('a0', 0xa1)
t.addiu('a0', 'a0', g.lo(S_SYSSET)); t.lui('a1', 0xa1); t.addiu('a1', 'a1', g.lo(S_LSCLOCK))
t.L('call'); t.jal(GET_TEXT); t.nop(); t.b('after'); t.sw('v0', 0x30, 'fp')
t.L('tool'); t.addiu('v0', 'a0', g.lo(S_TOOL)); t.b('after'); t.sw('v0', 0x30, 'fp')
tc = t.code()
room = TEND - T0 - len(tc)
p52_va = TEND - len(pad4(P52))
assert p52_va >= T0 + len(tc), 'no room for the path'
tblk = tc + b'\0' * (p52_va - T0 - len(tc)) + pad4(P52)
assert len(tblk) == TEND - T0
edits.append((T0, tblk))
show('settings title (code part)', T0, tc)
print(f'  52 px path at {p52_va:#x}; free words left {(p52_va - T0 - len(tc)) // 4}')

# load_setting_bmp: the unused "bt" bitmap (+0x40) gets our path instead of get_tset_bt (icon_bt_setting.png, missing)
t = g.Asm(0x56c47c); t.lui('v0', g.hi(p52_va)); t.addiu('v0', 'v0', g.lo(p52_va))
edits.append((0x56c47c, t.code()))
show('load_setting_bmp', 0x56c47c, t.code())

# draw_item_view_bitmap 0x56ca30..0x56caa7: row 0 +0x60, row 1 +0x20, row 2 +0, row 3 +0x40, row 4 +0
B0, BEND = 0x56ca30, 0x56caa8
t = g.Asm(B0)
t.lw('v0', 0x3c, 'fp'); t.lw('v0', 0x84, 'v0'); t.lw('v1', 0x28, 'fp')
t.beqz('v0', 'st'); t.addiu('a0', 'zero', 0x60)
t.addiu('a1', 'v0', -1); t.beqz('a1', 'st'); t.addiu('a0', 'zero', 0x20)
t.addiu('a1', 'v0', -2); t.beqz('a1', 'st'); t.move('a0', 'zero')
t.addiu('a1', 'v0', -3); t.bnez('a1', 'st'); t.nop()
t.addiu('a0', 'zero', 0x40)
t.L('st'); t.addu('v1', 'v1', 'a0'); t.sw('v1', 0x20, 'fp')
while t.pc() < BEND: t.nop()
bc = t.code(); assert len(bc) == BEND - B0
edits.append((B0, bc))
show('draw_item_view_bitmap dispatch', B0, bc[:4 * 18])

n = sum(len(b) for _, b in edits)
print(f'settings: {len(edits)} sites, {n} bytes')
for va, b in edits:
    print(f'  {va:#x} file {off(va):#x} len {len(b)}')
