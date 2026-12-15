"""Build the F8 patch: the right-edge letter bar of the lists picks the letter under the finger.

Usage: python -E -P gen_letter_bar.py <stock player> <out patch.json>

Stock: handle_right_vertical_scroll (0x69678c) adds up the finger's vertical movement in ctx+0x88 and
every 10 px calls adapter->0x24 (right_vertical_scroll_callback, 0x69d8dc) with +-1 letter, starting
from the letter of the first visible row. So the letter follows the distance dragged, not the finger.

New body (same address, same caller contract): the finger's list-local y (ctx+0x14) plus the tops of
the list view and all its parents (view+0x04, parent at view+0xb8) gives the screen y; the bar image
(quick_search_bar.png, 20 x 678, 28 slots of 24 px, first glyph at +8) is drawn by right_bar_draw at
screen y 77, so letter = clamp((y - 85) / 24, 0, 27) in '#abcdefghijklmnopqrstuvwxyz*'. The callback
is called with (letter - current letter), the current letter being file-adapter data +0x0c; the
callback clamps, finds the first item with that letter and draws the big letter as before.
Only the file-list callback is driven, because only its adapter data has that layout.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
VA = 0x69678c
FUNC_SIZE = 220
CALLBACK = 0x69d8dc
BAR_Y, GLYPH_TOP, PITCH, SLOTS = 77, 8, 24, 28
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, t0=8, t1=9, t2=10, t3=11, t4=12, t5=13, t6=14, t9=25, sp=29, ra=31)

PROG = [
    ('addiu', 'sp', 'sp', -24),
    ('sw', 'ra', 20, 'sp'),
    ('lw', 't0', 0x80, 'a0'),          # ctx
    ('sw', 'zero', 0x88, 't0'),        # the stock movement sum is not used any more
    ('lw', 't1', 0, 't0'),             # adapter
    ('lw', 't9', 0x24, 't1'),          # vertical scroll callback
    ('lui', 't6', CALLBACK >> 16),
    ('ori', 't6', 't6', CALLBACK & 0xffff),
    ('bne', 't9', 't6', 'out'),        # only the file-list callback
    ('lw', 't2', 0x38, 't1'),          # delay: file adapter data
    ('beqz', 't2', 'out'),
    ('lw', 't3', 0x14, 't0'),          # delay: finger y, local to the list view
    ('move', 't4', 'a0'),
    'up',
    ('lw', 't5', 4, 't4'),             # view top within its parent
    ('addu', 't3', 't3', 't5'),
    ('lw', 't4', 0xb8, 't4'),          # parent
    ('bnez', 't4', 'up'),
    ('nop',),
    ('addiu', 't3', 't3', -(BAR_Y + GLYPH_TOP)),
    ('slti', 't5', 't3', 0),
    ('movn', 't3', 'zero', 't5'),      # above the bar -> '#'
    ('li', 't6', PITCH),
    ('divu', 't3', 't6'),
    ('mflo', 't3'),
    ('slti', 't5', 't3', SLOTS),
    ('li', 't6', SLOTS - 1),
    ('movz', 't3', 't6', 't5'),        # below the bar -> '*'
    ('lw', 't5', 0xc, 't2'),           # current letter
    ('subu', 'a1', 't3', 't5'),
    ('beqz', 'a1', 'out'),
    ('nop',),
    ('jalr', 't9'),                    # callback(slv, letter - current); $a0 is still the list view
    ('nop',),
    'out',
    ('lw', 'ra', 20, 'sp'),
    ('jr', 'ra'),
    ('addiu', 'sp', 'sp', 24),
]


def assemble(prog, base):
    labels, pc = {}, base
    for it in prog:
        if isinstance(it, str): labels[it] = pc
        else: pc += 4
    out, pc = bytearray(), base

    def i_type(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)

    def br(op, rs, rt, lab):
        off = (labels[lab] - (pc + 4)) >> 2
        return i_type(op, rs, rt, off)

    for it in prog:
        if isinstance(it, str): continue
        m, a = it[0], it[1:]
        if m == 'nop': w = 0
        elif m == 'move': w = R[a[1]] << 21 | R[a[0]] << 11 | 0x21
        elif m == 'addu': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x21
        elif m == 'subu': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x23
        elif m == 'movz': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x0a
        elif m == 'movn': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x0b
        elif m == 'divu': w = R[a[0]] << 21 | R[a[1]] << 16 | 0x1b
        elif m == 'mflo': w = R[a[0]] << 11 | 0x12
        elif m == 'jr': w = R[a[0]] << 21 | 0x08
        elif m == 'jalr': w = R[a[0]] << 21 | 31 << 11 | 0x09
        elif m == 'li': w = i_type(0x09, 'zero', a[0], a[1])
        elif m == 'addiu': w = i_type(0x09, a[1], a[0], a[2])
        elif m == 'slti': w = i_type(0x0a, a[1], a[0], a[2])
        elif m == 'ori': w = i_type(0x0d, a[1], a[0], a[2])
        elif m == 'lui': w = i_type(0x0f, 'zero', a[0], a[1])
        elif m == 'lw': w = i_type(0x23, a[2], a[0], a[1])
        elif m == 'sw': w = i_type(0x2b, a[2], a[0], a[1])
        elif m == 'beqz': w = br(0x04, a[0], 'zero', a[1])
        elif m == 'bnez': w = br(0x05, a[0], 'zero', a[1])
        elif m == 'bne': w = br(0x05, a[0], a[1], a[2])
        else: raise ValueError(m)
        out += w.to_bytes(4, 'little')
        pc += 4
    return bytes(out)


def emulate(code, mem, a0):
    """Run the body with a word memory dict; returns (called_with_a1 or None, mem)."""
    words = [int.from_bytes(code[k:k + 4], 'little') for k in range(0, len(code), 4)]
    reg = [0] * 32
    reg[4], reg[29], reg[31] = a0, 0x7fff0000, 0xdead0000
    lo, called = 0, None
    pc, npc = VA, VA + 4
    s = lambda x: x - (1 << 32) if x & 0x80000000 else x
    for _ in range(10000):
        if pc == CALLBACK:  # stand-in for the callback: record and return
            called = s(reg[5]); pc, npc = reg[31], reg[31] + 4; continue
        if pc == 0xdead0000: return called, mem
        w = words[(pc - VA) >> 2]
        op, rs, rt, rd, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, dst, val = npc + 4, None, None
        if op == 0:
            if f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
            elif f == 0x23: dst, val = rd, (reg[rs] - reg[rt]) & 0xffffffff
            elif f == 0x0a: dst, val = (rd, reg[rs]) if reg[rt] == 0 else (None, None)
            elif f == 0x0b: dst, val = (rd, reg[rs]) if reg[rt] != 0 else (None, None)
            elif f == 0x1b: lo = reg[rs] // reg[rt]
            elif f == 0x12: dst, val = rd, lo
            elif f == 0x08: nxt = reg[rs]
            elif f == 0x09: dst, val, nxt = 31, pc + 8, reg[rs]
            elif w == 0: pass
            else: raise ValueError(hex(w))
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
        elif op == 0x0a: dst, val = rt, int(s(reg[rs]) < simm)
        elif op == 0x0d: dst, val = rt, reg[rs] | imm
        elif op == 0x0f: dst, val = rt, imm << 16
        elif op == 0x23: dst, val = rt, mem.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 0x2b: mem[(reg[rs] + simm) & 0xffffffff] = reg[rt]
        elif op in (4, 5):
            if (reg[rs] == reg[rt]) == (op == 4): nxt = npc + (simm << 2)
        else: raise ValueError(hex(w))
        if dst: reg[dst] = val
        pc, npc = npc, nxt
    raise RuntimeError('no return')


def run_case(code, y_local, tops, cur, cb=CALLBACK):
    mem, views = {}, [0x1000 * (k + 1) for k in range(len(tops))]
    for k, v in enumerate(views):
        mem[v + 4] = tops[k] & 0xffffffff
        mem[v + 0xb8] = views[k + 1] if k + 1 < len(views) else 0
    ctx, adapter, data = 0x9000, 0xa000, 0xb000
    mem[views[0] + 0x80] = ctx
    mem[ctx] = adapter; mem[ctx + 0x14] = y_local & 0xffffffff; mem[ctx + 0x88] = 37
    mem[adapter + 0x24] = cb; mem[adapter + 0x38] = data; mem[data + 0xc] = cur
    called, mem = emulate(code, mem, views[0])
    assert mem[ctx + 0x88] == 0
    return called


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    code = assemble(PROG, VA)
    assert len(code) <= FUNC_SIZE
    off = VA - BASE
    orig = img[off:off + len(code)]
    assert orig[:8] == bytes.fromhex('d8ffbd272400bfaf'), 'not the stock handle_right_vertical_scroll'
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for ins in md.disasm(code, VA):
        print(f'{ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')
    letter = lambda y: min(max((y - BAR_Y - GLYPH_TOP) // PITCH, 0), SLOTS - 1) if y >= BAR_Y + GLYPH_TOP else 0
    cases = 0
    for tops in ([33], [0, 33], [10, 23, 0]):
        for y in range(0, 800, 7):
            for cur in (0, 5, 27):
                yl = y - sum(tops)
                want = letter(y) - cur
                got = run_case(code, yl, tops, cur)
                assert got == (want if want else None), (tops, y, cur, got, want)
                cases += 1
    assert run_case(code, 300, [33], 0, cb=0x12345678) is None  # other adapters are left alone
    print(f'{cases + 1} emulated cases OK')
    new = bytearray(img)
    new[off:off + len(code)] = code
    json.dump({'target': 'usr/project/bin/player', 'id': 'F8',
               'description': 'List letter bar: the letter under the finger (absolute), not the distance dragged',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': [{'va': hex(VA), 'file_offset': hex(off), 'orig': orig.hex(), 'new': code.hex(),
                          'note': f'new handle_right_vertical_scroll body, {len(code)} of {FUNC_SIZE} bytes'}]},
              open(out, 'w'), indent=2)
    print('wrote', out, len(code), 'bytes', hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
