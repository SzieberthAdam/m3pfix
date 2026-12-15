"""Build the F17 patch: a tap on the "Updating media library" dialog cancels the update.

Usage: python -E -P gen_f17.py <stock player> <out patch.json>

umld_msg_handler (0x5fb790) is the message handler of the dialog shown while the library is scanned.
While a dialog is up, dist_message hands it every message first (dispatch_dlg_msg, 0x4202ac), touch
included. The stock handler already cancels on one message: key down (0x10) with key code 14, then
`cancel_scanning(0)`, which only sets `is_cancel`; the scanner threads stop at their next check, the
callback scanner_cb then sends 0x186a5 (done, with the song count) and the dialog closes as after a
normal update. This is the same cancel the player uses when USB is plugged in during a scan.
No button of the M3 Pro sends key code 14, so the cancel was unreachable.

The patch rewrites the 13 words 0x5fb7c4-0x5fb7f4 so that the touch-down message (0x186aa) also takes
the cancel path; the handler returns 1 (handled), so the touch goes nowhere else.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
START = 0x5fb7c4
CANCEL_SCANNING = 0x4e1620
OUT = 0x5fb7f8      # the next test of the stock handler (0x186a6 progress)
RET1 = 0x5fb974     # v0 = 1; return

ORIG = [
    'lw $v1, 0x3c($fp)', 'addiu $v0, $zero, 0x10', 'bne $v1, $v0, 0x5fb7f8', 'nop',
    'lw $v1, 0x40($fp)', 'addiu $v0, $zero, 0xe', 'bne $v1, $v0, 0x5fb7f8', 'nop',
    'move $a0, $zero', 'jal 0x4e1620', 'nop', 'b 0x5fb974', 'nop',
]


def br(op, rs, rt, pc, target):
    off = (target - (pc + 4)) >> 2
    assert -0x8000 <= off < 0x8000
    return op << 26 | rs << 21 | rt << 16 | (off & 0xffff)


V0, V1, A0, FP, ZERO = 2, 3, 4, 30, 0
NEW = [
    0x23 << 26 | FP << 21 | V1 << 16 | 0x3c,        # lw   v1, 0x3c(fp)      msg
    0x0f << 26 | V0 << 16 | 0x0001,                 # lui  v0, 1
    0x0d << 26 | V0 << 21 | V0 << 16 | 0x86aa,      # ori  v0, v0, 0x86aa    touch down
    br(4, V1, V0, START + 12, START + 36),          # beq  v1, v0, cancel
    0x09 << 26 | V0 << 16 | 0x10,                   # addiu v0, zero, 0x10   (delay slot)
    br(5, V1, V0, START + 20, OUT),                 # bne  v1, v0, OUT       not a key down
    0x23 << 26 | FP << 21 | V1 << 16 | 0x40,        # lw   v1, 0x40(fp)      key code (delay slot)
    0x09 << 26 | V0 << 16 | 0x0e,                   # addiu v0, zero, 0xe
    br(5, V1, V0, START + 32, OUT),                 # bne  v1, v0, OUT
    A0 << 11 | 0x21,                                # cancel: move a0, zero (also the bne delay slot)
    3 << 26 | CANCEL_SCANNING >> 2,                 # jal  cancel_scanning
    0,                                              # nop
    br(4, ZERO, ZERO, START + 48, RET1),            # b    RET1 (delay slot: the stock lw v1,0x3c(fp) at OUT)
]


def emulate(img, msg, wparam):
    """Run the patched words; returns ('cancel', a0) or ('out', None) / ('ret1', None)."""
    reg = [0] * 32
    mem = {0x3c: msg, 0x40: wparam}
    pc, npc, called = START, START + 4, None
    for _ in range(40):
        if pc == RET1:
            return ('cancel' if called is not None else 'ret1', called)
        if pc == OUT and npc != RET1:   # OUT is also the delay slot of the final b RET1: run it then
            return ('cancel' if called is not None else 'out', called)
        w = int.from_bytes(img[pc - BASE:pc - BASE + 4], 'little')
        op, rs, rt, imm = w >> 26, w >> 21 & 31, w >> 16 & 31, w & 0xffff
        simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt = npc + 4
        if w == 0:
            pass
        elif op == 0x23:
            assert rs == FP
            reg[rt] = mem[simm]
        elif op == 0x0f:
            reg[rt] = imm << 16
        elif op == 0x0d:
            reg[rt] = reg[rs] | imm
        elif op == 0x09:
            reg[rt] = (reg[rs] + simm) & 0xffffffff
        elif op in (4, 5):
            if (reg[rs] == reg[rt]) == (op == 4):
                nxt = npc + (simm << 2)
        elif op == 3:
            nxt = (pc & 0xf0000000) | (w & 0x3ffffff) << 2
        elif op == 0 and w & 0x3f == 0x21:
            reg[w >> 11 & 31] = (reg[rs] + reg[rt]) & 0xffffffff
        else:
            raise AssertionError(hex(w))
        if op == 3:
            assert nxt == CANCEL_SCANNING
            called = reg[A0]
            nxt = pc + 8   # cancel_scanning returns to the word after the delay slot
        reg[0] = 0
        pc, npc = npc, nxt
    raise AssertionError('no exit')


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    off = START - BASE
    got = [f'{i.mnemonic} {i.op_str}'.strip() for i in md.disasm(img[off:off + 4 * len(ORIG)], START)]
    assert got == ORIG, got
    new = bytearray(img)
    blob = b''.join(w.to_bytes(4, 'little') for w in NEW)
    new[off:off + len(blob)] = blob
    for i in md.disasm(blob, START):
        print(f'{i.address:x}: {i.mnemonic} {i.op_str}')
    # the word after the patch (delay slot of the last b) must be the harmless stock load
    nxt = next(md.disasm(img[OUT - BASE:OUT - BASE + 4], OUT))
    assert f'{nxt.mnemonic} {nxt.op_str}' == 'lw $v1, 0x3c($fp)'
    cases = [((0x186aa, 0), ('cancel', 0)), ((0x10, 0xe), ('cancel', 0)), ((0x10, 0x1c), ('out', None)),
             ((0x186a6, 5), ('out', None)), ((0x186ab, 0), ('out', None)), ((0x186a5, 9), ('out', None))]
    for (msg, wp), want in cases:
        res = emulate(new, msg, wp)
        print(f'msg {msg:#x} wparam {wp:#x} -> {res}')
        assert res == want, (msg, wp, res)
    stock = [emulate(img, m, w)[0] for (m, w), _ in cases[1:]]
    assert stock == ['cancel', 'out', 'out', 'out', 'out'], stock
    edits = [{'va': hex(START), 'file_offset': hex(off), 'orig': img[off:off + len(blob)].hex(), 'new': blob.hex(),
              'note': 'umld_msg_handler: touch down (0x186aa) also calls cancel_scanning(0), like key 14'}]
    json.dump({'target': 'usr/project/bin/player', 'id': 'F17',
               'description': 'A tap on the "Updating media library" dialog cancels the update',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
