"""A small MIPS32 assembler for the switch's code: text lines in, bytes out (labels, branch fix-ups).

Syntax: one instruction per item, `label:` alone defines a label, registers as $name, memory as off($reg),
branch and jump targets as labels or numbers.  Only the instructions the patches use are known.
"""
import re

REGS = ['zero', 'at', 'v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7',
        's0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 't8', 't9', 'k0', 'k1', 'gp', 'sp', 'fp', 'ra']
R = {('$' + n): i for i, n in enumerate(REGS)}

SPECIAL = {'addu': 0x21, 'subu': 0x23, 'and': 0x24, 'or': 0x25, 'xor': 0x26, 'nor': 0x27, 'slt': 0x2a, 'sltu': 0x2b,
           'sllv': 0x04, 'srlv': 0x06, 'srav': 0x07, 'movz': 0x0a, 'movn': 0x0b}
IMM = {'addiu': 0x09, 'slti': 0x0a, 'sltiu': 0x0b, 'andi': 0x0c, 'ori': 0x0d, 'xori': 0x0e}
MEM = {'lb': 0x20, 'lh': 0x21, 'lw': 0x23, 'lbu': 0x24, 'lhu': 0x25, 'sb': 0x28, 'sh': 0x29, 'sw': 0x2b}
SHIFT = {'sll': 0x00, 'srl': 0x02, 'sra': 0x03}
BR2 = {'beq': 4, 'bne': 5}
BR1 = {'blez': (6, 0), 'bgtz': (7, 0), 'bltz': (1, 0), 'bgez': (1, 1)}


def num(s):
    return int(s, 0)


def assemble(base, lines, ext=None):
    """lines: list of strings; ext: {name: address} for targets outside.  Returns (bytes, labels)."""
    ext = ext or {}
    items = []
    labels = {}
    for ln in lines:
        ln = ln.split(';')[0].strip()
        if not ln:
            continue
        if ln.endswith(':'):
            labels[ln[:-1]] = base + 4 * len(items)
            continue
        items.append(ln)
    def target(t):
        if t in labels: return labels[t]
        if t in ext: return ext[t]
        return num(t)
    words = []
    for k, ln in enumerate(items):
        pc = base + 4 * k
        m = re.match(r'(\S+)\s*(.*)', ln)
        op, rest = m.group(1), m.group(2)
        a = [x.strip() for x in rest.split(',')] if rest else []
        def br(off_t):
            off = (target(off_t) - (pc + 4)) >> 2
            assert -0x8000 <= off < 0x8000, ln
            return off & 0xffff
        if op == 'nop': w = 0
        elif op == 'move': w = R[a[1]] << 21 | R[a[0]] << 11 | 0x21
        elif op in SPECIAL:
            if op in ('sllv', 'srlv', 'srav'):   # rd, rt, rs
                w = R[a[2]] << 21 | R[a[1]] << 16 | R[a[0]] << 11 | SPECIAL[op]
            else:
                w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | SPECIAL[op]
        elif op == 'mul': w = 0x1c << 26 | R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x02
        elif op in IMM: w = IMM[op] << 26 | R[a[1]] << 21 | R[a[0]] << 16 | (num(a[2]) & 0xffff)
        elif op == 'li':
            v = num(a[1]); assert -0x8000 <= v < 0x8000, ln
            w = 0x09 << 26 | R[a[0]] << 16 | (v & 0xffff)
        elif op == 'lui': w = 0x0f << 26 | R[a[0]] << 16 | (num(a[1]) & 0xffff)
        elif op in SHIFT: w = R[a[1]] << 16 | R[a[0]] << 11 | num(a[2]) << 6 | SHIFT[op]
        elif op in MEM:
            off, reg = re.match(r'(-?\w*)\((\$\w+)\)', a[1]).groups()
            w = MEM[op] << 26 | R[reg] << 21 | R[a[0]] << 16 | ((num(off) if off else 0) & 0xffff)
        elif op in BR2: w = BR2[op] << 26 | R[a[0]] << 21 | R[a[1]] << 16 | br(a[2])
        elif op == 'beqz': w = 4 << 26 | R[a[0]] << 21 | br(a[1])
        elif op == 'bnez': w = 5 << 26 | R[a[0]] << 21 | br(a[1])
        elif op == 'b': w = 4 << 26 | br(a[0])
        elif op in BR1:
            o, rt = BR1[op]; w = o << 26 | R[a[0]] << 21 | rt << 16 | br(a[1])
        elif op in ('j', 'jal'):
            t = target(a[0]); assert (t & 0xf0000000) == (pc & 0xf0000000)
            w = (2 if op == 'j' else 3) << 26 | (t >> 2) & 0x03ffffff
        elif op in ('multu', 'divu'): w = R[a[0]] << 21 | R[a[1]] << 16 | (0x19 if op == 'multu' else 0x1b)
        elif op in ('mfhi', 'mflo'): w = R[a[0]] << 11 | (0x10 if op == 'mfhi' else 0x12)
        elif op == 'jr': w = R[a[0]] << 21 | 0x08
        elif op == 'jalr':
            rd, rs = ('$ra', a[0]) if len(a) == 1 else (a[0], a[1])
            w = R[rs] << 21 | R[rd] << 11 | 0x09
        else:
            raise ValueError('unknown: ' + ln)
        words.append(w)
    return b''.join(w.to_bytes(4, 'little') for w in words), labels


def hi(v): return ((v + 0x8000) >> 16) & 0xffff
def lo(v): return v & 0xffff if v & 0xffff < 0x8000 else (v & 0xffff) - 0x10000
