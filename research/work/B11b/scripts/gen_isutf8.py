"""Build the B11b patch: a strict UTF-8 check in place of IsUtf8 (VA 0x539098) in the FW1.1.1 player.

Usage: python -E -P gen_isutf8.py <player> <out patch.json>

The stock IsUtf8 is a heuristic for Chinese text: it tracks only 2-byte sequences and wants their byte
count to be a multiple of 3, without resetting between characters, so "KOMOR ÖRÖM" (C3 96 twice) is
rejected and, after the B11 patch, converted again as CP1250 ("KOMOR Ă–RĂ–M").
The new body keeps the contract of its one caller (charsetConvert+0x2a8):
0 = not UTF-8 (go on to the ANSI path), 1 = UTF-8 (copied as is), 2 = starts with a UTF-8 BOM.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

VA = 0x539098
FILE_OFF = VA - 0x400000
FUNC_SIZE = 896
R = dict(zero=0, v0=2, a0=4, a1=5, t0=8, t1=9, t2=10, t3=11, t4=12, t5=13, ra=31)

# (label | (mnemonic, args...)); branch targets are labels.
PROG = [
    ('blez', 'a1', 'ret0'),             # len <= 0 -> 0
    ('move', 'v0', 'zero'),
    ('slti', 't0', 'a1', 3),
    ('bnez', 't0', 'loop'),
    ('move', 't1', 'zero'),             # i = 0
    ('lbu', 't2', 0, 'a0'),
    ('li', 't3', 0xef),
    ('bne', 't2', 't3', 'loop'),
    ('lbu', 't2', 1, 'a0'),
    ('li', 't3', 0xbb),
    ('bne', 't2', 't3', 'loop'),
    ('lbu', 't2', 2, 'a0'),
    ('li', 't3', 0xbf),
    ('bne', 't2', 't3', 'loop'),
    ('nop',),
    ('jr', 'ra'),
    ('li', 'v0', 2),                    # BOM -> 2
    'loop',
    ('slt', 't0', 't1', 'a1'),
    ('beqz', 't0', 'ret1'),             # end of text -> 1
    ('addu', 't4', 'a0', 't1'),
    ('lbu', 't2', 0, 't4'),
    ('beqz', 't2', 'ret0'),             # NUL inside the length -> 0 (as the stock code)
    ('sltiu', 't0', 't2', 0x80),
    ('bnez', 't0', 'loop'),             # ASCII
    ('addiu', 't1', 't1', 1),
    ('sltiu', 't0', 't2', 0xc2),
    ('bnez', 't0', 'ret0'),             # 80..C1: stray continuation or overlong lead
    ('sltiu', 't0', 't2', 0xe0),
    ('bnez', 't0', 'cont'),
    ('li', 't5', 1),                    # C2..DF: 1 continuation byte
    ('sltiu', 't0', 't2', 0xf0),
    ('bnez', 't0', 'cont'),
    ('li', 't5', 2),                    # E0..EF: 2
    ('sltiu', 't0', 't2', 0xf5),
    ('beqz', 't0', 'ret0'),             # F5..FF -> 0
    ('li', 't5', 3),                    # F0..F4: 3
    'cont',
    ('slt', 't0', 't1', 'a1'),
    ('beqz', 't0', 'ret0'),             # cut short -> 0
    ('addu', 't4', 'a0', 't1'),
    ('lbu', 't2', 0, 't4'),
    ('andi', 't2', 't2', 0xc0),
    ('li', 't3', 0x80),
    ('bne', 't2', 't3', 'ret0'),        # not 10xxxxxx -> 0
    ('addiu', 't5', 't5', -1),
    ('bnez', 't5', 'cont'),
    ('addiu', 't1', 't1', 1),
    ('b', 'loop'),
    ('nop',),
    'ret1',
    ('jr', 'ra'),
    ('li', 'v0', 1),
    'ret0',
    ('jr', 'ra'),
    ('move', 'v0', 'zero'),
]


def assemble(prog, base):
    labels, pc = {}, base
    for it in prog:
        if isinstance(it, str):
            labels[it] = pc
        else:
            pc += 4
    out, pc = bytearray(), base

    def i_type(op, rs, rt, imm):
        return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)

    def br(op, rs, rt, lab):
        off = (labels[lab] - (pc + 4)) >> 2
        assert -0x8000 <= off < 0x8000
        return i_type(op, rs, rt, off)

    for it in prog:
        if isinstance(it, str):
            continue
        m, a = it[0], it[1:]
        if m == 'nop': w = 0
        elif m == 'move': w = R[a[1]] << 21 | R[a[0]] << 11 | 0x21
        elif m == 'addu': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x21
        elif m == 'slt': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x2a
        elif m == 'jr': w = R[a[0]] << 21 | 0x08
        elif m == 'li': w = i_type(0x09, 'zero', a[0], a[1])
        elif m == 'addiu': w = i_type(0x09, a[1], a[0], a[2])
        elif m == 'slti': w = i_type(0x0a, a[1], a[0], a[2])
        elif m == 'sltiu': w = i_type(0x0b, a[1], a[0], a[2])
        elif m == 'andi': w = i_type(0x0c, a[1], a[0], a[2])
        elif m == 'lbu': w = i_type(0x24, a[2], a[0], a[1])
        elif m == 'beqz': w = br(0x04, a[0], 'zero', a[1])
        elif m == 'bnez': w = br(0x05, a[0], 'zero', a[1])
        elif m == 'bne': w = br(0x05, a[0], a[1], a[2])
        elif m == 'b': w = br(0x04, 'zero', 'zero', a[0])
        elif m == 'blez': w = br(0x06, a[0], 'zero', a[1])
        else: raise ValueError(m)
        out += w.to_bytes(4, 'little')
        pc += 4
    return bytes(out)


def emulate(code, data):
    """Run the new body on `data` (a Python model of the MIPS semantics, delay slots included)."""
    words = [int.from_bytes(code[k:k + 4], 'little') for k in range(0, len(code), 4)]
    reg = [0] * 32
    mem = bytes(data) + b'\0'
    reg[4], reg[5], reg[31] = 0x10000000, len(data), 0xdead0000
    pc, npc = VA, VA + 4
    for _ in range(100000):
        w = words[(pc - VA) >> 2]
        op, rs, rt, rd, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 63
        imm = w & 0xffff
        simm = imm - 0x10000 if imm & 0x8000 else imm
        s = lambda x: x - (1 << 32) if x & 0x80000000 else x
        nxt, val, dst = npc + 4, None, None
        if op == 0:
            if f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
            elif f == 0x2a: dst, val = rd, int(s(reg[rs]) < s(reg[rt]))
            elif f == 0x08: nxt = reg[rs]
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
        elif op == 0x0a: dst, val = rt, int(s(reg[rs]) < simm)
        elif op == 0x0b: dst, val = rt, int(reg[rs] < (simm & 0xffffffff))
        elif op == 0x0c: dst, val = rt, reg[rs] & imm
        elif op == 0x24: dst, val = rt, mem[(reg[rs] + simm) - 0x10000000]
        elif op in (4, 5, 6):
            t = {4: reg[rs] == reg[rt], 5: reg[rs] != reg[rt], 6: s(reg[rs]) <= 0}[op]
            if t: nxt = npc + (simm << 2)
        else: raise ValueError(hex(w))
        if dst: reg[dst] = val
        pc, npc = npc, nxt
        if pc == 0xdead0000:
            return reg[2]
    raise RuntimeError('no return')


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    code = assemble(PROG, VA)
    assert len(code) <= FUNC_SIZE
    orig = img[FILE_OFF:FILE_OFF + len(code)]
    assert orig[:8] == bytes.fromhex('c8ffbd273400bfaf'), 'not the stock IsUtf8 prologue'
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for ins in md.disasm(code, VA):
        print(f'{ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')
    cases = [
        ('KOMOR ÖRÖM'.encode(), 1), ('Quart / Quintett'.encode(), 1), ('Árvíztűrő tükörfúrógép'.encode(), 1),
        ('Gönül Yolu'.encode(), 1), ('中文歌曲'.encode(), 1), ('😀 emoji'.encode(), 1), (b'\xef\xbb\xbfabc', 2),
        ('KOMOR ÖRÖM'.encode('cp1250'), 0), ('Árvíztűrő'.encode('cp1250'), 0), ('中文'.encode('gbk'), 0),
        (b'\xc3', 0), (b'ab\xe2\x80', 0), (b'\xc0\x80', 0), (b'\xf5\x80\x80\x80', 0), (b'a\x00b', 0), (b'', 0),
        (b'\x80abc', 0), ('Café'.encode('latin-1'), 0),
    ]
    for data, want in cases:
        got = emulate(code, data)
        assert got == want, (data, got, want)
    print(f'{len(cases)} emulated cases OK')
    new = bytearray(img)
    new[FILE_OFF:FILE_OFF + len(code)] = code
    json.dump({
        'target': 'usr/project/bin/player', 'id': 'B11b',
        'description': 'IsUtf8 (0x539098): strict UTF-8 check, so valid UTF-8 tags (M4A, FLAC, ID3v2.4) '
                       'are not converted again by the ANSI path',
        'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
        'edits': [{'va': hex(VA), 'file_offset': hex(FILE_OFF), 'orig': orig.hex(), 'new': code.hex(),
                   'note': f'new IsUtf8 body, {len(code)} of {FUNC_SIZE} bytes; the rest of the old body is dead'}],
    }, open(out, 'w'), indent=2)
    print('wrote', out, len(code), 'bytes')


if __name__ == '__main__':
    main()
