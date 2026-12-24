"""B19: run the stock MP3 splitter's fmt_read_header and fmt_seek (FW1.1.1 player) on synthetic files.

A MIPS32 + FPU interpreter over the stock player's load segments; library calls (PLT) and the libgcc 64-bit helpers
are Python stubs, and the splitter's I/O object (+0x24 read, +0x28 seek, +0x2c tell, +0x30 eof, +0x3c ioctl) reads a bytes
object.  Usage (repository root):  python -E -P research/work/B19/scripts/b19_emu.py
"""
import math
import os
import struct
import sys

from elftools.elf.elffile import ELFFile

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from plt import plt_names                                   # noqa: E402

PLAYER = 'firmware/rootfs/out/usr/project/bin/player'
FMT_READ_HEADER, FMT_SEEK = 0x8b977c, 0x8b7ed4
DIVDI3, UDIVDI3, FIXDFDI, FLOATDIDF = 0x9f6520, None, 0x9f6160, 0x9f6460
RET = 0x00dead00
CTX_SIZE = 0x8d0

f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
fbits = lambda x: struct.unpack('<I', struct.pack('<f', x))[0]
bitsf = lambda b: struct.unpack('<f', struct.pack('<I', b & 0xffffffff))[0]
u = lambda x: x & 0xffffffff
s32 = lambda x: (x & 0xffffffff) - (1 << 32) if x & 0x80000000 else x & 0xffffffff
s64 = lambda x: (x & (1 << 64) - 1) - (1 << 64) if x & 1 << 63 else x & (1 << 64) - 1


class Mem:
    def __init__(self, img, segs): self.img, self.segs, self.p = img, segs, {}
    def pg(self, a):
        k = a >> 12
        if k not in self.p:
            b = bytearray(4096); base = k << 12
            for va, off, fsz in self.segs:
                lo, hi = max(base, va), min(base + 4096, va + fsz)
                if lo < hi: b[lo - base:hi - base] = self.img[off + lo - va:off + hi - va]
            self.p[k] = b
        return self.p[k]
    def rb(self, a): return self.pg(a)[a & 0xfff]
    def wb(self, a, v): self.pg(a)[a & 0xfff] = v & 0xff
    def r32(self, a): return int.from_bytes(bytes(self.rb(a + i) for i in range(4)), 'little')
    def w32(self, a, v):
        for i in range(4): self.wb(a + i, v >> 8 * i)
    def get(self, a, n): return bytes(self.rb(a + i) for i in range(n))
    def put(self, a, b):
        for i, x in enumerate(b): self.wb(a + i, x)


class Cpu:
    def __init__(self, path=PLAYER, img=None):
        img = img if img is not None else open(path, 'rb').read()
        e = ELFFile(open(path, 'rb'))
        segs = [(s['p_vaddr'], s['p_offset'], s['p_filesz']) for s in e.iter_segments() if s['p_type'] == 'PT_LOAD']
        self.text_end = segs[0][0] + segs[0][2]
        self.img, self.m = img, Mem(img, segs)
        self.r, self.f = [0] * 32, [0] * 32
        self.hi = self.lo = self.cc = 0
        self.heap = 0x20000000
        self.stubs = {}
        self.plt = plt_names(path)
        self.calls = []
        names = {}
        for a, n in self.plt.items(): names[n] = a
        r = self.r
        def memset(c):
            for k in range(r[6]): c.m.wb(r[4] + k, r[5])
            return r[4]
        def memcpy(c): c.m.put(r[4], c.m.get(r[5], r[6])); return r[4]
        def strncmp(c):
            for k in range(r[6]):
                a, b = c.m.rb(r[4] + k), c.m.rb(r[5] + k)
                if a != b: return a - b
                if a == 0: return 0
            return 0
        def strlen(c):
            n = 0
            while c.m.rb(r[4] + n): n += 1
            return n
        def strcpy(c):
            n = 0
            while True:
                v = c.m.rb(r[5] + n); c.m.wb(r[4] + n, v); n += 1
                if not v: return r[4]
        def strncpy(c):
            z = False
            for k in range(r[6]):
                v = 0 if z else c.m.rb(r[5] + k); z = z or v == 0; c.m.wb(r[4] + k, v)
            return r[4]
        def memcmp(c):
            for k in range(r[6]):
                a, b = c.m.rb(r[4] + k), c.m.rb(r[5] + k)
                if a != b: return a - b
            return 0
        lib = dict(memmove=memcpy, memcmp=memcmp, strncpy=strncpy, memset=memset, memcpy=memcpy, strncmp=strncmp, strlen=strlen, strcpy=strcpy,
                   malloc=lambda c: c.alloc(r[4]), calloc=lambda c: c.alloc(r[4] * r[5]), free=lambda c: 0,
                   printf=lambda c: 0, puts=lambda c: 0, fprintf=lambda c: 0, strtol=lambda c: 0,
                   strdup=lambda c: 0, sprintf=lambda c: 0, snprintf=lambda c: 0)
        for n, fn in lib.items():
            if n in names: self.stubs[names[n]] = fn
        def divdi3(c):
            a, b = s64(r[4] | r[5] << 32), s64(r[6] | r[7] << 32)
            q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            q &= (1 << 64) - 1; r[3] = q >> 32; return q & 0xffffffff
        def fixdfdi(c):
            v = int(math.trunc(c.d(12))) & (1 << 64) - 1; r[3] = v >> 32; return v & 0xffffffff
        def floatdidf(c): c.setd(0, float(s64(r[4] | r[5] << 32)))
        self.stubs[DIVDI3] = divdi3; self.stubs[FIXDFDI] = fixdfdi; self.stubs[FLOATDIDF] = floatdidf

    def alloc(self, n):
        a = self.heap; self.heap += (n + 64) & ~15; return a
    def d(self, k): return struct.unpack('<d', struct.pack('<II', self.f[k], self.f[k + 1]))[0]
    def setd(self, k, v): self.f[k], self.f[k + 1] = struct.unpack('<II', struct.pack('<d', v))

    def call(self, pc, *args, stack=()):
        r = self.r
        r[29] = 0x7ff00000; r[31] = RET; r[25] = pc
        for k, v in enumerate(args): r[4 + k] = u(v)
        for k, v in enumerate(stack): self.m.w32(r[29] + 0x10 + 4 * k, u(v))
        self.run(pc)
        return r[2], r[3]

    def run(self, pc, limit=200_000_000):
        r, m, f = self.r, self.m, self.f
        npc = pc + 4
        img = self.img
        for _ in range(limit):
            r[0] = 0
            if pc == RET: return
            if pc in self.stubs:
                v = self.stubs[pc](self)
                if v is not None: r[2] = u(v)
                pc = r[31]; npc = pc + 4
                continue
            if pc in self.plt: raise RuntimeError(f'no stub for {self.plt[pc]} (from {r[31]:#x})')
            assert 0x400000 <= pc < self.text_end, f'pc {pc:#x} from {r[31]:#x}'
            w = int.from_bytes(img[pc - 0x400000:pc - 0x400000 + 4], 'little')
            op, rs, rt, rd, sa, fn = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            ea = u(r[rs] + simm)
            if op == 0:
                if fn == 0x21: r[rd] = u(r[rs] + r[rt])
                elif fn == 0x23: r[rd] = u(r[rs] - r[rt])
                elif fn == 0x25: r[rd] = r[rs] | r[rt]
                elif fn == 0x24: r[rd] = r[rs] & r[rt]
                elif fn == 0x26: r[rd] = r[rs] ^ r[rt]
                elif fn == 0x27: r[rd] = u(~(r[rs] | r[rt]))
                elif fn == 0x2a: r[rd] = int(s32(r[rs]) < s32(r[rt]))
                elif fn == 0x2b: r[rd] = int(r[rs] < r[rt])
                elif fn == 0x0a: r[rd] = r[rs] if r[rt] == 0 else r[rd]
                elif fn == 0x0b: r[rd] = r[rs] if r[rt] != 0 else r[rd]
                elif fn == 0x00: r[rd] = u(r[rt] << sa)
                elif fn == 0x02: r[rd] = r[rt] >> sa if rs == 0 else u(r[rt] >> sa | r[rt] << (32 - sa))
                elif fn == 0x03: r[rd] = u(s32(r[rt]) >> sa)
                elif fn == 0x04: r[rd] = u(r[rt] << (r[rs] & 31))
                elif fn == 0x06: r[rd] = r[rt] >> (r[rs] & 31)
                elif fn == 0x07: r[rd] = u(s32(r[rt]) >> (r[rs] & 31))
                elif fn == 0x08: nxt = r[rs]
                elif fn == 0x09: nxt = r[rs]; r[rd] = pc + 8
                elif fn == 0x18: p = s32(r[rs]) * s32(r[rt]); self.hi, self.lo = u(p >> 32), u(p)
                elif fn == 0x19: p = r[rs] * r[rt]; self.hi, self.lo = u(p >> 32), u(p)
                elif fn == 0x1a:
                    a, b = s32(r[rs]), s32(r[rt])
                    if b: q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1); self.lo, self.hi = u(q), u(a - q * b)
                elif fn == 0x1b:
                    if r[rt]: self.lo, self.hi = r[rs] // r[rt], r[rs] % r[rt]
                elif fn == 0x10: r[rd] = self.hi
                elif fn == 0x12: r[rd] = self.lo
                elif fn == 0x11: self.hi = r[rs]
                elif fn == 0x13: self.lo = r[rs]
                elif fn == 0x34:
                    if r[rs] == r[rt]: raise ZeroDivisionError(hex(pc))
                elif fn == 0x01:
                    if (w >> 16 & 1) == self.cc: r[rd] = r[rs]
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 1:
                if rt == 0x11: r[31] = pc + 8
                if rt not in (0, 1, 0x11, 0x10): raise ValueError(f'{pc:#x}: {w:#010x}')
                if rt == 0x10: r[31] = pc + 8
                if (s32(r[rs]) >= 0) == bool(rt & 1): nxt = u(npc + (simm << 2))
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
            elif op in (0x14, 0x15, 0x16, 0x17):                  # branch likely
                c = {0x14: r[rs] == r[rt], 0x15: r[rs] != r[rt], 0x16: s32(r[rs]) <= 0, 0x17: s32(r[rs]) > 0}[op]
                if c: nxt = u(npc + (simm << 2))
                else: pc, npc = npc + 4, npc + 8; continue
            elif op == 8 or op == 9: r[rt] = ea
            elif op == 0xa: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0xb: r[rt] = int(r[rs] < u(simm))
            elif op == 0xc: r[rt] = r[rs] & imm
            elif op == 0xd: r[rt] = r[rs] | imm
            elif op == 0xe: r[rt] = r[rs] ^ imm
            elif op == 0xf: r[rt] = imm << 16
            elif op == 0x1c:
                if fn == 2: r[rd] = u(s32(r[rs]) * s32(r[rt]))
                elif fn == 0:                                     # madd
                    acc = s64(self.hi << 32 | self.lo) + s32(r[rs]) * s32(r[rt])
                    acc &= (1 << 64) - 1; self.hi, self.lo = acc >> 32, acc & 0xffffffff
                elif fn == 1:                                     # maddu
                    acc = ((self.hi << 32 | self.lo) + r[rs] * r[rt]) & (1 << 64) - 1
                    self.hi, self.lo = acc >> 32, acc & 0xffffffff
                elif fn == 0x20: v = r[rs]; r[rd] = 32 - v.bit_length()  # clz
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 0x1f:
                if fn == 0: r[rt] = r[rs] >> sa & (1 << rd + 1) - 1           # ext pos=sa size=rd+1
                elif fn == 4:                                                  # ins pos=sa, msb=rd
                    size = rd - sa + 1; mask = ((1 << size) - 1) << sa
                    r[rt] = (r[rt] & ~mask | r[rs] << sa & mask) & 0xffffffff
                elif fn == 0x20 and sa == 0x10: v = r[rt] & 0xff; r[rd] = u(v - 0x100 if v & 0x80 else v)
                elif fn == 0x20 and sa == 0x18: v = r[rt] & 0xffff; r[rd] = u(v - 0x10000 if v & 0x8000 else v)
                elif fn == 0x20 and sa == 2: v = r[rt]; r[rd] = (v & 0xff00ff) << 8 | (v >> 8) & 0xff00ff
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 0x20: v = m.rb(ea); r[rt] = u(v - 0x100 if v & 0x80 else v)
            elif op == 0x24: r[rt] = m.rb(ea)
            elif op in (0x21, 0x25):
                v = m.rb(ea) | m.rb(ea + 1) << 8
                r[rt] = u(v - 0x10000 if op == 0x21 and v & 0x8000 else v)
            elif op == 0x22:
                n = ea & 3; v = int.from_bytes(m.get(ea - n, n + 1), 'little')
                r[rt] = u(v << 8 * (3 - n)) | r[rt] & (1 << 8 * (3 - n)) - 1
            elif op == 0x26:
                n = ea & 3; v = int.from_bytes(m.get(ea, 4 - n), 'little')
                r[rt] = v | (r[rt] & ~((1 << 8 * (4 - n)) - 1) & 0xffffffff)
            elif op == 0x2a:                                       # swl
                n = ea & 3
                for k in range(n + 1): m.wb(ea - n + k, r[rt] >> 8 * (3 - n + k))
            elif op == 0x2e:                                       # swr
                n = ea & 3
                for k in range(4 - n): m.wb(ea + k, r[rt] >> 8 * k)
            elif op == 0x23: r[rt] = m.r32(ea)
            elif op == 0x28: m.wb(ea, r[rt])
            elif op == 0x29: m.wb(ea, r[rt]); m.wb(ea + 1, r[rt] >> 8)
            elif op == 0x2b: m.w32(ea, r[rt])
            elif op == 0x31: f[rt] = m.r32(ea)
            elif op == 0x39: m.w32(ea, f[rt])
            elif op == 0x35: f[rt], f[rt + 1] = m.r32(ea), m.r32(ea + 4)
            elif op == 0x3d: m.w32(ea, f[rt]); m.w32(ea + 4, f[rt + 1])
            elif op == 0x33: pass                                  # pref
            elif op == 0x11:
                if rs == 0: r[rt] = f[rd]
                elif rs == 4: f[rd] = r[rt]
                elif rs == 2 or rs == 6: pass                      # cfc1/ctc1
                elif rs == 8:
                    if (rt & 1) == self.cc: nxt = u(npc + (simm << 2))
                elif rs == 20:
                    if fn == 0x20: f[sa] = fbits(f32(float(s32(f[rd]))))
                    elif fn == 0x21: self.setd(sa, float(s32(f[rd])))
                    else: raise ValueError(f'{pc:#x}: {w:#010x}')
                elif rs in (16, 17):
                    dbl = rs == 17
                    get = self.d if dbl else (lambda k: bitsf(f[k]))
                    def put(v):
                        if dbl: self.setd(sa, v)
                        else: f[sa] = fbits(f32(v))
                    if fn == 0: put(get(rd) + get(rt))
                    elif fn == 1: put(get(rd) - get(rt))
                    elif fn == 2: put(get(rd) * get(rt))
                    elif fn == 3: put(get(rd) / get(rt))
                    elif fn == 5: put(abs(get(rd)))
                    elif fn == 6: put(get(rd))
                    elif fn == 7: put(-get(rd))
                    elif fn == 0xd:
                        v = math.trunc(get(rd)); f[sa] = u(v) if -2 ** 31 <= v < 2 ** 31 else 0x7fffffff
                    elif fn == 0x21 and rs == 16: self.setd(sa, get(rd))
                    elif fn == 0x20 and rs == 17: f[sa] = fbits(f32(get(rd)))
                    elif fn == 0x32: self.cc = int(get(rd) == get(rt))
                    elif fn == 0x3c: self.cc = int(get(rd) < get(rt))
                    elif fn == 0x3e: self.cc = int(get(rd) <= get(rt))
                    else: raise ValueError(f'{pc:#x}: {w:#010x}')
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


class Split:
    """A splitter context over `data` with the I/O callbacks the MP3 splitter uses."""
    READ, SEEK, TELL, IOCTL, EOF = 0x00c00000, 0x00c00010, 0x00c00020, 0x00c00030, 0x00c00040

    def __init__(self, data, cpu=None):
        c = self.c = cpu or Cpu()
        self.data, self.pos, self.log = data, 0, []
        r = c.r
        self.io = c.alloc(0x100)
        for off, a in ((0x24, self.READ), (0x28, self.SEEK), (0x2c, self.TELL), (0x3c, self.IOCTL), (0x30, self.EOF)):
            c.m.w32(self.io + off, a)
        def rd(c):
            n = s32(r[6]); b = self.data[self.pos:self.pos + n]; c.m.put(r[5], b); self.pos += len(b); return len(b)
        def sk(c):
            off = s64(r[6] | r[7] << 32); wh = c.m.r32(r[29] + 0x10)
            new = off + {0: 0, 1: self.pos, 2: len(self.data)}[wh]
            self.log.append((off, wh, new))
            if new < 0: return u(-1)
            self.pos = new; r[3] = 0; return 0
        def tl(c): r[3] = self.pos >> 32; return self.pos & 0xffffffff
        def ioctl(c):                                   # +0x3c(io, 0x2bc, &out, 8): the file size (64-bit)
            assert r[5] == 0x2bc, hex(r[5])
            c.m.put(r[6], len(self.data).to_bytes(8, 'little')); return 0
        c.stubs.update({self.EOF: lambda c: int(self.pos >= len(self.data)), self.READ: rd, self.SEEK: sk, self.TELL: tl, self.IOCTL: ioctl})
        self.ctx = c.alloc(CTX_SIZE)
        c.m.w32(self.ctx + 0x1c, self.io)

    def open(self, flags=0):
        v, _ = self.c.call(FMT_READ_HEADER, self.ctx, flags)
        return s32(v)

    def field(self, off): return self.c.m.r32(self.ctx + off)

    def seek(self, ms):
        self.log.clear()
        v, _ = self.c.call(FMT_SEEK, self.ctx, 1, ms, 0)
        return s32(v), self.pos, list(self.log)
