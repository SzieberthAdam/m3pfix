"""Build the B5b patch: rows click when the fling velocity is small, not only when it is exactly 0.

Usage: python -E -P gen_vel_tol.py <stock player> <out patch.json> [--tol N] [--out-bin <patched copy>]

item_touch_event (0x69f5a8, the file browser rows of create_slv_file_item) and
scroll_text_touch_event (0x697ce0, create_scroll_text_view_ex) end a tap on the fling message
(type 2, a1 = vx, a2 = vy from loop_touch) and call the click callback obj+0x58 only if
obj+0xc8 == 0, obj+0xcc == 0, vx == 0 and vy == 0.
loop_touch truncates v = dx / dt_us * 1000 * 6.0, so 1 px of dejitter residual between the last
move sample and the release sample already gives |v| = 1 and the tap is lost.

The patch rewrites the 19 words from the type-2 test to the callback load in place (no cave):
the redundant -O0 reloads of obj are folded, the freed words hold |vx| <= T and |vy| <= T as
(v + T) <=u 2T, with T in one `addiu $v1,$zero,T` (the only word m3pfix needs to change).
The last edited word is a branch whose delay slot is the unchanged `lw $v0,0x40($fp)` of the call path.
T = 0 is the stock behaviour (checked by emulation below).
"""
import argparse, hashlib, json, sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
ZERO, V0, V1, A0, FP = 0, 2, 3, 4, 30

# handler name, start of the type-2 test block, fail label (return 1), call path start
SITES = [
    ('item_touch_event', 0x69f954, 0x69f9c8, 0x69f99c),
    ('scroll_text_touch_event', 0x6980a4, 0x698118, 0x6980ec),
]
NWORDS = 18          # words B .. B+0x44 are rewritten; B+0x48 (call path start) stays and becomes a delay slot


def lw(rt, off, base): return 0x8c000000 | base << 21 | rt << 16 | (off & 0xffff)
def addiu(rt, rs, imm): return 0x24000000 | rs << 21 | rt << 16 | (imm & 0xffff)
def addu(rd, rs, rt): return rs << 21 | rt << 16 | rd << 11 | 0x21
def sltu(rd, rs, rt): return rs << 21 | rt << 16 | rd << 11 | 0x2b
def sll(rd, rt, sa): return rt << 16 | rd << 11 | sa << 6
def bne(rs, rt, pc, tgt): return 0x14000000 | rs << 21 | rt << 16 | (((tgt - pc - 4) >> 2) & 0xffff)
def beq(rs, rt, pc, tgt): return 0x10000000 | rs << 21 | rt << 16 | (((tgt - pc - 4) >> 2) & 0xffff)
NOP = 0


def stock_block(b, fail):
    """The expected stock words (checked against the file, so a wrong address cannot slip through)."""
    w = [lw(V0, 0x40, FP), lw(V0, 0xc8, V0), None, NOP,
         lw(V0, 0x40, FP), lw(V0, 0xcc, V0), None, NOP,
         lw(V0, 0x44, FP), None, NOP,
         lw(V0, 0x48, FP), None, NOP,
         lw(V0, 0x40, FP), lw(V0, 0x58, V0), None, NOP]
    for i, x in ((2, 'bne'), (6, 'bne'), (9, 'bne'), (12, 'bne'), (16, 'beq')):
        w[i] = (bne if x == 'bne' else beq)(V0, ZERO, b + 4 * i, fail)
    return w


def new_block(b, fail, tol):
    pc = lambda i: b + 4 * i
    return [
        (lw(V0, 0x40, FP), 'lw    $v0,0x40($fp)   obj'),
        (lw(V1, 0xc8, V0), 'lw    $v1,0xc8($v0)   last |dx|'),
        (bne(V1, ZERO, pc(2), fail), 'bnez  $v1,fail'),
        (lw(V1, 0xcc, V0), 'lw    $v1,0xcc($v0)   last |dy| (delay slot)'),
        (bne(V1, ZERO, pc(4), fail), 'bnez  $v1,fail'),
        (addiu(V1, ZERO, tol), f'addiu $v1,$zero,{tol}     T = velocity tolerance (delay slot; the m3pfix word)'),
        (lw(V0, 0x44, FP), 'lw    $v0,0x44($fp)   vx'),
        (addu(V0, V0, V1), 'addu  $v0,$v0,$v1     vx + T'),
        (sll(A0, V1, 1), 'sll   $a0,$v1,1       2T'),
        (sltu(V0, A0, V0), 'sltu  $v0,$a0,$v0     2T <u vx + T  <=>  |vx| > T'),
        (bne(V0, ZERO, pc(10), fail), 'bnez  $v0,fail'),
        (lw(V0, 0x48, FP), 'lw    $v0,0x48($fp)   vy (delay slot)'),
        (addu(V0, V0, V1), 'addu  $v0,$v0,$v1     vy + T'),
        (sltu(V0, A0, V0), 'sltu  $v0,$a0,$v0     |vy| > T'),
        (bne(V0, ZERO, pc(14), fail), 'bnez  $v0,fail'),
        (lw(V0, 0x40, FP), 'lw    $v0,0x40($fp)   obj (delay slot)'),
        (lw(V0, 0x58, V0), 'lw    $v0,0x58($v0)   click callback'),
        (beq(V0, ZERO, pc(17), fail), 'beqz  $v0,fail        (delay slot: the unchanged lw $v0,0x40($fp) of the call path)'),
    ]


# ---- tiny MIPS emulator for the instructions above --------------------------------------------
M32 = 0xffffffff


def s32(x): return x - (1 << 32) if x & 0x80000000 else x


def emulate(img, start, fail, stop, mem):
    """Run from start until PC == fail (no click) or PC == stop (click path reached)."""
    r = [0] * 32
    r[FP] = 0x7f000000
    pc, delay_target, steps = start, None, 0
    while True:
        if pc == fail and delay_target is None:
            return False, r
        if pc == stop and delay_target is None:
            return True, r
        steps += 1
        assert steps < 200, 'runaway'
        w = int.from_bytes(img[pc - BASE:pc - BASE + 4], 'little')
        op, rs, rt, rd, sa, fn = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31, (w >> 6) & 31, w & 63
        imm = w & 0xffff
        simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, taken = pc + 4, None
        if w == 0:
            pass
        elif op == 0x23:
            r[rt] = mem.get((r[rs] + simm) & M32, 0) & M32
        elif op == 0x09:
            r[rt] = (r[rs] + simm) & M32
        elif op == 0 and fn == 0x21:
            r[rd] = (r[rs] + r[rt]) & M32
        elif op == 0 and fn == 0x2b:
            r[rd] = int(r[rs] < r[rt])
        elif op == 0 and fn == 0x00:
            r[rd] = (r[rt] << sa) & M32
        elif op in (4, 5):
            cond = (r[rs] == r[rt]) if op == 4 else (r[rs] != r[rt])
            taken = (pc + 4 + (simm << 2)) if cond else pc + 8
        else:
            raise AssertionError(f'unemulated {w:08x} at {pc:#x}')
        r[0] = 0
        if delay_target is not None:
            nxt, delay_target = delay_target, None
        elif taken is not None:
            delay_target = taken
        pc = nxt


def run_case(img, b, fail, call, c8, cc, vx, vy, cb):
    fp, obj = 0x7f000000, 0x10000000
    mem = {fp + 0x40: obj, fp + 0x44: vx & M32, fp + 0x48: vy & M32,
           obj + 0xc8: c8, obj + 0xcc: cc, obj + 0x58: cb}
    clicked, regs = emulate(img, b, fail, call + 4, mem)
    if clicked:   # the call path continues with lw $v0,0x58($v0): $v0 must hold obj there
        assert regs[V0] == obj
    return clicked


def branch_targets(img, lo, hi):
    """Every branch/jump target in .text that falls in [lo, hi)."""
    hits = []
    text_lo, text_hi = TEXT
    for i in range(text_lo, text_hi - 3, 4):
        w = int.from_bytes(img[i - BASE:i - BASE + 4], 'little')
        op = w >> 26
        if op in (4, 5, 6, 7) or (op == 1 and ((w >> 16) & 31) in (0, 1, 16, 17)):
            imm = w & 0xffff
            t = i + 4 + ((imm - 0x10000 if imm & 0x8000 else imm) << 2)
        elif op in (2, 3):
            t = ((i + 4) & 0xf0000000) | ((w & 0x03ffffff) << 2)
        else:
            continue
        if lo <= t < hi:
            hits.append((i, t))
    return hits


def dis(img, va, n, mark=()):
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    out = []
    for ins in md.disasm(bytes(img[va - BASE: va - BASE + 4 * n]), va):
        m = '>' if ins.address in mark else ' '
        out.append(f'   {m} {ins.address:08x}: {ins.bytes.hex()}  {ins.mnemonic:8} {ins.op_str}')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('player'); ap.add_argument('out_json')
    ap.add_argument('--tol', type=int, default=2)
    ap.add_argument('--out-bin')
    a = ap.parse_args()
    assert 0 <= a.tol <= 0x3fff
    img = bytearray(open(a.player, 'rb').read())
    global TEXT
    with open(a.player, 'rb') as f:
        t = ELFFile(f).get_section_by_name('.text')
        TEXT = (t['sh_addr'], t['sh_addr'] + t['sh_size'])
        assert t['sh_addr'] - t['sh_offset'] == BASE
    stock_md5 = hashlib.md5(img).hexdigest()
    new = bytearray(img)
    edits = []
    print(f'stock md5 {stock_md5}')

    for name, b, fail, call in SITES:
        exp = stock_block(b, fail)
        off = b - BASE
        got = [int.from_bytes(img[off + 4 * i: off + 4 * i + 4], 'little') for i in range(NWORDS)]
        assert got == exp, f'{name}: stock words differ'
        assert int.from_bytes(img[call - BASE: call - BASE + 4], 'little') == lw(V0, 0x40, FP)
        # no outside branch may land inside the rewritten words (B itself is reached by fall-through)
        inside = [(s, t) for s, t in branch_targets(img, b, b + 4 * NWORDS)]
        assert not inside, f'{name}: branches into the block: {inside}'
        words = new_block(b, fail, a.tol)
        assert len(words) == NWORDS
        blob = b''.join(w.to_bytes(4, 'little') for w, _ in words)
        new[off: off + len(blob)] = blob
        edits.append({'va': hex(b), 'file_offset': hex(off), 'orig': img[off:off + len(blob)].hex(), 'new': blob.hex(),
                      'note': f'{name}: click on the fling message if |vx| <= T and |vy| <= T (stock: vx == vy == 0); '
                              f'T = {a.tol} is the low half of the word at {b + 0x14:#x} (addiu $v1,$zero,T)'})
        print(f'\n== {name}: {b:#x}..{b + 4 * NWORDS - 1:#x} (file {off:#x}, {4 * NWORDS} bytes)')
        print('  before:'); print(dis(img, b, NWORDS + 1, mark=range(b, b + 4 * NWORDS)))
        print('  after:'); print(dis(new, b, NWORDS + 1, mark=range(b, b + 4 * NWORDS)))
        print('  words:')
        for i, (w, c) in enumerate(words):
            print(f'     {b + 4 * i:08x}: {w:08x}  {c}')

        # emulation: stock, patched with T, patched with T = 0
        zero = bytearray(img)
        zblob = b''.join(w.to_bytes(4, 'little') for w, _ in new_block(b, fail, 0))
        zero[off: off + len(zblob)] = zblob
        vals = list(range(-12, 13)) + [0x7fff, -0x8000, 0x7fffffff, -0x80000000, 0x7ffffffe, -0x7fffffff]
        n = 0
        for c8 in (0, 1, 5):
            for cc in (0, 1, 7):
                for cb in (0, 0x6f0000):
                    for vx in vals:
                        for vy in vals:
                            want_stock = c8 == 0 and cc == 0 and vx == 0 and vy == 0 and cb != 0
                            want_tol = c8 == 0 and cc == 0 and abs(vx) <= a.tol and abs(vy) <= a.tol and cb != 0
                            assert run_case(img, b, fail, call, c8, cc, vx, vy, cb) == want_stock
                            assert run_case(zero, b, fail, call, c8, cc, vx, vy, cb) == want_stock
                            assert run_case(new, b, fail, call, c8, cc, vx, vy, cb) == want_tol
                            n += 1
        print(f'  emulation: {n} cases x 3 (stock, T=0 == stock, T={a.tol} == |vx|,|vy| <= {a.tol}) ok')

    patched_md5 = hashlib.md5(new).hexdigest()
    diff = sum(1 for x, y in zip(img, new) if x != y)
    print(f'\npatched md5 {patched_md5}, differing bytes: {diff}')
    spec = {'target': 'usr/project/bin/player', 'id': 'B5b',
            'description': f'File browser rows and scroll text views: a tap clicks when |vx| and |vy| <= {a.tol} '
                           '(stock: only at exactly zero fling velocity)',
            'stock_md5': stock_md5, 'patched_md5': patched_md5,
            'parameter': {'name': 'velocity tolerance T', 'default': a.tol, 'factory_equivalent': 0,
                          'words': [hex(b + 0x14) for _, b, _, _ in SITES],
                          'encoding': 'addiu $v1,$zero,T = 0x2403TTTT (little-endian in the file: TT TT 03 24), 0 <= T <= 0x3fff',
                          'note': 'off = write the orig bytes back; T = 0 behaves like stock but is not byte-identical'},
            'edits': edits}
    json.dump(spec, open(a.out_json, 'w'), indent=2)
    print('wrote', a.out_json)
    if a.out_bin:
        open(a.out_bin, 'wb').write(new)
        print('wrote', a.out_bin)


if __name__ == '__main__':
    main()
