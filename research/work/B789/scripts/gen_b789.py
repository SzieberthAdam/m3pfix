"""Build the round-3 patches for SD and playback robustness: B7, B8, B8b and B9 (FW1.1.1 player).

Usage: python -E -P gen_b789.py <stock player> <work dir>
Writes <work dir>/B7/patch.json, B8/patch.json, B8b/patch.json and B9/patch.json.

B7  SD mount after wake and insert (research/investigations/B7.md):
    - on_sd_action add branch: wait 1000 ms instead of 200 ms before probing the card (0x4a3370);
    - app_sleep after wake: up to 13 mount attempts instead of 5 (0x468e1c, slti 4 -> 12) and
      250 ms instead of 50 ms between them (0x468e28): about 3 s instead of 250 ms.
B8  resume freeze (research/investigations/B8.md): init_memory_play drops and recreates MEMORY_PLAY right after
    reading it (0x4338f8, `b 0x433904` -> `jal restore_mem_play`), so a resume that hangs cannot repeat
    at every boot; a normal power-off still saves a new row.  This is the hook word alone; the whole fix, with the two
    swapped calls that keep the recreated table, is research/work/B8c/scripts/gen_b8c.py.
B8b seek wait (research/investigations/B8.md, fix 3): av_task_seek polled the worker's done flag (ctx+0x404)
    every 10 ms without a limit; it now calls seek_wait in the dead test_enter_usb_disk_mode
    (0x530b6c, after the F3 stub and the F7 helper), which gives up after 1000 polls (10 s).
B9  skip limit (research/investigations/B9.md): the stop after 5 consecutive unplayable files applied only when
    the play window was not in front (skip_method 1); the `bne` at 0x4b5cc4 becomes a `nop`, so it
    always applies.
"""
import hashlib, json, os, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
PIC_AV_DELAY = 0x418d60       # PIC stub: lui t9 / j av_delay / addiu t9 (av_delay(ms) -> usleep(ms * 1000))
SEEK_WAIT = 0x530b6c
SEEK_LIMIT = 1000             # x 10 ms
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
R = dict(zero=0, v0=2, a0=4, t0=8, s0=16, s1=17, sp=29, fp=30, gp=28, ra=31)


def le(w): return w.to_bytes(4, 'little')
def i_type(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def jal(t): return 0x0c000000 | (t >> 2) & 0x03ffffff
def br(op, rs, rt, pc, tgt): return i_type(op, rs, rt, (tgt - pc - 4) >> 2)


def seek_wait_code():
    b = SEEK_WAIT
    loop, done = b + 0x18, b + 0x3c
    w = [
        i_type(0x09, 'sp', 'sp', -32),        # addiu sp,sp,-32
        i_type(0x2b, 'sp', 'ra', 28),         # sw ra,28(sp)
        i_type(0x2b, 'sp', 's0', 24),         # sw s0,24(sp)
        i_type(0x2b, 'sp', 's1', 20),         # sw s1,20(sp)
        R['a0'] << 21 | R['s0'] << 11 | 0x21,  # move s0,a0 (ctx)
        i_type(0x09, 'zero', 's1', SEEK_LIMIT),  # li s1,1000
        i_type(0x23, 's0', 't0', 0x404),      # loop: lw t0,0x404(s0)  (1 while the worker has not taken the seek)
        None,                                 # beqz t0,done
        0,
        jal(PIC_AV_DELAY),                    # av_delay(10)
        i_type(0x09, 'zero', 'a0', 10),
        i_type(0x09, 's1', 's1', -1),         # addiu s1,s1,-1
        None,                                 # bnez s1,loop
        0,
        0,                                    # (pad) done:
        i_type(0x23, 'sp', 'ra', 28),
        i_type(0x23, 'sp', 's0', 24),
        i_type(0x23, 'sp', 's1', 20),
        R['ra'] << 21 | 0x08,                 # jr ra
        i_type(0x09, 'sp', 'sp', 32),
    ]
    # fix the two branches now that the layout is known
    done = b + 4 * 14
    w[7] = br(0x04, 't0', 'zero', b + 4 * 7, done)
    w[12] = br(0x05, 's1', 'zero', b + 4 * 12, loop)
    return b''.join(le(x) for x in w)


def emulate_seek_wait(code, worker_after):
    """worker_after: number of av_delay calls after which the worker clears ctx+0x404 (None: never)."""
    words = [int.from_bytes(code[k:k + 4], 'little') for k in range(0, len(code), 4)]
    reg = [0] * 32
    mem = {0x2000 + 0x404: 1}
    reg[4], reg[29], reg[31] = 0x2000, 0x7fff0000, 0xdead0000
    reg[16], reg[17] = 0x1111, 0x2222
    delays, pc, npc = 0, SEEK_WAIT, SEEK_WAIT + 4
    s = lambda x: x - (1 << 32) if x & 0x80000000 else x
    for _ in range(100000):
        if pc == PIC_AV_DELAY:
            assert reg[4] == 10
            delays += 1
            if worker_after is not None and delays >= worker_after: mem[0x2000 + 0x404] = 0
            pc, npc = reg[31], reg[31] + 4
            continue
        if pc == 0xdead0000:
            assert reg[16] == 0x1111 and reg[17] == 0x2222 and reg[29] == 0x7fff0000
            return delays
        w = words[(pc - SEEK_WAIT) >> 2]
        op, rs, rt, rd, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, dst, val = npc + 4, None, None
        if w == 0: pass
        elif op == 0 and f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
        elif op == 0 and f == 0x08: nxt = reg[rs]
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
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
    player, work = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    stock_md5 = hashlib.md5(img).hexdigest()

    def edit(va, orig_hex, new_bytes, note):
        off = va - BASE
        got = img[off:off + len(new_bytes)].hex()
        assert got == orig_hex, (hex(va), got, orig_hex)
        return {'va': hex(va), 'file_offset': hex(off), 'orig': orig_hex, 'new': new_bytes.hex(), 'note': note}

    sw = seek_wait_code()
    for after, want in ((1, 1), (5, 5), (999, 999), (None, SEEK_LIMIT)):
        got = emulate_seek_wait(sw, after)
        assert got == want, (after, got, want)
    print('seek_wait emulation OK (done after 1, 5, 999 polls; gives up after 1000)')

    seek_call = b''.join(le(x) for x in (
        i_type(0x23, 'fp', 'a0', 0x20),       # lw a0,0x20(fp)   (ctx)
        jal(SEEK_WAIT),
        0,
        i_type(0x23, 'fp', 'gp', 0x10),       # lw gp,0x10(fp)   (av_delay changed gp)
        br(0x04, 'zero', 'zero', 0x875780, 0x8757a0),   # b 0x8757a0 (unlock and return, as before)
        0,
    ))
    patches = {
        'B7': ('SD card: longer settle and mount retries after insert and wake', [
            edit(0x4a3370, 'c8000424', le(i_type(0x09, 'zero', 'a0', 1000)), 'on_sd_action add: av_delay(1000) (was 200)'),
            edit(0x468e1c, '04004228', le(i_type(0x0a, 'v0', 'v0', 12)), 'app_sleep wake mount retries: slti 12 (was 4)'),
            edit(0x468e28, '32000424', le(i_type(0x09, 'zero', 'a0', 250)), 'app_sleep wake retry delay: av_delay(250) (was 50)'),
        ]),
        'B8': ('Resume: forget the row once read', [
            edit(0x4338f8, img[0x338f8:0x338fc].hex(), le(jal(0x433938)), 'init_memory_play: jal restore_mem_play (was b 0x433904); the nop after it stays the delay slot'),
        ]),
        'B8b': ('Seek: give up waiting after 10 s', [
            edit(0x875770, img[0x475770:0x475788].hex(), seek_call, 'av_task_seek: call seek_wait instead of the endless poll'),
            edit(SEEK_WAIT, img[SEEK_WAIT - BASE:SEEK_WAIT - BASE + len(sw)].hex(), sw, 'seek_wait in dead test_enter_usb_disk_mode'),
        ]),
        'B9': ('Stop after 5 unplayable files, also in front', [
            edit(0x4b5cc4, '08006214', le(0), 'loop: nop (was bne skip_method != 1 -> keep skipping)'),
        ]),
    }
    assert img[0x338f8:0x338fc] == le(br(0x04, 'zero', 'zero', 0x4338f8, 0x433904)), 'not b 0x433904'
    assert img[0x338fc:0x33900] == b'\0\0\0\0'
    for pid, (desc, edits) in patches.items():
        new = bytearray(img)
        for e in edits:
            off = int(e['file_offset'], 16); n = bytes.fromhex(e['new'])
            new[off:off + len(n)] = n
            print(f"== {pid} {e['va']}: {e['note']}")
            for ins in md.disasm(n, int(e['va'], 16)):
                print(f'  {ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')
        d = os.path.join(work, pid)
        os.makedirs(d, exist_ok=True)
        json.dump({'target': 'usr/project/bin/player', 'id': pid, 'description': desc, 'stock_md5': stock_md5,
                   'patched_md5': hashlib.md5(new).hexdigest(), 'edits': edits},
                  open(os.path.join(d, 'patch.json'), 'w'), indent=2)
        print(f'wrote {d}/patch.json {hashlib.md5(new).hexdigest()}')


if __name__ == '__main__':
    main()
