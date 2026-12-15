"""Build the B4 patch: wait_scanner_done can no longer wait forever for a lost scanner signal (FW1.1.1 player).

Usage: python -E -P gen_b4.py <stock player> <out patch.json>

wait_scanner_done (0x4e7d0c, called from on_usb_event when USB is plugged in during a library scan)
locked scanner_mutex and called pthread_cond_wait(scanner_cond) once, with no predicate and no timeout.
The scanner thread (Creator) clears is_scanning and later signals scanner_cond without holding the
mutex, so a scan that ends just before the wait leaves the UI thread waiting forever (research/investigations/B4.md,
hypothesis 1). scanner_cond is created with default attributes (start_scan_song, pthread_cond_init(cond, 0)),
so its clock is CLOCK_REALTIME and gettimeofday gives the right base.

The six words that load the arguments and call pthread_cond_wait (0x4e7d2c..0x4e7d43) become
`jal scan_wait` plus nops. scan_wait (in the free tail of the dead test_enter_usb_disk_mode, after the
F3 stub, the F7 helper and the B8b seek_wait) loops:
  deadline = now + 1 s; r = pthread_cond_timedwait(&scanner_cond, &scanner_mutex, &deadline);
  if r == 0 (signalled): return;  if is_scanning != 0: wait again;  else return (the signal was lost).
So a long scan is still waited for, as before, but a lost signal costs at most one second.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
SITE = 0x4e7d2c
CAVE, CAVE_END = 0x530bbc, 0x530c20
GETTIMEOFDAY, TIMEDWAIT = 0xac7430, 0xac71d0
SCANNER_MUTEX, SCANNER_COND, IS_SCANNING = 0xaf14a0, 0xaf14b8, 0xaf1495
R = dict(zero=0, v0=2, a0=4, a1=5, a2=6, t0=8, t1=9, t2=10, sp=29, ra=31)


def le(w): return w.to_bytes(4, 'little')
def i(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def jal(t): return 0x0c000000 | (t >> 2) & 0x03ffffff
def hi(a): return (a + 0x8000) >> 16
def lo(a): return a & 0xffff


def cave_code():
    b = CAVE
    w = [
        i(0x09, 'sp', 'sp', -40),             # addiu sp,sp,-40   tv at 16(sp), ts at 24(sp)
        i(0x2b, 'sp', 'ra', 36),              # sw ra,36(sp)
        # loop:
        i(0x09, 'sp', 'a0', 16),              # addiu a0,sp,16
        jal(GETTIMEOFDAY),
        R['zero'] << 21 | R['a1'] << 11 | 0x21,   # move a1,zero   (delay)
        i(0x23, 'sp', 't0', 16),              # lw t0,16(sp)      tv_sec
        i(0x09, 't0', 't0', 1),               # +1 s
        i(0x2b, 'sp', 't0', 24),              # sw t0,24(sp)      ts.tv_sec
        i(0x23, 'sp', 't1', 20),              # lw t1,20(sp)      tv_usec
        i(0x09, 'zero', 't2', 1000),
        0x1c << 26 | R['t1'] << 21 | R['t2'] << 16 | R['t1'] << 11 | 0x02,   # mul t1,t1,t2   ns
        i(0x2b, 'sp', 't1', 28),              # sw t1,28(sp)      ts.tv_nsec
        i(0x0f, 'zero', 'a0', hi(SCANNER_COND)),  # both globals share the upper half 0xaf
        i(0x09, 'a0', 'a1', lo(SCANNER_MUTEX)), i(0x09, 'a0', 'a0', lo(SCANNER_COND)),
        jal(TIMEDWAIT),
        i(0x09, 'sp', 'a2', 24),              # addiu a2,sp,24    (delay)
        None,                                 # beqz v0,done      signalled
        i(0x0f, 'zero', 't0', hi(IS_SCANNING)),   # (delay) lui t0
        i(0x20, 't0', 't0', lo(IS_SCANNING)),     # lb t0,is_scanning
        None,                                 # bnez t0,loop      still scanning: wait again
        0,
        # done:
        i(0x23, 'sp', 'ra', 36),
        R['ra'] << 21 | 0x08,                 # jr ra
        i(0x09, 'sp', 'sp', 40),
    ]
    assert hi(SCANNER_COND) == hi(SCANNER_MUTEX)
    loop, done = b + 8, b + 4 * 22
    w[17] = i(0x04, 'v0', 'zero', (done - (b + 4 * 17) - 4) >> 2)
    w[20] = i(0x05, 't0', 'zero', (loop - (b + 4 * 20) - 4) >> 2)
    return b''.join(le(x) for x in w)


def emulate(code, results, scanning):
    """results: return values of successive timedwait calls; scanning: is_scanning value seen after each."""
    words = [int.from_bytes(code[k:k + 4], 'little') for k in range(0, len(code), 4)]
    reg = [0] * 32
    mem, byte = {}, {}
    reg[29], reg[31] = 0x7fff0000, 0xdead0000
    calls, k, pc, npc = [], 0, CAVE, CAVE + 4
    s = lambda x: x - (1 << 32) if x & 0x80000000 else x
    for _ in range(10000):
        if pc == GETTIMEOFDAY:
            assert reg[5] == 0
            mem[reg[4]] = 1000 + len(calls); mem[reg[4] + 4] = 123456
            reg[2] = 0; pc, npc = reg[31], reg[31] + 4; continue
        if pc == TIMEDWAIT:
            assert reg[4] == SCANNER_COND and reg[5] == SCANNER_MUTEX
            ts = (mem[reg[6]], mem[reg[6] + 4])
            calls.append(ts)
            reg[2] = results[k]; byte[IS_SCANNING] = scanning[k]; k += 1
            pc, npc = reg[31], reg[31] + 4; continue
        if pc == 0xdead0000:
            assert reg[29] == 0x7fff0000
            return calls
        w = words[(pc - CAVE) >> 2]
        op, rs, rt, rd, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, dst, val = npc + 4, None, None
        if w == 0: pass
        elif op == 0 and f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
        elif op == 0 and f == 0x08: nxt = reg[rs]
        elif op == 0x1c and f == 2: dst, val = rd, (s(reg[rs]) * s(reg[rt])) & 0xffffffff
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
        elif op == 0x0f: dst, val = rt, imm << 16
        elif op == 0x20: dst, val = rt, byte.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 0x23: dst, val = rt, mem.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 0x2b: mem[(reg[rs] + simm) & 0xffffffff] = reg[rt]
        elif op in (4, 5):
            if (reg[rs] == reg[rt]) == (op == 4): nxt = npc + (simm << 2)
        elif op == 3: dst, val, nxt = 31, pc + 8, (pc & 0xf0000000) | (w & 0x03ffffff) << 2
        else: raise ValueError(hex(w))
        if dst: reg[dst] = val
        pc, npc = npc, nxt
    raise RuntimeError('no return')


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    cave = cave_code()
    assert CAVE + len(cave) <= CAVE_END, len(cave)
    ETIMEDOUT = 145
    # signalled at once / timed out while scanning, then signalled / timed out after the scan ended (lost signal)
    for results, scanning, n in (([0], [0], 1), ([ETIMEDOUT, ETIMEDOUT, 0], [1, 1, 0], 3), ([ETIMEDOUT, ETIMEDOUT], [1, 0], 2)):
        calls = emulate(cave, results, scanning)
        assert len(calls) == n, (results, calls)
        assert all(ns == 123456 * 1000 for _, ns in calls) and [sec for sec, _ in calls] == [1001 + k for k in range(n)], calls
    print('scan_wait emulation OK (signalled; long scan; lost signal)')
    off = SITE - BASE
    orig = img[off:off + 24]
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    old = [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(orig, SITE)]
    assert old[4] == 'jal 0xac7e90' and old[5] == 'nop', old   # pthread_cond_wait
    site = le(jal(CAVE)) + le(0) * 5
    new = bytearray(img)
    new[off:off + 24] = site
    coff = CAVE - BASE
    corig = img[coff:coff + len(cave)]
    new[coff:coff + len(cave)] = cave
    for base, c in ((SITE, site), (CAVE, cave)):
        print(f'== {base:#x}')
        for x in md.disasm(c, base):
            print(f'  {x.address:x}: {x.bytes.hex()}  {x.mnemonic:7} {x.op_str}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'B4',
               'description': 'wait_scanner_done: 1 s timed waits while the scan runs, so a lost scanner signal cannot hang the UI',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': [{'va': hex(SITE), 'file_offset': hex(off), 'orig': orig.hex(), 'new': site.hex(),
                          'note': 'wait_scanner_done: jal scan_wait (was: load cond and mutex, jal pthread_cond_wait)'},
                         {'va': hex(CAVE), 'file_offset': hex(coff), 'orig': corig.hex(), 'new': cave.hex(),
                          'note': f'scan_wait in dead test_enter_usb_disk_mode ({len(cave)} bytes)'}]},
              open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
