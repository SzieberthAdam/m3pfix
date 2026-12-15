"""Build the F2 patch spec: touch to wake, and the waking swipe does nothing else.

Usage: python -E -P gen_f2.py <stock player> <out patch.json>

Stock: main_msg_handler (0x420710) handles 0x186aa/0x186ab first (branch at 0x420810 to 0x421ca0) and, while
get_screen_status() == 0, only logs "ignore msg" (main.c line 245) and returns 0 (block 0x421eac..0x42205f, reached
only by falling through the bnez at 0x421ea4; it ends at 0x422060 with `move v0,zero; b 0x422efc`).  So the block_msg
filter of dist_message is never reached by a touch.

- hook 1, that block: on a touch down/move (0x186aa) it sets a flag word to 1 and calls power_key_screen_action
  (0x4a0540, what the power key does); in every case it returns 0, so the waking touch is not delivered;
- hook 2, the first two words of dist_message (0x420048, where every message goes once the screen is
  on) become `j guard; nop`; guard (in the free part of the dead show_linear_layout_test, 0x67fee8)
  runs a small state machine on the flag and the message id (a0):
    flag 1, 0x186aa (move)    -> drop (return 0)
    flag 1, 0x186ab (release) -> flag = 2, drop
    any flag, 0x186ac (fling) -> flag = 0, drop   (a fling on the play screen can mean next/prev song)
    flag 2, 0x186aa (a new touch, no fling came) -> flag = 0, pass
    otherwise pass: the two displaced instructions (`addiu sp,sp,-0x88`, `sw ra,0x84(sp)`), then
    `j 0x420050`.
  Both hooks run on the UI thread (main_msg_handler), so the flag needs no lock.
- the flag is the last word of the zeroed .bss page tail: .bss ends at 0xb29a10, the page and the
  process's start_brk are 0xb2a000 (read from /proc/<pid>/stat on the device), so 0xb29ffc is mapped,
  zero at start, and used by nothing (S2's plans start at the beginning of that tail).
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
HOOK1, EXIT1, POWER_KEY = 0x421eac, 0x422060, 0x4a0540
DIST, DIST_CONT = 0x420048, 0x420050
GUARD, GUARD_END = 0x67fee8, 0x67fe00 + 492
FLAG = 0xb29ffc
DOWN, UP, FLING = 0x186aa, 0x186ab, 0x186ac
R = dict(zero=0, v0=2, v1=3, a0=4, t0=8, t1=9, t2=10, t3=11, sp=29, fp=30, ra=31)


def le(w): return w.to_bytes(4, 'little')
def i(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def hi(a): return (a + 0x8000) >> 16 & 0xffff
def lo(a): return a & 0xffff


def assemble(base, prog):
    labels, pc = {}, base
    for it in prog:
        if isinstance(it, str): labels[it] = pc
        else: pc += 4
    out, pc = bytearray(), base
    for it in prog:
        if isinstance(it, str): continue
        m, a = it[0], it[1:]
        br = lambda op, rs, rt: i(op, rs, rt, (labels[a[-1]] if isinstance(a[-1], str) else a[-1]) - pc - 4 >> 2)
        if m == 'nop': w = 0
        elif m == 'move': w = R[a[1]] << 21 | R[a[0]] << 11 | 0x21
        elif m == 'li': w = i(0x09, 'zero', a[0], a[1])
        elif m == 'addiu': w = i(0x09, a[1], a[0], a[2])
        elif m == 'lui': w = i(0x0f, 'zero', a[0], a[1])
        elif m == 'ori': w = i(0x0d, a[1], a[0], a[2])
        elif m == 'lw': w = i(0x23, a[2], a[0], a[1])
        elif m == 'sw': w = i(0x2b, a[2], a[0], a[1])
        elif m == 'beq': w = br(0x04, a[0], a[1])
        elif m == 'bne': w = br(0x05, a[0], a[1])
        elif m == 'beqz': w = br(0x04, a[0], 'zero')
        elif m == 'b': w = br(0x04, 'zero', 'zero')
        elif m == 'j': w = 0x08000000 | (a[0] >> 2) & 0x03ffffff
        elif m == 'jal': w = 0x0c000000 | (a[0] >> 2) & 0x03ffffff
        elif m == 'jr': w = R[a[0]] << 21 | 0x08
        else: raise ValueError(m)
        out += le(w); pc += 4
    return bytes(out)


HOOK1_PROG = [
    ('lw', 'v1', 0x22c, 'fp'),            # message id
    ('lui', 'v0', 1), ('ori', 'v0', 'v0', DOWN & 0xffff),
    ('bne', 'v1', 'v0', EXIT1),
    ('li', 't1', 1),                      # (delay)
    ('lui', 't0', hi(FLAG)),
    ('jal', POWER_KEY),                   # what the power key does
    ('sw', 't1', lo(FLAG), 't0'),         # (delay) flag = 1: swallow the rest of this swipe
    ('b', EXIT1),                         # move v0,zero; return
    ('nop',),
]

GUARD_PROG = [
    ('lui', 't0', hi(FLAG)),
    ('lw', 't1', lo(FLAG), 't0'),
    ('beqz', 't1', 'pass'),
    ('lui', 't2', 1),                     # (delay)
    ('ori', 't2', 't2', DOWN & 0xffff),
    ('bne', 'a0', 't2', 'notdown'),
    ('li', 't3', 1),                      # (delay)
    ('beq', 't1', 't3', 'drop'),          # flag 1: a move of the waking swipe
    ('nop',),
    ('sw', 'zero', lo(FLAG), 't0'),       # flag 2 and a new touch: no fling came; forget it
    ('b', 'pass'),
    ('nop',),
    'notdown',
    ('addiu', 't3', 't2', 1),             # 0x186ab release
    ('bne', 'a0', 't3', 'notup'),
    ('li', 't3', 2),                      # (delay)
    ('sw', 't3', lo(FLAG), 't0'),         # flag 2: drop the fling that follows
    ('b', 'drop'),
    ('nop',),
    'notup',
    ('addiu', 't3', 't2', 2),             # 0x186ac fling
    ('bne', 'a0', 't3', 'pass'),
    ('nop',),
    ('sw', 'zero', lo(FLAG), 't0'),
    'drop',
    ('jr', 'ra'),
    ('move', 'v0', 'zero'),               # (delay) return 0, before dist_message builds its frame
    'pass',
    ('addiu', 'sp', 'sp', -0x88),         # the two displaced instructions of dist_message
    ('j', DIST_CONT),
    ('sw', 'ra', 0x84, 'sp'),             # (delay)
]


def emulate_guard(code, flag, msg):
    """Run guard once; returns ('drop'|'pass', new flag)."""
    words = [int.from_bytes(code[k:k + 4], 'little') for k in range(0, len(code), 4)]
    reg = [0] * 32
    mem = {FLAG: flag}
    reg[4], reg[29], reg[31] = msg, 0x7fff0000, 0xdead0000
    pc, npc = GUARD, GUARD + 4
    for _ in range(200):
        if pc == 0xdead0000:
            assert reg[2] == 0 and reg[29] == 0x7fff0000
            return 'drop', mem[FLAG]
        if pc == DIST_CONT:
            assert reg[29] == 0x7fff0000 - 0x88 and mem[reg[29] + 0x84] == 0xdead0000
            return 'pass', mem[FLAG]
        w = words[(pc - GUARD) >> 2]
        op, rs, rt, rd, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, dst, val = npc + 4, None, None
        if w == 0: pass
        elif op == 0 and f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
        elif op == 0 and f == 0x08: nxt = reg[rs]
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
        elif op == 0x0d: dst, val = rt, reg[rs] | imm
        elif op == 0x0f: dst, val = rt, imm << 16
        elif op == 0x23: dst, val = rt, mem.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 0x2b: mem[(reg[rs] + simm) & 0xffffffff] = reg[rt]
        elif op in (4, 5):
            if (reg[rs] == reg[rt]) == (op == 4): nxt = npc + (simm << 2)
        elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
        else: raise ValueError(hex(w))
        if dst: reg[dst] = val
        pc, npc = npc, nxt
    raise RuntimeError('no exit')


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    hook1 = assemble(HOOK1, HOOK1_PROG)
    guard = assemble(GUARD, GUARD_PROG)
    dist = le(0x08000000 | GUARD >> 2) + le(0)
    assert GUARD + len(guard) <= GUARD_END, len(guard)
    assert img[DIST - BASE:DIST - BASE + 8] == bytes.fromhex('78ffbd278400bfaf'), 'not the stock dist_message prologue'
    assert img[EXIT1 - BASE:EXIT1 - BASE + 8] == bytes.fromhex('21100000a5030010')
    cases = [  # (flag, msg) -> (result, new flag)
        ((0, DOWN), ('pass', 0)), ((0, UP), ('pass', 0)), ((0, FLING), ('pass', 0)), ((0, 0x60), ('pass', 0)),
        ((1, DOWN), ('drop', 1)), ((1, UP), ('drop', 2)), ((1, FLING), ('drop', 0)), ((1, 0x60), ('pass', 1)),
        ((2, FLING), ('drop', 0)), ((2, DOWN), ('pass', 0)), ((2, UP), ('drop', 2)), ((2, 0x60), ('pass', 2)),
    ]
    for (fl, msg), want in cases:
        got = emulate_guard(guard, fl, msg)
        assert got == want, (fl, hex(msg), got, want)
    # a whole waking swipe: hook 1 sets 1, then moves, release, fling, then a normal tap
    fl, seq = 1, []
    for msg in (DOWN, DOWN, DOWN, UP, FLING, DOWN, UP, FLING):
        r, fl = emulate_guard(guard, fl, msg); seq.append(r)
    assert seq == ['drop'] * 5 + ['pass'] * 3, seq
    print(f'guard emulation OK ({len(cases)} cases and a full swipe)')
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    new, edits = bytearray(img), []
    for va, code, note in ((HOOK1, hook1, 'main_msg_handler screen-off block: touch down -> flag = 1, power_key_screen_action, return 0'),
                           (DIST, dist, 'dist_message: j guard (the two displaced instructions run in the guard)'),
                           (GUARD, guard, f'guard in dead show_linear_layout_test ({len(guard)} bytes)')):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': img[off:off + len(code)].hex(), 'new': code.hex(), 'note': note})
        new[off:off + len(code)] = code
        print(f'== {va:#x}')
        for x in md.disasm(code, va):
            print(f'  {x.address:x}: {x.bytes.hex()}  {x.mnemonic:7} {x.op_str}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F2',
               'description': 'Touch while the screen is off (player awake) turns the screen on; the rest of that swipe is swallowed',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(), 'edits': edits},
              open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
