"""Small MIPS32 little-endian assembler and interpreter for the F18 generator (FW1.1.1 player).

Imported by gen_cue_files.py by file path (scripts run with python -E -P, so not from sys.path).
"""
import re

REGS = ['zero', 'at', 'v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7',
        's0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 't8', 't9', 'k0', 'k1', 'gp', 'sp', 'fp', 'ra']
R = {n: i for i, n in enumerate(REGS)}
U32 = 0xffffffff


def hi(addr):            # %hi with carry for a signed %lo
    return ((addr + 0x8000) >> 16) & 0xffff


def lo(addr):
    v = addr & 0xffff
    return v - 0x10000 if v & 0x8000 else v


# ------------------------------------------------------------------ assembler

class Asm:
    """Two-pass assembler: `src` lines are 'label:' or 'op a, b, c'; numbers may be any Python int literal."""
    RT = {'addu': 0x21, 'subu': 0x23, 'and': 0x24, 'or': 0x25, 'xor': 0x26, 'slt': 0x2a, 'sltu': 0x2b}
    IT = {'addiu': 9, 'slti': 0xa, 'sltiu': 0xb, 'andi': 0xc, 'ori': 0xd, 'xori': 0xe}
    MEM = {'lb': 0x20, 'lh': 0x21, 'lw': 0x23, 'lbu': 0x24, 'lhu': 0x25, 'sb': 0x28, 'sh': 0x29, 'sw': 0x2b}

    def __init__(self, base, src, syms=None):
        self.base = base
        self.syms = dict(syms or {})
        self.lines = []
        for ln in src.strip().splitlines():
            ln = ln.split('#')[0].strip()
            m = re.match(r'^(\w+):\s*(.*)$', ln)
            if m:
                self.syms[m.group(1)] = base + 4 * len(self.lines)
                ln = m.group(2).strip()
            if not ln:
                continue
            if ln.startswith('.byte'):
                vals = [int(x, 0) for x in ln[5:].split(',')]
                vals += [0] * (-len(vals) % 4)
                for k in range(0, len(vals), 4):
                    self.lines.append(('.word', [str(int.from_bytes(bytes(vals[k:k + 4]), 'little'))]))
                continue
            op, _, rest = ln.partition(' ')
            self.lines.append((op, [x.strip() for x in rest.split(',')] if rest.strip() else []))

    def num(self, s):
        s = s.strip()
        if s in self.syms:
            return self.syms[s]
        return int(eval(s, {'hi': hi, 'lo': lo, **self.syms}))

    def reg(self, s):
        return R[s.strip().lstrip('$')]

    def encode(self, k, op, a):
        pc = self.base + 4 * k
        rg, n = self.reg, self.num
        def br(target):
            off = (n(target) - (pc + 4)) >> 2
            assert -0x8000 <= off < 0x8000, (op, a)
            return off & 0xffff
        def mem(x):
            m = re.match(r'^(.*)\(\$?(\w+)\)$', x)
            return (n(m.group(1)) if m.group(1).strip() else 0) & 0xffff, R[m.group(2)]
        if op == '.word': return n(a[0]) & U32
        if op == 'nop': return 0
        if op in self.RT: return rg(a[1]) << 21 | rg(a[2]) << 16 | rg(a[0]) << 11 | self.RT[op]
        if op == 'move': return rg(a[1]) << 21 | rg(a[0]) << 11 | 0x21
        if op == 'sll': return rg(a[1]) << 16 | rg(a[0]) << 11 | (n(a[2]) & 31) << 6
        if op == 'srl': return rg(a[1]) << 16 | rg(a[0]) << 11 | (n(a[2]) & 31) << 6 | 2
        if op == 'jr': return rg(a[0]) << 21 | 8
        if op == 'jalr': return rg(a[0]) << 21 | 31 << 11 | 9
        if op in self.IT: return self.IT[op] << 26 | rg(a[1]) << 21 | rg(a[0]) << 16 | (n(a[2]) & 0xffff)
        if op == 'li':
            v = n(a[1]); assert -0x8000 <= v < 0x8000
            return 9 << 26 | rg(a[0]) << 16 | (v & 0xffff)
        if op == 'lui': return 0xf << 26 | rg(a[0]) << 16 | (n(a[1]) & 0xffff)
        if op in self.MEM:
            off, base = mem(a[1]); return self.MEM[op] << 26 | base << 21 | rg(a[0]) << 16 | off
        if op == 'beq': return 4 << 26 | rg(a[0]) << 21 | rg(a[1]) << 16 | br(a[2])
        if op == 'bne': return 5 << 26 | rg(a[0]) << 21 | rg(a[1]) << 16 | br(a[2])
        if op == 'beqz': return 4 << 26 | rg(a[0]) << 21 | br(a[1])
        if op == 'bnez': return 5 << 26 | rg(a[0]) << 21 | br(a[1])
        if op == 'b': return 4 << 26 | br(a[0])
        if op in ('j', 'jal'):
            t = n(a[0]); assert (t & 0xf0000000) == (pc & 0xf0000000)
            return (2 if op == 'j' else 3) << 26 | (t >> 2) & 0x03ffffff
        raise ValueError(f'{pc:#x}: {op} {a}')

    def code(self):
        return b''.join(self.encode(k, op, a).to_bytes(4, 'little') for k, (op, a) in enumerate(self.lines))


# ------------------------------------------------------------------ interpreter

class Mem:
    """Sparse byte memory: image segments loaded lazily from the ELF file, the rest zero."""
    def __init__(self, img, segs):
        self.img, self.segs, self.pages = img, segs, {}

    def page(self, a):
        p = a >> 12
        pg = self.pages.get(p)
        if pg is None:
            pg = bytearray(4096)
            base = p << 12
            for va, off, fsz, msz in self.segs:
                lo_, hi_ = max(base, va), min(base + 4096, va + fsz)
                if lo_ < hi_:
                    pg[lo_ - base:hi_ - base] = self.img[off + lo_ - va:off + hi_ - va]
            self.pages[p] = pg
        return pg

    def rb(self, a): return self.page(a)[a & 0xfff]
    def wb(self, a, v): self.page(a)[a & 0xfff] = v & 0xff
    def rw(self, a):
        assert a % 4 == 0, hex(a)
        pg = self.page(a); o = a & 0xfff
        return int.from_bytes(pg[o:o + 4], 'little')
    def ww(self, a, v):
        assert a % 4 == 0, hex(a)
        pg = self.page(a); o = a & 0xfff
        pg[o:o + 4] = (v & U32).to_bytes(4, 'little')
    def rh(self, a): return self.rb(a) | self.rb(a + 1) << 8
    def wh(self, a, v): self.wb(a, v); self.wb(a + 1, v >> 8)
    def read(self, a, n): return bytes(self.rb(a + i) for i in range(n))
    def write(self, a, b):
        for i, x in enumerate(b): self.wb(a + i, x)
    def cstr(self, a):
        out = bytearray()
        while True:
            c = self.rb(a)
            if c == 0: return bytes(out)
            out.append(c); a += 1


def s32(x): return x - (1 << 32) if x & 0x80000000 else x


class Cpu:
    def __init__(self, mem):
        self.m = mem
        self.r = [0] * 32
        self.hi = self.lo = 0
        self.stubs = {}
        self.count = 0

    def call(self, pc, args=(), stack_args=(), sp=0x7ff00000, limit=50_000_000):
        """Call a function at pc with the o32 convention; returns v0."""
        r = self.r
        for i, v in enumerate(args): r[4 + i] = v & U32
        r[29] = sp
        for i, v in enumerate(stack_args): self.m.ww(sp + 0x10 + 4 * i, v)
        RET = 0x0badf00c
        r[31] = RET
        self.run(pc, RET, limit)
        return r[2]

    def run(self, pc, stop, limit):
        r, m = self.r, self.m
        npc = pc + 4
        for _ in range(limit):
            r[0] = 0
            if pc == stop:
                return
            if pc in self.stubs:
                v = self.stubs[pc](self)
                if v is not None: r[2] = v & U32
                pc, npc = r[31], r[31] + 4
                continue
            w = m.rw(pc)
            self.count += 1
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if op == 0:
                if f == 0x21: r[rd] = (r[rs] + r[rt]) & U32
                elif f == 0x23: r[rd] = (r[rs] - r[rt]) & U32
                elif f == 0x24: r[rd] = r[rs] & r[rt]
                elif f == 0x25: r[rd] = r[rs] | r[rt]
                elif f == 0x26: r[rd] = r[rs] ^ r[rt]
                elif f == 0x27: r[rd] = ~(r[rs] | r[rt]) & U32
                elif f == 0x2a: r[rd] = int(s32(r[rs]) < s32(r[rt]))
                elif f == 0x2b: r[rd] = int(r[rs] < r[rt])
                elif f == 0x00: r[rd] = (r[rt] << sa) & U32
                elif f == 0x02: r[rd] = r[rt] >> sa
                elif f == 0x03: r[rd] = (s32(r[rt]) >> sa) & U32
                elif f == 0x04: r[rd] = (r[rt] << (r[rs] & 31)) & U32
                elif f == 0x06: r[rd] = r[rt] >> (r[rs] & 31)
                elif f == 0x0a:
                    if r[rt] == 0: r[rd] = r[rs]
                elif f == 0x0b:
                    if r[rt] != 0: r[rd] = r[rs]
                elif f == 0x08: nxt = r[rs]
                elif f == 0x09: r[rd] = pc + 8; nxt = r[rs]
                elif f == 0x10: r[rd] = self.hi
                elif f == 0x12: r[rd] = self.lo
                elif f == 0x18:
                    p = s32(r[rs]) * s32(r[rt]); self.lo, self.hi = p & U32, (p >> 32) & U32
                elif f == 0x19:
                    p = r[rs] * r[rt]; self.lo, self.hi = p & U32, (p >> 32) & U32
                elif f == 0x1b:
                    if r[rt]: self.lo, self.hi = r[rs] // r[rt], r[rs] % r[rt]
                elif f == 0x1a:
                    if r[rt]:
                        a, b = s32(r[rs]), s32(r[rt]); q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                        self.lo, self.hi = q & U32, (a - q * b) & U32
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 0x1f and f == 0x20 and sa == 0x10: r[rd] = (r[rt] & 0xff) - (0x100 if r[rt] & 0x80 else 0) & U32
            elif op == 0x1f and f == 0x20 and sa == 0x18: r[rd] = (r[rt] & 0xffff) - (0x10000 if r[rt] & 0x8000 else 0) & U32
            elif op == 0x09: r[rt] = (r[rs] + simm) & U32
            elif op == 0x0a: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0x0b: r[rt] = int(r[rs] < (simm & U32))
            elif op == 0x0c: r[rt] = r[rs] & imm
            elif op == 0x0d: r[rt] = r[rs] | imm
            elif op == 0x0e: r[rt] = r[rs] ^ imm
            elif op == 0x0f: r[rt] = imm << 16
            elif op == 0x20: v = m.rb((r[rs] + simm) & U32); r[rt] = (v - 0x100 if v & 0x80 else v) & U32
            elif op == 0x24: r[rt] = m.rb((r[rs] + simm) & U32)
            elif op == 0x21: v = m.rh((r[rs] + simm) & U32); r[rt] = (v - 0x10000 if v & 0x8000 else v) & U32
            elif op == 0x25: r[rt] = m.rh((r[rs] + simm) & U32)
            elif op == 0x23: r[rt] = m.rw((r[rs] + simm) & U32)
            elif op == 0x28: m.wb((r[rs] + simm) & U32, r[rt])
            elif op == 0x29: m.wh((r[rs] + simm) & U32, r[rt])
            elif op == 0x2b: m.ww((r[rs] + simm) & U32, r[rt])
            elif op == 4:
                if r[rs] == r[rt]: nxt = (npc + (simm << 2)) & U32
            elif op == 5:
                if r[rs] != r[rt]: nxt = (npc + (simm << 2)) & U32
            elif op == 6:
                if s32(r[rs]) <= 0: nxt = (npc + (simm << 2)) & U32
            elif op == 7:
                if s32(r[rs]) > 0: nxt = (npc + (simm << 2)) & U32
            elif op == 1 and rt in (0, 1):
                if (s32(r[rs]) < 0) == (rt == 0): nxt = (npc + (simm << 2)) & U32
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('instruction limit')
