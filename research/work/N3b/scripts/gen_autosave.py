"""Build N3b: settings autosave for the FiiO M3 Pro player (FW1.1.1).

Usage: python -E -P gen_autosave.py <stock player> <N3 patch.json> <out patch.json> [<out patched player>]

Findings (research/investigations/N3b.md):
- The user settings live in RAM in `struct sys_config` (*0xaf1180, 0x70 bytes), `struct play_config`
  (*0xaf1130, 0x40 bytes), app_data->vol (+0x54) and app_data->bt_vol (+0x5c) (app_data = *0xaf10a0), and the
  Bluetooth on/off state (service+0x10 = 0xaf4060).  They reach song.db only through save_sys_config /
  save_play_config (= save_config 0x642954) and bluetooth_save_last_status (0x474c18), which stock calls when the
  System / Play settings windows close, from a few handlers, and at a normal power-off.
- The system timer (timer_cb 0x469088, timer-service thread, every 5 s) calls get_fast_save_pow (0x425d2c,
  only caller 0x4690d4, after the factory/BT-receiver mode return) on every tick.
- send_msg(0x186a7, fn, arg) (0x424b38, SendNotifyMessage) makes the UI thread run fn(arg) (main_msg_handler
  0x421c44), which is how timer_cb already posts screen_off_action and show_shutdown.

Edits (orig = stock):
  1. 0x425d2c get_fast_save_pow rewritten in place (18 words): post n3b_autosave to the UI thread, then return
     app_data->is_fast_save_pow exactly as before.
  2. cave  n3b_autosave in the dead show_scroll_list_view_test group (tail, after F19): on the UI thread, if
     app_status == 0, hash the settings; save_config once the hash has been stable for one tick and differs from
     the last saved one (5-10 s after the last change); bluetooth_save_last_status too when the BT state changed.
State: .bss page tail 0xb29a10 saved hash, 0xb29a14 previous hash, 0xb29a18 BT value saved + 1 (0 = none).
"""
import glob, hashlib, json, os, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, a2=6, a3=7, t0=8, t1=9, s0=16, t9=25, sp=29, fp=30, ra=31)

GFSP = 0x425d2c              # get_fast_save_pow (72 bytes, one caller)
GFSP_END = 0x425d74
GFSP_CALL = 0x4690d4         # timer_cb: jal get_fast_save_pow
SEND_MSG = 0x424b38
SAVE_CONFIG = 0x642954       # save_play_config + save_sys_config
BT_SAVE = 0x474c18           # bluetooth_save_last_status(int)
APP_DATA = 0xaf10a0          # app_data*
SYSCONFIG = 0xaf1180         # sys_config*
P_CONFIG = 0xaf1130          # play_config*
BT_SRC = 0xaf4060            # service+0x10, read by bluetooth_get_source_status
MSG_ACTION = 0x186a7
STATE = 0xb29a10             # 12 bytes in the free .bss page tail
GROUP_LO, GROUP_HI = 0x6820b0, 0x682cb8   # dead show_scroll_list_view_test group
FREE_LO = 0x682654                        # F19 owns 0x682110-0x682653
SYS_SIZE, PLAY_SIZE = 0x70, 0x40


def le(w): return w.to_bytes(4, 'little')
def I(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def Rt(rs, rt, rd, f, sa=0): return R[rs] << 21 | R[rt] << 16 | R[rd] << 11 | sa << 6 | f
def J(op, t): return op << 26 | (t >> 2) & 0x03ffffff
def hi(a): return (a + 0x8000) >> 16 & 0xffff
def lo(a): return a & 0xffff
NOP = 0
LUI = lambda rt, a: I(0x0f, 'zero', rt, hi(a))
LW = lambda rt, off, rs: I(0x23, rs, rt, off)
SW = lambda rt, off, rs: I(0x2b, rs, rt, off)
ADDIU = lambda rt, rs, imm: I(0x09, rs, rt, imm)
SLL = lambda rd, rt, sa: Rt('zero', rt, rd, 0, sa)
ADDU = lambda rd, rs, rt: Rt(rs, rt, rd, 0x21)
JR = lambda rs: Rt(rs, 'zero', 'zero', 8)


class Asm:
    def __init__(self, base):
        self.base, self.w, self.lab, self.fix = base, [], {}, []
    def here(self, name): self.lab[name] = self.base + 4 * len(self.w)
    def emit(self, *ws): self.w.extend(ws)
    def br(self, op, rs, rt, label):
        self.fix.append((len(self.w), label)); self.w.append(I(op, rs, rt, 0))
    def code(self):
        for k, label in self.fix:
            off = (self.lab[label] - (self.base + 4 * k + 4)) >> 2
            assert -0x8000 <= off < 0x8000
            self.w[k] |= off & 0xffff
        return b''.join(le(x) for x in self.w)


def gen_tick(action):
    """get_fast_save_pow: send_msg(0x186a7, n3b_autosave, 0); return app_data ? app_data->is_fast_save_pow : 0."""
    a = Asm(GFSP)
    a.emit(ADDIU('sp', 'sp', -24), SW('ra', 20, 'sp'))
    a.emit(I(0x0f, 'zero', 'a0', MSG_ACTION >> 16), I(0x0d, 'a0', 'a0', MSG_ACTION & 0xffff))   # lui/ori a0, 0x186a7
    a.emit(LUI('a1', action), ADDIU('a1', 'a1', lo(action)))
    a.emit(J(3, SEND_MSG), Rt('zero', 'zero', 'a2', 0x21))                    # jal send_msg; (delay) move a2,zero
    a.emit(LUI('v0', APP_DATA), LW('v0', lo(APP_DATA), 'v0'))
    a.br(4, 'v0', 'zero', 'done')                                             # beqz v0 -> return 0
    a.emit(NOP)
    a.emit(LW('v0', 0x84, 'v0'))                                              # is_fast_save_pow
    a.here('done')
    a.emit(LW('ra', 20, 'sp'), JR('ra'), ADDIU('sp', 'sp', 24))
    while len(a.w) < (GFSP_END - GFSP) // 4:
        a.emit(NOP)
    return a.code()


def hash_step(a, reg):
    """t0 = t0 * 33 + reg"""
    a.emit(SLL('t1', 't0', 5), ADDU('t0', 't1', 't0'), ADDU('t0', 't0', reg))


def gen_action(base):
    a = Asm(base)
    a.emit(ADDIU('sp', 'sp', -32), SW('ra', 28, 'sp'), SW('s0', 24, 'sp'))
    a.emit(LUI('v0', APP_DATA), LW('v0', lo(APP_DATA), 'v0'))
    a.emit(LW('v1', 0x44, 'v0'))                         # app_status: 0 = running normally
    a.br(5, 'v1', 'zero', 'out')
    a.emit(LW('t0', 0x54, 'v0'))                         # (delay) h = vol
    a.emit(LW('v1', 0x5c, 'v0')); hash_step(a, 'v1')     # bt_vol
    a.emit(LUI('v0', 0xaf0000))
    a.emit(LW('v1', lo(BT_SRC), 'v0')); hash_step(a, 'v1')   # Bluetooth state
    for ptr, size, name in ((SYSCONFIG, SYS_SIZE, 'L1'), (P_CONFIG, PLAY_SIZE, 'L2')):
        a.emit(LW('a0', lo(ptr), 'v0'), ADDIU('a1', 'a0', size))
        a.here(name)
        a.emit(LW('v1', 0, 'a0'), ADDIU('a0', 'a0', 4), SLL('t1', 't0', 5), ADDU('t0', 't1', 't0'))
        a.br(5, 'a0', 'a1', name)
        a.emit(ADDU('t0', 't0', 'v1'))                   # (delay)
    a.emit(I(0x0d, 't0', 't0', 1))                       # ori t0,t0,1: never 0 (0 = nothing saved yet)
    a.emit(LUI('s0', STATE), ADDIU('s0', 's0', lo(STATE)))
    a.emit(LW('v0', 0, 's0'), LW('v1', 4, 's0'), SW('t0', 4, 's0'))   # saved, prev; prev = h
    a.br(4, 'v0', 'zero', 'first')
    a.emit(NOP)
    a.br(4, 't0', 'v0', 'out')                           # already saved
    a.emit(NOP)
    a.br(5, 't0', 'v1', 'out')                           # changed during the last tick: wait one more
    a.emit(NOP)
    a.emit(J(3, SAVE_CONFIG), SW('t0', 0, 's0'))         # save_config(); (delay) saved = h
    a.emit(LUI('v0', BT_SRC), LW('v0', lo(BT_SRC), 'v0'))
    a.emit(I(0x0e, 'v0', 'v0', 1), Rt('zero', 'v0', 'a0', 0x2b))       # a0 = (status != 1), as show_shutdown
    a.emit(LW('v1', 8, 's0'), ADDIU('v0', 'a0', 1))
    a.br(4, 'v0', 'v1', 'out')
    a.emit(SW('v0', 8, 's0'))                            # (delay) BT value saved + 1
    a.emit(J(3, BT_SAVE), NOP)
    a.br(4, 'zero', 'zero', 'out')
    a.emit(NOP)
    a.here('first')                                      # first tick: take the loaded state as saved
    a.emit(SW('t0', 0, 's0'))
    a.emit(LUI('v0', BT_SRC), LW('v0', lo(BT_SRC), 'v0'))
    a.emit(I(0x0e, 'v0', 'v0', 1), Rt('zero', 'v0', 'v0', 0x2b), ADDIU('v0', 'v0', 1), SW('v0', 8, 's0'))
    a.here('out')
    a.emit(LW('s0', 24, 'sp'), LW('ra', 28, 'sp'), JR('ra'), ADDIU('sp', 'sp', 32))
    return a.code()


# ---------------------------------------------------------------- emulation

class Mips:
    def __init__(self, code):
        self.code = code; self.r = [0] * 32; self.w = {}; self.stubs = {}; self.calls = []
    def fetch(self, pc):
        for b, c in self.code.items():
            if b <= pc < b + len(c):
                return int.from_bytes(c[pc - b:pc - b + 4], 'little')
        raise KeyError(hex(pc))
    def run(self, pc, ret, limit=5000):
        r = self.r; npc = pc + 4; u = lambda x: x & 0xffffffff
        r[31] = ret
        for _ in range(limit):
            r[0] = 0
            if pc == ret:
                return
            if pc in self.stubs:
                self.stubs[pc](self); pc, npc = r[31], r[31] + 4; continue
            w = self.fetch(pc)
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if w == 0: pass
            elif op == 0 and f == 0x00: r[rd] = u(r[rt] << sa)
            elif op == 0 and f == 0x21: r[rd] = u(r[rs] + r[rt])
            elif op == 0 and f == 0x2b: r[rd] = int(r[rs] < r[rt])
            elif op == 0 and f == 0x08: nxt = r[rs]
            elif op == 0x09: r[rt] = u(r[rs] + simm)
            elif op == 0x0d: r[rt] = r[rs] | imm
            elif op == 0x0e: r[rt] = r[rs] ^ imm
            elif op == 0x0f: r[rt] = imm << 16
            elif op == 0x23:
                a = u(r[rs] + simm); assert a % 4 == 0 and a != 0 and a >= 0x1000, hex(a); r[rt] = self.w.get(a, 0)
            elif op == 0x2b:
                a = u(r[rs] + simm); assert a % 4 == 0 and a >= 0x1000, hex(a); self.w[a] = r[rt]
            elif op in (4, 5):
                if (r[rs] == r[rt]) == (op == 4): nxt = u(npc + (simm << 2))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


AD, SC, PC_, SP0, RET = 0x00c10000, 0x00c20000, 0x00c30000, 0x7fff0000, 0x00dead00


class World:
    """RAM model: app_data, sys_config, play_config, BT state, the N3b state words."""
    def __init__(self, img, action):
        self.m = Mips({action: img[action - BASE:action - BASE + 0x200], GFSP: img[GFSP - BASE:GFSP_END - BASE]})
        w = self.m.w
        w[APP_DATA] = AD; w[SYSCONFIG] = SC; w[P_CONFIG] = PC_
        for k in range(0, SYS_SIZE, 4): w[SC + k] = k * 7 + 1
        for k in range(0, PLAY_SIZE, 4): w[PC_ + k] = k * 5 + 2
        w[AD + 0x44] = 0; w[AD + 0x54] = 40; w[AD + 0x5c] = 20; w[AD + 0x84] = 0; w[BT_SRC] = 0
        self.action = action
        self.m.stubs[SAVE_CONFIG] = lambda s: s.calls.append('save_config')
        self.m.stubs[BT_SAVE] = lambda s: s.calls.append(('bt_save', s.r[4]))
        self.m.stubs[SEND_MSG] = lambda s: s.calls.append(('send_msg', s.r[4], s.r[5], s.r[6]))
    def tick(self):
        """timer thread: get_fast_save_pow posts; then the UI thread runs the posted action."""
        m = self.m; m.calls = []
        m.r = [0] * 32; m.r[29] = SP0; m.r[16] = 0x5555; m.r[30] = 0x6666
        m.run(GFSP, RET)
        assert m.r[29] == SP0 and m.r[2] == m.w[AD + 0x84], 'get_fast_save_pow result'
        assert m.calls == [('send_msg', MSG_ACTION, self.action, 0)], m.calls
        m.calls = []
        m.r = [0] * 32; m.r[29] = SP0; m.r[16] = 0x5555; m.r[30] = 0x6666
        m.run(self.action, RET)
        assert m.r[29] == SP0 and m.r[16] == 0x5555 and m.r[30] == 0x6666, 'callee-saved registers'
        return m.calls


def emulate(img, action):
    W = World(img, action); w = W.m.w
    assert W.tick() == [] and w[STATE] != 0 and w[STATE + 8] == 2      # first tick: baseline, no save
    for _ in range(3): assert W.tick() == []                             # nothing changed
    w[AD + 0x54] = 41                                                    # volume key
    assert W.tick() == []                                                # seen, waiting
    assert W.tick() == ['save_config']                                   # stable: saved
    assert W.tick() == [] and W.tick() == []
    for v in (42, 43, 44, 45):                                           # volume held over several ticks
        w[AD + 0x54] = v; assert W.tick() == []
    assert W.tick() == ['save_config'] and W.tick() == []                # one save after it settles
    w[PC_ + 4] = 3; assert W.tick() == []; assert W.tick() == ['save_config']     # play mode (Now Playing)
    w[SC + 0x18] = 1; assert W.tick() == []; assert W.tick() == ['save_config']   # time mode
    w[SC + 0x6c] ^= 1; assert W.tick() == []; assert W.tick() == ['save_config']  # last sys_config word
    w[PC_ + 0x3c] = 9; assert W.tick() == []; assert W.tick() == ['save_config']  # balance (last play word)
    w[SC + 0] ^= 1                                                                # UML (word 0, N3's setting)
    assert W.tick() == []; assert W.tick() == ['save_config']
    w[AD + 0x5c] = 7; assert W.tick() == []; assert W.tick() == ['save_config']   # BT volume
    w[BT_SRC] = 1; assert W.tick() == []; assert W.tick() == ['save_config', ('bt_save', 0)]   # BT on
    w[BT_SRC] = 0; assert W.tick() == []; assert W.tick() == ['save_config', ('bt_save', 1)]   # BT off
    w[SC + 4] = 5; w[AD + 0x44] = 3                                     # change, then shutdown begins
    for _ in range(3): assert W.tick() == []                            # never saves unless app_status == 0
    w[AD + 0x44] = 1; assert W.tick() == []                             # asleep
    w[AD + 0x44] = 0; assert W.tick() == []; assert W.tick() == ['save_config']
    w[SC + 4] = 6; assert W.tick() == []; w[SC + 4] = 5; assert W.tick() == []    # A->B->A: back to saved
    w[AD + 0x84] = 1; assert W.tick() == []                             # get_fast_save_pow returns the flag
    print('emulation OK: first tick takes a baseline; a change is saved once it has been stable for one tick; '
          'a held volume key gives one save; BT on/off adds bluetooth_save_last_status; no save unless '
          'app_status == 0; get_fast_save_pow still returns is_fast_save_pow; s0/fp/sp preserved')


# ---------------------------------------------------------------- checks

def text_instrs(elf):
    t = elf.get_section_by_name('.text')
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
    return list(md.disasm(t.data(), t['sh_addr']))


def refs_into(ins, img, segs, lo_, hi_, own_lo, own_hi):
    """jal/branch targets, lui+addiu/ori addresses and aligned pointers into [lo_, hi_) from outside [own_lo, own_hi)."""
    bad, last = [], {}
    for x in ins:
        ops = [o.strip() for o in x.op_str.split(',')]
        inside = own_lo <= x.address < own_hi
        if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
            t = int(ops[-1], 16)
            if lo_ <= t < hi_ and not inside:
                bad.append((hex(x.address), x.mnemonic, hex(t)))
        if x.mnemonic == 'lui':
            last[ops[0]] = (int(ops[1], 0) << 16, x.address)
        elif x.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last and not inside:
            b, at = last[ops[1]]; v = int(ops[2], 0)
            t = (b | v) if x.mnemonic == 'ori' else (b + v) & 0xffffffff
            if lo_ <= t < hi_ and x.address - at < 64:
                bad.append((hex(x.address), 'address', hex(t)))
    for s, e in segs:
        for k in range(s, e - 3, 4):
            v = int.from_bytes(img[k:k + 4], 'little')
            if lo_ <= v < hi_ and not (own_lo - BASE <= k < own_hi - BASE):
                bad.append(('pointer', hex(k + BASE)))
    return bad


def mods_ranges(path):
    return [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
            for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', open(path).read())]


def main():
    player, n3json, out = sys.argv[1], sys.argv[2], sys.argv[3]
    out_bin = sys.argv[4] if len(sys.argv) > 4 else None
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    S = lambda va, n: stock[va - BASE:va - BASE + n]

    # stock expectations
    assert dis(S(0x4690bc, 0x18), 0x4690bc) == ['jal 0x42621c', 'nop', 'move $v1, $v0', 'addiu $v0, $zero, 1',
                                               'beq $v1, $v0, 0x469f64', 'nop']   # factory/BT-receiver return first
    assert dis(S(GFSP_CALL, 8), GFSP_CALL) == ['jal 0x425d2c', 'nop']
    g = dis(S(GFSP, GFSP_END - GFSP), GFSP)
    assert g[3:9] == ['lui $v0, 0xaf', 'lw $v0, 0x10a0($v0)', 'beqz $v0, 0x425d5c', 'nop', 'lui $v0, 0xaf',
                      'lw $v0, 0x10a0($v0)'] and g[9] == 'lw $v0, 0x84($v0)' and g[-2] == 'jr $ra', g
    assert dis(S(SEND_MSG, 4), SEND_MSG) == ['addiu $sp, $sp, -0x20']
    assert dis(S(SAVE_CONFIG + 0x10, 0x10), SAVE_CONFIG + 0x10) == ['jal 0x4902b8', 'nop', 'jal 0x499928', 'nop']
    assert dis(S(0x6a6cfc + 0xc, 8), 0x6a6cfc + 0xc) == ['lui $v0, 0xaf', 'addiu $v0, $v0, 0x4050']
    assert dis(S(0x421c44, 0x20), 0x421c44)[-2:] == ['jalr $t9', 'nop']               # 0x186a7 -> wParam(lParam)
    bss = elf.get_section_by_name('.bss')
    assert bss['sh_addr'] + bss['sh_size'] == 0xb29a10 and STATE + 12 <= 0xb29e00
    bad = refs_into(ins, stock, segs, GFSP, GFSP_END, GFSP, GFSP_END)
    assert bad == [(hex(GFSP_CALL), 'jal', hex(GFSP))], bad
    print('get_fast_save_pow: one caller (timer_cb 0x4690d4, after the get_M5_Mode return), no pointer or address')

    tick_probe = gen_tick(0)
    action_len = len(gen_action(FREE_LO))
    CAVE = (GROUP_HI - action_len) & ~3
    assert CAVE >= FREE_LO
    bad = refs_into(ins, stock, segs, CAVE, GROUP_HI, GROUP_LO, GROUP_HI)
    assert not bad, bad
    print(f'cave {CAVE:#x}-{GROUP_HI - 1:#x}: no branch, address or pointer from outside the dead group '
          f'{GROUP_LO:#x}-{GROUP_HI - 1:#x}')
    tick = gen_tick(CAVE)
    action = gen_action(CAVE)
    assert len(tick) == len(tick_probe) == GFSP_END - GFSP

    edits, new = [], bytearray(stock)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': stock[off:off + len(b)].hex(), 'new': b.hex(),
                      'note': note})
        new[off:off + len(b)] = b
    add(GFSP, tick, 'get_fast_save_pow rewritten in place: send_msg(0x186a7, n3b_autosave, 0) every system-timer '
        'tick (5 s), then return app_data->is_fast_save_pow as before')
    add(CAVE, action, 'n3b_autosave (UI thread) in the dead show_scroll_list_view_test group: if app_status == 0, '
        'hash sys_config, play_config, vol, bt_vol and BT state; save_config when stable for one tick and not yet '
        'saved; bluetooth_save_last_status when the BT state changed; state in .bss 0xb29a10-0xb29a1b')
    emulate(bytes(new), CAVE)

    # overlaps
    mine = [(int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2, e['va']) for e in edits]
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(out))))   # research/
    others = []
    for p in sorted(glob.glob(os.path.join(root, 'work', '*', 'patch.json'))):
        if os.path.abspath(p) == os.path.abspath(out):
            continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, os.path.relpath(p, root)))
    mods = os.path.join(os.path.dirname(root), 'src', 'mods.c')
    own = {(int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2) for e in edits}
    others += [(a, b, 'src/mods.c') for a, b in mods_ranges(mods) if (a, b) not in own]   # without N3b's own rows
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    clash = [(va, hex(c), hex(d), p) for a, b, va in mine for c, d, p in others if a < d and c < b]
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges (every research/work/*/patch.json, src/mods.c, B11)')

    md5_n3b = hashlib.md5(new).hexdigest()
    n3 = json.load(open(n3json))
    both = bytearray(new)
    for e in n3['edits']:
        o = int(e['file_offset'], 16); n = bytes.fromhex(e['new'])
        assert both[o:o + len(n)] == bytes.fromhex(e['orig'])
        both[o:o + len(n)] = n
    md5_both = hashlib.md5(both).hexdigest()

    print()
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        for k in range(max(len(before), len(after))):
            print(f'  {va + 4 * k:x}: {before[k] if k < len(before) else "":34} -> {after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'N3b',
               'description': 'Settings autosave: every 5 s the system timer posts n3b_autosave to the UI thread, '
                              'which saves SYSCONFIG and PLAYCONFIG (save_config) and the Bluetooth state 5-10 s '
                              'after the last change of any setting, volume included',
               'cave': f'{CAVE:#x}-{GROUP_HI - 1:#x} ({GROUP_HI - CAVE} bytes of the dead show_scroll_list_view_test '
                       f'group, after F19)',
               'in_place': f'{GFSP:#x}-{GFSP_END - 1:#x} (get_fast_save_pow, rewritten)',
               'bss': '0xb29a10-0xb29a1b (+0 hash saved, +4 hash of the previous tick, +8 BT value saved + 1)',
               'functions': {'n3b_autosave': hex(CAVE)},
               'compatible_with': 'N3 (independent bytes; N3 becomes redundant but harmless)',
               'stock_md5': STOCK_MD5, 'patched_md5': md5_n3b, 'patched_md5_stock_plus_n3_plus_n3b': md5_both,
               'edits': edits}, open(out, 'w'), indent=2)
    print(f'\nwrote {out}; stock + N3b md5 {md5_n3b}; stock + N3 + N3b md5 {md5_both}')
    if out_bin:
        open(out_bin, 'wb').write(new)
        print('wrote', out_bin)


if __name__ == '__main__':
    main()
