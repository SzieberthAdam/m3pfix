"""Build B12 and F22 for the FW1.1.1 player (research/investigations/B12.md).

Usage: python -E -P gen_b12.py <stock player> <out dir>
Writes <out dir>/patch.json (B12) and <out dir>/../F22/patch.json (F22), and checks both by emulating
the real root_view_on_touch_event on the stock and on the patched player.

Stock: create_side_back_window sets a bottom zone (root view priv +0x60 = 750, root view coordinates); a touch-down
below it starts the swipe up to Home and the touch never reaches a child view, so a tap there is lost.

B12 (fix): a touch-down in the zone goes to the child as usual; its y is remembered, and at the end of the
touch the swipe is recognised from the distance the finger rose:
  1. 0x68ad54  root_view_on_touch_event, the zone test on a touch-down:  jal b12_down; nop; beqz v0,0x68ada4;
               slt v0,v1,v0.  b12_down: for window 0x14 (Now Playing: it sets its own zone at every touch) it
               returns v0 = y, v1 = priv +0x60, and the stock zone test goes on (the overwritten words are
               lw v0,0x44(fp); lw v1,0x60(v0); lw v0,0x58(fp); slt v0,v1,v0).  For every other window: when no
               left-edge gesture started, priv +4 (the vertical offset) is cleared, and a touch-down below priv
               +0x60 with gestures enabled (+0x4c) becomes a candidate (b12 state: on, y0 = ylast = y); v0 = 0,
               and the stock code goes on at 0x68ada4 (result 1, dispatch to the child).
  2. 0x68adb4  the other events (moves, up, end):  jal b12_track; nop; bnez v0,0x68af00 (the delay slot is the
               stock lw v0,0x44(fp) at 0x68adc0).  b12_track returns the action as the stock lw v0,0xac(fp) did,
               and for a candidate stores the y of a move or of the release (actions 0 and 1) as ylast.
  3. 0x68af00  the dispatch to the child:  jal b12_end; nop; beqz v0,0x68b014; nop.  b12_end returns the gesture
               state priv +8 as the stock code loaded it; at the end of a candidate touch (action 2) it ends the
               candidate, and if the finger rose by dy = y0 - ylast with dy >= the root view's height / 12 (as the stock end code computes it), it stores
               dy in priv +4 and returns 0: the child does not get the end (an image view clicks only at the end),
               and the stock end code (0x68b0e0: priv +4 >= height / 12, 63 pixels) calls back_to_home.
The b12 state is three words of the zeroed .bss page tail at 0xb29a1c (on, y0, ylast).

F22 (an independent optional switch, "No swipe up to Home"): 0x68a8e0 create_side_back_window: zone 750 -> 801, below every root view
(767 pixels high): no touch-down is in the zone, with or without B12.  Window 0x14 still sets its own value.
"""
import hashlib
import json
import os
import re
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
import gen_cue_folder as g                                   # Asm, Cpu, Mem, dead-code checks
from elftools.elf.elffile import ELFFile

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
le, hi, lo = g.le, g.hi, g.lo

RVOTE = 0x68a910                       # root_view_on_touch_event
E_DOWN, E_TRACK, E_END = 0x68ad54, 0x68adb4, 0x68af00
DOWN_DONE, DISPATCH, END_CODE = 0x68ada4, 0x68af00, 0x68b014
E_ZONE = 0x68a8e0                      # create_side_back_window: addiu $v1,$zero,0x2ee
CAVES = {'b12_down': (0x67ff54, 0x67ffec),    # show_linear_layout_test tail (F9 0x67fe00-, F2 guard -0x67ff53)
         'b12_end': (0x682010, 0x6820a4),     # show_relative_layout_test tail (F21 0x681f10-0x68200f)
         'b12_track': (0x6820b0, 0x682110)}   # SetRect of the show_scroll_list_view_test group (F19 from 0x682110)
DEAD = [(0x67fe00, 0x67ffec), (0x681f10, 0x6820a4), (0x6820b0, 0x682cb8)]
G = 0xb29a1c                           # .bss: +0 on, +4 y0, +8 ylast
G_USED = (G, G + 12)

GET_CUR_WINDOW, GET_CUR_DATE, GET_LOG_FILE = 0x471e10, 0x531c04, 0x520b80
REFRESH_SYNC, GET_PLAY_STATUS, BACK_TO_HOME, START_NEW_SCROLL = 0x4247bc, 0x4c2750, 0x53dac0, 0x68e210
PLT = (0xac0000, 0xad0000)


class Asm(g.Asm):
    def sra(self, rd, rt, sa): self.Rr('zero', rt, rd, 3, sa)
    def mult(self, rs, rt): self.Rr(rs, rt, 'zero', 0x18)
    def mfhi(self, rd): self.Rr('zero', 'zero', rd, 0x10)
    def mflo(self, rd): self.Rr('zero', 'zero', rd, 0x12)
    def divu(self, rs, rt): self.Rr(rs, rt, 'zero', 0x1b)
    def or_(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x25)
    def mul(self, rd, rs, rt): self.w.append(0x1c << 26 | g.R[rs] << 21 | g.R[rt] << 16 | g.R[rd] << 11 | 2)
    def blez(self, rs, l): self.br(6, rs, 'zero', l)


def gen_down():
    a = Asm(CAVES['b12_down'][0])
    a.lw('t1', 0x44, 'fp')                      # priv
    a.la('t0', G)
    a.sw('zero', 0, 't0')                       # no candidate
    a.lw('t4', 0x48, 'fp')                      # current window
    a.lw('t4', 0x40, 't4')                      # its id
    a.addiu('t5', 'zero', 0x14)
    a.bne('t4', 't5', 'gen')
    a.lw('v0', 0x58, 'fp')                      # (delay) y
    a.jr('ra')                                  # window 0x14: the stock zone test goes on
    a.lw('v1', 0x60, 't1')                      # (delay) its zone
    a.L('gen')
    a.lw('t5', 8, 't1')
    a.beqz('t5', 'done')                        # a left-edge gesture started (state 0): nothing
    a.nop()
    a.sw('zero', 4, 't1')                       # no vertical offset from an earlier touch
    a.lw('t3', 0x60, 't1')
    a.slt('t3', 't3', 'v0')
    a.beqz('t3', 'done')                        # above the zone
    a.nop()
    a.lw('t3', 0x4c, 't1')
    a.beqz('t3', 'done')                        # gestures off
    a.addiu('t3', 'zero', 1)
    a.sw('t3', 0, 't0')                         # candidate: on, y0, ylast
    a.sw('v0', 4, 't0')
    a.sw('v0', 8, 't0')
    a.L('done')
    a.jr('ra')
    a.move('v0', 'zero')
    return a.code()


def gen_track():
    a = Asm(CAVES['b12_track'][0])
    a.lw('v0', 0xac, 'fp')                      # action (the stock load)
    a.sltiu('t0', 'v0', 2)
    a.beqz('t0', 'ret')                         # only moves (0) and the release (1) carry a position
    a.lui('t1', hi(G))
    a.addiu('t1', 't1', lo(G))
    a.lw('t2', 0, 't1')
    a.beqz('t2', 'ret')
    a.nop()
    a.lw('t2', 0xa8, 'fp')                      # packed y: low half = root view y
    a.sll('t2', 't2', 16)
    a.sra('t2', 't2', 16)
    a.sw('t2', 8, 't1')                         # ylast
    a.L('ret')
    a.jr('ra')
    a.nop()
    return a.code()


def gen_end():
    a = Asm(CAVES['b12_end'][0])
    a.lw('t1', 0x44, 'fp')                      # priv
    a.lw('v0', 8, 't1')                         # the stock result: gesture state
    a.lw('t2', 0xac, 'fp')
    a.addiu('t3', 'zero', 2)
    a.bne('t2', 't3', 'ret')                    # not the end of the touch
    a.lui('t0', hi(G))
    a.addiu('t0', 't0', lo(G))
    a.lw('t2', 0, 't0')
    a.beqz('t2', 'ret')                         # no candidate
    a.nop()
    a.sw('zero', 0, 't0')                       # the candidate ends here
    a.lw('t2', 4, 't0')
    a.lw('t3', 8, 't0')
    a.subu('t2', 't2', 't3')                    # dy = y0 - ylast (up is positive)
    a.lw('t4', 0xa0, 'fp')                      # root view
    a.lw('t5', 0xc, 't4')
    a.lw('t4', 4, 't4')
    a.subu('t5', 't5', 't4')                    # its height
    a.li('t4', 0x2aaaaaab)                      # height / 12 exactly as the stock end code (0x68b0fc..0x68b114)
    a.mult('t5', 't4')
    a.mfhi('t4')
    a.sra('t4', 't4', 1)
    a.sra('t5', 't5', 31)
    a.subu('t4', 't4', 't5')
    a.slt('t3', 't2', 't4')
    a.bnez('t3', 'ret')                         # less than a twelfth: an ordinary tap
    a.nop()
    a.sw('t2', 4, 't1')                         # the stock end code goes Home
    a.move('v0', 'zero')                        # and the child gets no end event
    a.L('ret')
    a.jr('ra')
    a.nop()
    return a.code()


def hooks():
    a = Asm(E_DOWN)
    a.jal(CAVES['b12_down'][0]); a.nop()
    a.lab['done'] = DOWN_DONE; a.beqz('v0', 'done')
    a.slt('v0', 'v1', 'v0')
    down = a.code()
    a = Asm(E_TRACK)
    a.jal(CAVES['b12_track'][0]); a.nop()
    a.lab['d'] = DISPATCH; a.bnez('v0', 'd')
    track = a.code()
    a = Asm(E_END)
    a.jal(CAVES['b12_end'][0]); a.nop()
    a.lab['e'] = END_CODE; a.beqz('v0', 'e')
    a.nop()
    end = a.code()
    return [(E_DOWN, down, 'root_view_on_touch_event touch-down zone test: jal b12_down; nop; beqz v0,0x68ada4; '
                           'slt v0,v1,v0 (window 0x14 goes on with the stock test)'),
            (E_TRACK, track, 'root_view_on_touch_event other events: jal b12_track; nop; bnez v0,0x68af00 '
                             '(delay slot: the stock lw v0,0x44(fp))'),
            (E_END, end, 'root_view_on_touch_event dispatch to the child: jal b12_end; nop; beqz v0,0x68b014; nop')]


# ---- emulation -------------------------------------------------------------------------------------------------

class Interp:
    def __init__(self, img):
        self.img, self.m, self.r = img, g.Mem(img), [0] * 32
        self.stubs, self.heap, self.hi_, self.lo_ = {}, 0x20000000, 0, 0
        self.text = (0x418c90, 0x418c90 + 0x5decf0)
        self.calls = []

    def alloc(self, n):
        a = self.heap; self.heap += (n + 15) & ~15
        for k in range(0, n, 4): self.m.w32(a + k, 0)
        return a

    def call(self, pc, *args):
        r = self.r
        r[29] = 0x7fe00000
        r[30] = 0x7fe10000
        for k, v in enumerate(args): r[4 + k] = v & 0xffffffff
        r[31] = g.RET
        for k in (16, 17, 18, 19, 20, 21, 22, 23):
            r[k] = 0x5a5a0000 + k
        saved = list(r)
        self.run(pc)
        for k in (16, 17, 18, 19, 20, 21, 22, 23, 29, 30):
            assert r[k] == saved[k], f'${k} not restored'
        return r[2]

    def run(self, pc, limit=200_000):
        r, m = self.r, self.m
        u = lambda x: x & 0xffffffff
        s32 = lambda x: x - (1 << 32) if x & 0x80000000 else x
        npc = pc + 4
        for _ in range(limit):
            r[0] = 0
            if pc == g.RET:
                return
            if pc in self.stubs or PLT[0] <= pc < PLT[1]:
                ra = r[31]
                f = self.stubs.get(pc)
                v = f(self) if f else 0
                if v is not None: r[2] = u(v)
                pc, npc = ra, ra + 4
                continue
            assert self.text[0] <= pc < self.text[1], hex(pc)
            w = int.from_bytes(self.img[pc - BASE:pc - BASE + 4], 'little')
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if op == 0:
                if f == 0x21: r[rd] = u(r[rs] + r[rt])
                elif f == 0x23: r[rd] = u(r[rs] - r[rt])
                elif f == 0x25: r[rd] = r[rs] | r[rt]
                elif f == 0x24: r[rd] = r[rs] & r[rt]
                elif f == 0x26: r[rd] = r[rs] ^ r[rt]
                elif f == 0x2a: r[rd] = int(s32(r[rs]) < s32(r[rt]))
                elif f == 0x2b: r[rd] = int(r[rs] < r[rt])
                elif f == 0x00: r[rd] = u(r[rt] << sa)
                elif f == 0x02: r[rd] = r[rt] >> sa
                elif f == 0x03: r[rd] = u(s32(r[rt]) >> sa)
                elif f == 0x08: nxt = r[rs]
                elif f == 0x09: r[rd] = pc + 8; nxt = r[rs]
                elif f == 0x18: p = s32(r[rs]) * s32(r[rt]); self.hi_, self.lo_ = u(p >> 32), u(p)
                elif f == 0x19: p = r[rs] * r[rt]; self.hi_, self.lo_ = u(p >> 32), u(p)
                elif f == 0x1b:
                    assert r[rt], f'divu by zero at {pc:#x}'
                    self.lo_, self.hi_ = r[rs] // r[rt], r[rs] % r[rt]
                elif f == 0x10: r[rd] = self.hi_
                elif f == 0x12: r[rd] = self.lo_
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 1:
                if rt == 1 and s32(r[rs]) >= 0: nxt = u(npc + (simm << 2))
                elif rt == 0 and s32(r[rs]) < 0: nxt = u(npc + (simm << 2))
                elif rt not in (0, 1): raise ValueError(hex(pc))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 4:
                if r[rs] == r[rt]: nxt = u(npc + (simm << 2))
            elif op == 5:
                if r[rs] != r[rt]: nxt = u(npc + (simm << 2))
            elif op == 6:
                if s32(r[rs]) <= 0: nxt = u(npc + (simm << 2))
            elif op == 7:
                if s32(r[rs]) > 0: nxt = u(npc + (simm << 2))
            elif op == 9: r[rt] = u(r[rs] + simm)
            elif op == 0xa: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0xb: r[rt] = int(r[rs] < u(simm))
            elif op == 0xc: r[rt] = r[rs] & imm
            elif op == 0xd: r[rt] = r[rs] | imm
            elif op == 0xf: r[rt] = imm << 16
            elif op == 0x1c and f == 2: r[rd] = u(s32(r[rs]) * s32(r[rt]))
            elif op == 0x23: r[rt] = m.r32(u(r[rs] + simm))
            elif op == 0x24: r[rt] = m.rb(u(r[rs] + simm))
            elif op == 0x20: v = m.rb(u(r[rs] + simm)); r[rt] = u(v - 0x100 if v & 0x80 else v)
            elif op in (0x21, 0x25):
                a_ = u(r[rs] + simm); v = m.rb(a_) | m.rb(a_ + 1) << 8
                r[rt] = u(v - 0x10000 if op == 0x21 and v & 0x8000 else v)
            elif op == 0x28: m.wb(u(r[rs] + simm), r[rt])
            elif op == 0x29: a_ = u(r[rs] + simm); m.wb(a_, r[rt]); m.wb(a_ + 1, r[rt] >> 8)
            elif op == 0x2b: m.w32(u(r[rs] + simm), r[rt])
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


CHILD_HANDLER = 0x7f100000             # fake child touch handlers (stubs)


class Screen:
    """One side-back window: a root view (0,33)-(340,800) with a list child (root y 0-699) and a bar child (699-767),
    the gesture state of create_side_back_window, and stubs for the calls of root_view_on_touch_event."""
    def __init__(self, img, win_id, zone=750, play_status=0):
        c = self.c = Interp(img)
        self.root, self.priv, self.win = c.alloc(0x120), c.alloc(0x80), c.alloc(0x80)
        m = c.m
        for k, v in enumerate((0, 33, 340, 800)): m.w32(self.root + 4 * k, v)
        m.w32(self.root + 0xb0, self.priv)
        m.w32(self.win + 0x40, win_id)
        m.w32(self.priv + 8, 2); m.w32(self.priv + 0x4c, 1); m.w32(self.priv + 0x5c, 30); m.w32(self.priv + 0x60, zone)
        self.children = []
        prev = None
        for name, rect in (('list', (0, 0, 340, 699)), ('bar', (0, 699, 340, 767))):
            v = c.alloc(0x120)
            for k, x in enumerate(rect): m.w32(v + 4 * k, x)
            m.w32(v + 0x9c, 1)
            h = CHILD_HANDLER + 0x100 * len(self.children)
            m.w32(v + 0x48, h)
            c.stubs[h] = (lambda n: lambda cpu: self.ev(n))(name)
            link, node = c.alloc(8), c.alloc(8)
            m.w32(link + 4, node); m.w32(node, 0)
            m.w32(v + 0x24, link)
            if prev is None:
                l0, n0 = c.alloc(8), c.alloc(8); m.w32(l0 + 4, n0); m.w32(n0, v); m.w32(self.root + 0x1c, l0)
            else:
                m.w32(prev[1], v)
            prev = (v, node)
            self.children.append(v)
        tm = c.alloc(0x40)
        c.stubs.update({GET_CUR_WINDOW: lambda cpu: self.win, GET_CUR_DATE: lambda cpu: tm, GET_LOG_FILE: lambda cpu: 0,
                        REFRESH_SYNC: lambda cpu: 0, GET_PLAY_STATUS: lambda cpu: play_status,
                        BACK_TO_HOME: lambda cpu: self.log.append('HOME'),
                        START_NEW_SCROLL: lambda cpu: self.log.append(f'SCROLL {cpu.r[4]} {cpu.r[5]}')})
        self.log = []

    def ev(self, name):
        r = self.c.r
        self.log.append(f'{name} act={r[7]} y={r[6] & 0xffff if r[7] != 2 else "-"}')
        return 1

    def touch(self, x, y, act):
        """x, y in root coordinates, as the root view gets them (high half = parent coordinates)."""
        if act == 2:
            a1, a2 = 1, 0xfffffffd
        else:
            a1 = (x << 16 | x) & 0xffffffff
            a2 = ((y + 33) << 16 | (y & 0xffff)) & 0xffffffff
        self.c.call(RVOTE, self.root, a1, a2, act)

    def gesture(self, pts):
        """pts: [(x, y), ...]: down at the first, moves through the rest, up at the last, then the end."""
        self.touch(*pts[0], 0)
        for p in pts[1:]: self.touch(*p, 0)
        self.touch(*pts[-1], 1)
        self.touch(0, 0, 2)
        out, self.log = self.log, []
        return out


def swipe(x, y0, y1, n=6):
    return [(x, y0 + (y1 - y0) * k // n) for k in range(n + 1)]


def emulate(stock, img, f22=None):
    """Return {case: (stock log, patched log)} and check the expectations."""
    res = {}
    cases = {
        'bar tap low (heart)': (89, [(68, 760)]),
        'bar tap high': (89, [(68, 720)]),
        'list tap': (89, [(180, 300)]),
        'swipe up from the bar, 200 px': (89, swipe(150, 760, 560)),
        'swipe up from the bar, 100 px': (89, swipe(150, 760, 660)),
        'swipe up from the bar, 60 px': (89, swipe(150, 760, 700, 4)),
        'swipe up from the bar, exactly a twelfth (63 px)': (89, swipe(150, 760, 697, 3)),
        'swipe up from the bar, 62 px': (89, swipe(150, 760, 698, 2)),
        'swipe up from the list, 300 px': (89, swipe(150, 600, 300)),
        'swipe down in the bar': (89, swipe(150, 710, 765, 3)),
        'left edge swipe in the list': (89, [(10, 300), (60, 300), (150, 300)]),
        'left edge tap in the bar': (89, [(10, 760)]),
        'home window, swipe up': (1, swipe(150, 760, 500)),
        'now playing, swipe up (status 3)': (0x14, swipe(150, 760, 500)),
        'now playing, swipe up (status 1)': (0x14, swipe(150, 760, 500)),
        'now playing, tap low': (0x14, [(68, 760)]),
    }
    for name, (wid, pts) in cases.items():
        ps = 3 if 'status 3' in name else 1
        logs = []
        for im in (stock, img):
            zone = 801 if wid == 1 else 750
            s = Screen(im, wid, zone=zone, play_status=ps)
            if f22 and im is img and wid not in (0x14,):
                s.c.m.w32(s.priv + 0x60, 801 if wid != 1 else 801)
            logs.append(s.gesture(pts))
        res[name] = tuple(logs)
    return res


def check(res, f22=False):
    st = {k: v[0] for k, v in res.items()}
    pa = {k: v[1] for k, v in res.items()}
    def child_events(log, name): return [e for e in log if e.startswith(name)]
    # stock: the bar's low taps are lost
    assert child_events(st['bar tap low (heart)'], 'bar') == [], st['bar tap low (heart)']
    # patched: every bar tap reaches the bar with its end
    for k in ('bar tap low (heart)', 'bar tap high'):
        evs = child_events(pa[k], 'bar')
        assert [e.split()[1] for e in evs] == ['act=0', 'act=1', 'act=2'] and 'HOME' not in pa[k], (k, pa[k])
    assert pa['list tap'] == st['list tap'], (st['list tap'], pa['list tap'])
    # the swipe up from the zone: Home without the child's end (with F22: no Home, an ordinary touch)
    for k, home in (('swipe up from the bar, 200 px', True), ('swipe up from the bar, 100 px', True),
                    ('swipe up from the bar, exactly a twelfth (63 px)', True), ('swipe up from the bar, 62 px', False),
                    ('swipe up from the bar, 60 px', False), ('swipe down in the bar', False)):
        if f22: home = False
        assert ('HOME' in pa[k]) == home, (k, pa[k])
        ends = [e for e in pa[k] if 'act=2' in e]
        assert (ends == []) == home, (k, pa[k])
        if home: assert pa[k].count('HOME') == 1 and pa[k][-1] == 'HOME', (k, pa[k])
    # stock: the same distances go Home (and the child gets nothing)
    for k in res:
        if k.startswith('swipe up from the bar') and not f22:
            assert ('HOME' in st[k]) == ('HOME' in pa[k]) and not child_events(st[k], 'bar'), (k, st[k], pa[k])
    # unchanged cases
    for k in ('swipe up from the list, 300 px', 'left edge swipe in the list', 'left edge tap in the bar',
              'home window, swipe up', 'now playing, swipe up (status 3)', 'now playing, swipe up (status 1)',
              'now playing, tap low'):
        assert pa[k] == st[k], (k, st[k], pa[k])


def main():
    player, out_dir = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    for lo_, hi_ in DEAD:
        starts = {s.entry['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()
                  if s['st_info']['type'] == 'STT_FUNC' and lo_ <= s.entry['st_value'] < hi_}
        g.check_dead(stock, ins, segs, lo_, hi_, starts)
    bad = g.check_bss_unused(ins, *G_USED)
    assert not bad, bad
    # nothing in the hook words is a branch target from elsewhere
    for va, n in ((E_DOWN + 4, 12), (E_TRACK + 4, 8), (E_END + 4, 12)):
        bt = g.branch_targets(ins, va, va + n, exclude=(0, 0))
        assert not bt, (hex(va), bt)
    # the overwritten words are what the hooks assume
    def word(va): return stock[va - BASE:va - BASE + 4].hex()
    assert word(E_DOWN) == '4400c28f' and word(E_DOWN + 4) == '6000438c' and word(E_DOWN + 8) == '5800c28f' \
        and word(E_DOWN + 12) == '2a106200', 'zone test'
    assert word(E_TRACK) == 'ac00c28f' and word(E_TRACK + 12) == '4400c28f', 'track site'
    assert word(E_END) == '4400c28f' and word(E_END + 4) == '0800428c', 'dispatch site'
    assert word(E_ZONE) == 'ee020324'
    # no overlap with the edits of the other mods
    rng = g.mods_ranges(os.path.join(here, '..', '..', '..', '..', 'src', 'mods.c'))
    edits = []
    for va, code, note in hooks():
        edits.append((va, code, note))
    for name, gen in (('b12_down', gen_down), ('b12_track', gen_track), ('b12_end', gen_end)):
        code = gen()
        lo_, hi_ = CAVES[name]
        assert lo_ + len(code) <= hi_, (name, len(code))
        edits.append((lo_, code, f'{name} (cave, {len(code)} bytes)'))
    own = {(va - BASE, va - BASE + len(code)) for va, code, _ in edits} | {(E_ZONE - BASE, E_ZONE - BASE + 4)}
    for va, code, _ in edits:
        o = va - BASE
        for a, b in rng:
            if a < o + len(code) and o < b and (a, b) not in own:     # B12's and F22's own rows in mods.c
                raise AssertionError(f'overlap {va:#x} with {a + BASE:#x}')
    img = bytearray(stock)
    for va, code, _ in edits:
        img[va - BASE:va - BASE + len(code)] = code
    img = bytes(img)
    f22 = bytearray(stock); f22[E_ZONE - BASE:E_ZONE - BASE + 4] = bytes.fromhex('21030324'); f22 = bytes(f22)
    both = bytearray(img); both[E_ZONE - BASE:E_ZONE - BASE + 4] = bytes.fromhex('21030324'); both = bytes(both)

    res = emulate(stock, img)
    check(res)
    for k, (s, p) in res.items():
        print(f'{k}:\n  stock:   {s}\n  patched: {p}')
    res2 = emulate(stock, both, f22=True)
    check(res2, f22=True)
    print('with F22: checked')

    def spec(id_, desc, im, eds):
        return {'target': 'usr/project/bin/player', 'id': id_, 'description': desc, 'stock_md5': STOCK_MD5,
                'patched_md5': hashlib.md5(im).hexdigest(),
                'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(c)].hex(),
                           'new': c.hex(), 'note': n} for va, c, n in eds]}
    os.makedirs(out_dir, exist_ok=True)
    json.dump(spec('B12', 'Taps at the bottom edge reach their button; the swipe up to Home stays', img,
                   edits), open(os.path.join(out_dir, 'patch.json'), 'w', newline='\n'), indent=2)
    f22_dir = os.path.join(out_dir, '..', 'F22')
    os.makedirs(f22_dir, exist_ok=True)
    json.dump(spec('F22', 'No swipe up to Home from the bottom edge', f22,
                   [(E_ZONE, bytes.fromhex('21030324'), 'create_side_back_window: addiu $v1,$zero,0x2ee -> 0x321; the '
                     'bottom zone (root view priv +0x60) becomes 801, below every root view (767 pixels high)')]),
              open(os.path.join(f22_dir, 'patch.json'), 'w', newline='\n'), indent=2)
    print('B12', hashlib.md5(img).hexdigest(), ' F22', hashlib.md5(f22).hexdigest(),
          ' both', hashlib.md5(both).hexdigest())


if __name__ == '__main__':
    main()
