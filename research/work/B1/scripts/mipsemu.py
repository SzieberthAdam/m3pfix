"""A MIPS32 little-endian user-mode interpreter (integer + FPU, o32, FR=0) for running the player's own code.

Used by gen_gapless.py and lossy_check.py to run FiiO's MP3 and AAC decoders and the switch's trimming code on test
files.  Instructions are decoded once with capstone and turned into closures; libc calls through the PLT are
replaced by Python stubs.  Not a full machine: no exceptions, no unaligned-access traps, no threads.
"""
import struct
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

REGS = ['zero', 'at', 'v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7',
        's0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 't8', 't9', 'k0', 'k1', 'gp', 'sp', 'fp', 'ra']
RI = {('$' + n): i for i, n in enumerate(REGS)}
RI['$s8'] = 30
for i in range(32):
    RI['$%d' % i] = i
M = 0xffffffff
RETMAGIC = 0x00fffff0
IMG_LO, IMG_HI = 0x400000, 0xc00000
HEAP_LO, HEAP_HI = 0x10000000, 0x14000000
STK_LO, STK_HI = 0x7f000000, 0x7f400000

pf = struct.Struct('<f'); pd = struct.Struct('<d'); pI = struct.Struct('<I'); pQ = struct.Struct('<Q')


def s32(x): return x - (1 << 32) if x & 0x80000000 else x


def f2u(x):
    try:
        return pI.unpack(pf.pack(x))[0]
    except OverflowError:
        return 0x7f800000 if x > 0 else 0xff800000


def u2f(u): return pf.unpack(pI.pack(u & M))[0]


class Machine:
    def __init__(self, elf_path):
        self.raw = open(elf_path, 'rb').read()
        e = ELFFile(open(elf_path, 'rb'))
        self.img = bytearray(IMG_HI - IMG_LO)
        for s in e.iter_segments():
            if s['p_type'] == 'PT_LOAD':
                va, off, fsz = s['p_vaddr'], s['p_offset'], s['p_filesz']
                assert IMG_LO <= va and va + s['p_memsz'] <= IMG_HI
                self.img[va - IMG_LO:va - IMG_LO + fsz] = self.raw[off:off + fsz]
        self.heap = bytearray(HEAP_HI - HEAP_LO); self.brk = HEAP_LO + 0x1000; self.sizes = {}
        self.stk = bytearray(STK_HI - STK_LO)
        self.r = [0] * 32; self.hi = self.lo = 0
        self.f = [0] * 32; self.fcc = [0] * 8
        self.md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
        self.cache = {}; self.stubs = {}; self.count = 0
        self.syms = {}
        for s in e.get_section_by_name('.symtab').iter_symbols():
            if s['st_value'] and s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT'):
                self.syms.setdefault(s.name, s['st_value'])
        # PLT stubs: global GOT entries from DT_MIPS_GOTSYM on, dynsym value = stub address
        dyn = {t.entry.d_tag: t.entry.d_val for t in e.get_section_by_name('.dynamic').iter_tags()}
        ds = list(e.get_section_by_name('.dynsym').iter_symbols())
        self.plt = {}                       # stub address -> libc name
        for s in ds[dyn['DT_MIPS_GOTSYM']:]:
            if s['st_value'] and s['st_shndx'] == 'SHN_UNDEF':
                self.plt[s['st_value']] = s.name.split('@')[0]
        # .got.plt slots (lazy binding) point at a private stub address per symbol
        for k, rel in enumerate(e.get_section_by_name('.rel.plt').iter_relocations()):
            stub = 0x00f00000 + 4 * k
            self.plt[stub] = ds[rel['r_info_sym']].name.split('@')[0]
            pI.pack_into(self.img, rel['r_offset'] - IMG_LO, stub)
        self.install_libc()

    # ------------------------------------------------------------------ memory
    def region(self, a):
        if IMG_LO <= a < IMG_HI: return self.img, IMG_LO
        if HEAP_LO <= a < HEAP_HI: return self.heap, HEAP_LO
        if STK_LO <= a < STK_HI: return self.stk, STK_LO
        raise MemoryError('bad address %#x at pc %#x' % (a, self.pc))

    def lw(self, a):
        b, o = self.region(a); return pI.unpack_from(b, a - o)[0]
    def sw(self, a, v):
        b, o = self.region(a); pI.pack_into(b, a - o, v & M)
    def lh(self, a):
        b, o = self.region(a); v = b[a - o] | b[a - o + 1] << 8; return v
    def sh(self, a, v):
        b, o = self.region(a); b[a - o] = v & 0xff; b[a - o + 1] = v >> 8 & 0xff
    def lb(self, a):
        b, o = self.region(a); return b[a - o]
    def sb(self, a, v):
        b, o = self.region(a); b[a - o] = v & 0xff
    def read(self, a, n):
        b, o = self.region(a); return bytes(b[a - o:a - o + n])
    def write(self, a, data):
        b, o = self.region(a); b[a - o:a - o + len(data)] = data

    def malloc(self, n):
        n = max(n, 1); a = (self.brk + 15) & ~15
        self.brk = a + n + 16; assert self.brk < HEAP_HI
        self.sizes[a] = n
        self.heap[a - HEAP_LO:a - HEAP_LO + n] = bytes(n)
        return a

    # ------------------------------------------------------------------ libc
    def install_libc(self):
        def ret(v): self.r[2] = v & M
        def a(i): return self.r[4 + i]
        lib = {}
        lib['malloc'] = lambda: ret(self.malloc(a(0)))
        lib['calloc'] = lambda: ret(self.malloc(a(0) * a(1)))
        def realloc():
            p, n = a(0), a(1); q = self.malloc(n)
            if p: self.write(q, self.read(p, min(n, self.sizes.get(p, n))))
            ret(q)
        lib['realloc'] = realloc
        lib['free'] = lambda: ret(0)
        def memset():
            self.write(a(0), bytes([a(1) & 0xff]) * a(2)); ret(a(0))
        lib['memset'] = memset
        def memcpy():
            self.write(a(0), self.read(a(1), a(2))); ret(a(0))
        lib['memcpy'] = memcpy; lib['memmove'] = memcpy
        import math
        def gdbl(k): return pd.unpack(pQ.pack(self.f[k] | self.f[k + 1] << 32))[0]
        def pdbl(k, v):
            q = pQ.unpack(pd.pack(v))[0]; self.f[k] = q & M; self.f[k + 1] = q >> 32
        def gflt(k): return pf.unpack(pI.pack(self.f[k]))[0]
        for n, fn, ar in (('pow', math.pow, 2), ('sin', math.sin, 1), ('cos', math.cos, 1), ('tan', math.tan, 1),
                          ('sqrt', math.sqrt, 1), ('exp', math.exp, 1), ('log', math.log, 1), ('log10', math.log10, 1),
                          ('floor', math.floor, 1), ('ceil', math.ceil, 1), ('atan', math.atan, 1), ('fabs', abs, 1)):
            lib[n] = (lambda fn=fn, ar=ar: pdbl(0, float(fn(*[gdbl(12), gdbl(14)][:ar]))))
            lib[n + 'f'] = (lambda fn=fn, ar=ar: self.f.__setitem__(0, f2u(float(fn(*[gflt(12), gflt(14)][:ar])))))
        lib['ldexp'] = lambda: pdbl(0, math.ldexp(gdbl(12), s32(a(2))))
        def cstr(p, n=1 << 20):
            out = bytearray()
            while len(out) < n:
                c = self.lb(p + len(out))
                if c == 0: break
                out.append(c)
            return bytes(out)
        def cmp(x, y): return (x > y) - (x < y)
        lib['strlen'] = lambda: ret(len(cstr(a(0))))
        lib['strcmp'] = lambda: ret(cmp(cstr(a(0)), cstr(a(1))))
        lib['strncmp'] = lambda: ret(cmp(cstr(a(0), a(2)), cstr(a(1), a(2))))
        lib['strcasecmp'] = lambda: ret(cmp(cstr(a(0)).lower(), cstr(a(1)).lower()))
        lib['strncasecmp'] = lambda: ret(cmp(cstr(a(0), a(2)).lower(), cstr(a(1), a(2)).lower()))
        lib['memcmp'] = lambda: ret(cmp(self.read(a(0), a(2)), self.read(a(1), a(2))))
        def strcpy():
            self.write(a(0), cstr(a(1)) + b'\0'); ret(a(0))
        lib['strcpy'] = strcpy
        def strncpy():
            t = cstr(a(1), a(2)); self.write(a(0), (t + bytes(a(2)))[:a(2)]); ret(a(0))
        lib['strncpy'] = strncpy
        def strdup():
            t = cstr(a(0)); q = self.malloc(len(t) + 1); self.write(q, t + b'\0'); ret(q)
        lib['strdup'] = strdup
        def strchr():
            t = cstr(a(0)); k = t.find(bytes([a(1) & 0xff])); ret(a(0) + k if k >= 0 else 0)
        lib['strchr'] = strchr
        def strrchr():
            t = cstr(a(0)); k = t.rfind(bytes([a(1) & 0xff])); ret(a(0) + k if k >= 0 else 0)
        lib['strrchr'] = strrchr
        def strstr():
            t = cstr(a(0)); k = t.find(cstr(a(1))); ret(a(0) + k if k >= 0 else 0)
        lib['strstr'] = strstr
        lib['atoi'] = lambda: ret(int((cstr(a(0)).strip().split() or [b'0'])[0] or b'0') if cstr(a(0)).strip()[:1].isdigit() else 0)
        def sscanf():
            import re
            src = cstr(a(0)).decode('latin-1'); fmt = cstr(a(1)).decode('latin-1')
            vals = []; argi = 2; sp = self.r[29]; nconv = 0
            toks = re.findall(r'%(\*?)(\d*)(l?l?)([dixXus])|(\s+)|([^%\s]+)', fmt)
            p_ = 0
            for star, width, ln, conv, ws, lit in toks:
                if ws:
                    while p_ < len(src) and src[p_].isspace(): p_ += 1
                    continue
                if lit:
                    if not src.startswith(lit, p_): break
                    p_ += len(lit); continue
                while p_ < len(src) and src[p_].isspace(): p_ += 1
                mt = re.match(r'[+-]?(0[xX])?[0-9a-fA-F]+' if conv in 'xXi' else r'[+-]?\d+', src[p_:])
                if not mt: break
                txt = mt.group(0); p_ += len(txt)
                v = int(txt, 16 if conv in 'xX' else 0 if conv == 'i' else 10)
                if star: continue
                dst = self.r[4 + argi] if argi < 4 else self.lw(sp + 4 * argi)
                argi += 1; nconv += 1
                self.sw(dst, v & M)
                if ln == 'll': self.sw(dst + 4, (v >> 32) & M)
            ret(nconv)
        lib['sscanf'] = sscanf; lib['__isoc99_sscanf'] = sscanf
        lib['toupper'] = lambda: ret(ord(chr(a(0) & 0xff).upper()) if 97 <= (a(0) & 0xff) <= 122 else a(0))
        lib['tolower'] = lambda: ret(ord(chr(a(0) & 0xff).lower()) if 65 <= (a(0) & 0xff) <= 90 else a(0))
        for n in ('printf', 'fprintf', 'puts', 'fputs', 'fflush', 'putchar', 'fwrite', 'vfprintf', '__assert_fail'):
            lib[n] = (lambda n=n: ret(0))
        self.lib = lib
        for addr, name in self.plt.items():
            if name in lib:
                self.stubs[addr] = lib[name]
            else:
                self.stubs[addr] = (lambda name=name: (_ for _ in ()).throw(RuntimeError('unstubbed libc call ' + name)))

    # ------------------------------------------------------------------ calls
    def call(self, func, *args, stack_args=(), limit=10 ** 9):
        """Call func (address or symbol) with o32 arguments; returns v0."""
        if isinstance(func, str): func = self.syms[func]
        r = self.r
        sp = r[29] if r[29] else STK_HI - 0x1000
        sp = (sp - 0x40 - 4 * len(stack_args)) & ~7
        for i, v in enumerate(stack_args): self.sw(sp + 0x10 + 4 * i, v)
        save = list(r)
        for i, v in enumerate(args[:4]): r[4 + i] = v & M
        r[29] = sp; r[31] = RETMAGIC; r[25] = func
        self.run(func, limit)
        v = r[2]
        r[28] = save[28]
        for k in (16, 17, 18, 19, 20, 21, 22, 23, 29, 30):
            assert r[k] == save[k] or k == 29 and r[29] == sp, ('callee-saved register changed', REGS[k])
        r[29] = save[29]
        return v

    # ------------------------------------------------------------------ interpreter
    def run(self, pc, limit):
        cache = self.cache; stubs = self.stubs; r = self.r
        n = 0
        while pc != RETMAGIC:
            if pc in stubs:
                self.pc = pc; stubs[pc](); pc = r[31]; continue
            ins = cache.get(pc)
            if ins is None: ins = cache[pc] = self.compile(pc)
            kind, fn = ins
            self.pc = pc
            if kind == 0:
                fn(); pc += 4
            else:
                taken, tgt, likely = fn()
                if likely and not taken:
                    pc += 8
                else:
                    d = cache.get(pc + 4)
                    if d is None: d = cache[pc + 4] = self.compile(pc + 4)
                    assert d[0] == 0, 'branch in delay slot at %#x' % pc
                    self.pc = pc + 4; d[1]()
                    pc = tgt if taken else pc + 8
            r[0] = 0
            n += 1
            if n > limit: raise RuntimeError('instruction limit')
        self.count += n

    def compile(self, pc):
        b, o = self.region(pc)
        w = bytes(b[pc - o:pc - o + 4])
        try:
            i = next(self.md.disasm(w, pc))
        except StopIteration:
            x = pI.unpack(w)[0]
            # c.cond.fmt with a condition code other than 0 (MIPS IV / MIPS32 FCC1-7): capstone does not decode it
            if x >> 26 == 0x11 and (x >> 21 & 31) in (0x10, 0x11) and x & 0x30 == 0x30:
                conds = ['f', 'un', 'eq', 'ueq', 'olt', 'ult', 'ole', 'ule', 'sf', 'ngle', 'seq', 'ngl', 'lt', 'nge', 'le', 'ngt']
                mn = 'c.%s.%s' % (conds[x & 15], 's' if (x >> 21 & 31) == 0x10 else 'd')
                return self.make(mn, ['$fcc%d' % (x >> 8 & 7), '$f%d' % (x >> 11 & 31), '$f%d' % (x >> 16 & 31)], pc)
            raise NotImplementedError('cannot decode %s at %#x (ra %#x)' % (w.hex(), pc, self.r[31]))
        return self.make(i.mnemonic, [x.strip() for x in i.op_str.split(',')] if i.op_str else [], pc)

    def make(self, mn, ops, pc):
        r = self.r; f = self.f; m = self
        R = lambda k: RI[ops[k]]
        def F(k): return int(ops[k][2:])
        def imm(k): return int(ops[k], 0)
        def memop(k):
            s = ops[k]; off, reg = s[:-1].split('(')
            return (int(off, 0) if off else 0), RI[reg]
        def norm(v): return v & M
        nop = lambda: None
        if mn in ('nop', 'sync', 'ssnop', 'ehb', 'pref', 'teq', 'tne', 'tge', 'tlt', 'break'):
            if mn == 'teq':
                a_, b_ = R(0), R(1)
                def t():
                    if r[a_] == r[b_]: raise ZeroDivisionError('teq trap at %#x' % pc)
                return 0, t
            return 0, nop
        # ---- integer ALU
        if mn in ('addu', 'add', 'subu', 'sub', 'and', 'or', 'xor', 'nor', 'slt', 'sltu', 'sllv', 'srlv', 'srav', 'mul', 'movn', 'movz'):
            d, s, t = R(0), R(1), R(2)
            fn = {
                'addu': lambda: r.__setitem__(d, (r[s] + r[t]) & M), 'add': lambda: r.__setitem__(d, (r[s] + r[t]) & M),
                'subu': lambda: r.__setitem__(d, (r[s] - r[t]) & M), 'sub': lambda: r.__setitem__(d, (r[s] - r[t]) & M),
                'and': lambda: r.__setitem__(d, r[s] & r[t]), 'or': lambda: r.__setitem__(d, r[s] | r[t]),
                'xor': lambda: r.__setitem__(d, r[s] ^ r[t]), 'nor': lambda: r.__setitem__(d, ~(r[s] | r[t]) & M),
                'slt': lambda: r.__setitem__(d, int(s32(r[s]) < s32(r[t]))), 'sltu': lambda: r.__setitem__(d, int(r[s] < r[t])),
                'sllv': lambda: r.__setitem__(d, (r[s] << (r[t] & 31)) & M), 'srlv': lambda: r.__setitem__(d, r[s] >> (r[t] & 31)),
                'srav': lambda: r.__setitem__(d, (s32(r[s]) >> (r[t] & 31)) & M),
                'mul': lambda: r.__setitem__(d, (s32(r[s]) * s32(r[t])) & M),
                'movn': lambda: r.__setitem__(d, r[s]) if r[t] else None, 'movz': lambda: None if r[t] else r.__setitem__(d, r[s]),
            }[mn]
            return 0, fn
        if mn in ('addiu', 'addi', 'andi', 'ori', 'xori', 'slti', 'sltiu'):
            d, s, k = R(0), R(1), imm(2)
            if mn in ('addiu', 'addi'): return 0, lambda: r.__setitem__(d, (r[s] + k) & M)
            if mn == 'andi': return 0, lambda: r.__setitem__(d, r[s] & (k & 0xffff))
            if mn == 'ori': return 0, lambda: r.__setitem__(d, r[s] | (k & 0xffff))
            if mn == 'xori': return 0, lambda: r.__setitem__(d, r[s] ^ (k & 0xffff))
            if mn == 'slti': return 0, lambda: r.__setitem__(d, int(s32(r[s]) < k))
            return 0, lambda: r.__setitem__(d, int(r[s] < (k & M)))
        if mn in ('sll', 'srl', 'sra', 'rotr'):
            d, s, k = R(0), R(1), imm(2)
            if mn == 'sll': return 0, lambda: r.__setitem__(d, (r[s] << k) & M)
            if mn == 'srl': return 0, lambda: r.__setitem__(d, r[s] >> k)
            if mn == 'sra': return 0, lambda: r.__setitem__(d, (s32(r[s]) >> k) & M)
            return 0, lambda: r.__setitem__(d, ((r[s] >> k) | (r[s] << (32 - k))) & M)
        if mn == 'lui':
            d, k = R(0), imm(1); return 0, lambda: r.__setitem__(d, (k << 16) & M)
        if mn == 'move':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, r[s])
        if mn == 'negu':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, (-r[s]) & M)
        if mn == 'not':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, ~r[s] & M)
        if mn == 'seb':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, ((r[s] & 0xff) ^ 0x80) - 0x80 & M)
        if mn == 'seh':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, ((r[s] & 0xffff) ^ 0x8000) - 0x8000 & M)
        if mn == 'wsbh':
            d, s = R(0), R(1)
            return 0, lambda: r.__setitem__(d, ((r[s] & 0x00ff00ff) << 8 | (r[s] >> 8) & 0x00ff00ff) & M)
        if mn == 'clz':
            d, s = R(0), R(1); return 0, lambda: r.__setitem__(d, 32 - r[s].bit_length())
        if mn == 'ext':
            d, s, p, z = R(0), R(1), imm(2), imm(3)
            return 0, lambda: r.__setitem__(d, (r[s] >> p) & ((1 << z) - 1))
        if mn == 'ins':
            d, s, p, z = R(0), R(1), imm(2), imm(3); mask = ((1 << z) - 1) << p
            return 0, lambda: r.__setitem__(d, (r[d] & ~mask & M) | ((r[s] << p) & mask))
        if mn in ('mult', 'multu', 'madd', 'maddu', 'msub', 'msubu', 'div', 'divu'):
            s, t = R(len(ops) - 2), R(len(ops) - 1)
            def mult():
                v = s32(r[s]) * s32(r[t]) if mn in ('mult', 'madd', 'msub') else r[s] * r[t]
                if mn in ('madd', 'maddu'): v = ((m.hi << 32) | m.lo) + v
                if mn in ('msub', 'msubu'): v = ((m.hi << 32) | m.lo) - v
                v &= (1 << 64) - 1; m.hi, m.lo = v >> 32, v & M
            def div():
                a_, b_ = (s32(r[s]), s32(r[t])) if mn == 'div' else (r[s], r[t])
                if b_ == 0: return
                q = abs(a_) // abs(b_); q = q if (a_ >= 0) == (b_ >= 0) else -q
                m.lo, m.hi = q & M, (a_ - q * b_) & M
            return 0, div if mn.startswith('div') else mult
        if mn == 'mfhi': d = R(0); return 0, lambda: r.__setitem__(d, m.hi)
        if mn == 'mflo': d = R(0); return 0, lambda: r.__setitem__(d, m.lo)
        if mn == 'mthi': s = R(0); return 0, lambda: setattr(m, 'hi', r[s])
        if mn == 'mtlo': s = R(0); return 0, lambda: setattr(m, 'lo', r[s])
        # ---- loads / stores
        if mn in ('lw', 'lh', 'lhu', 'lb', 'lbu', 'sw', 'sh', 'sb', 'lwl', 'lwr', 'swl', 'swr', 'll', 'sc'):
            d = R(0); off, base = memop(1)
            if mn in ('lw', 'll'): return 0, lambda: r.__setitem__(d, m.lw((r[base] + off) & M))
            if mn == 'lh': return 0, lambda: r.__setitem__(d, ((m.lh((r[base] + off) & M) ^ 0x8000) - 0x8000) & M)
            if mn == 'lhu': return 0, lambda: r.__setitem__(d, m.lh((r[base] + off) & M))
            if mn == 'lb': return 0, lambda: r.__setitem__(d, ((m.lb((r[base] + off) & M) ^ 0x80) - 0x80) & M)
            if mn == 'lbu': return 0, lambda: r.__setitem__(d, m.lb((r[base] + off) & M))
            if mn == 'sw': return 0, lambda: m.sw((r[base] + off) & M, r[d])
            if mn == 'sc':
                def sc(): m.sw((r[base] + off) & M, r[d]); r[d] = 1
                return 0, sc
            if mn == 'sh': return 0, lambda: m.sh((r[base] + off) & M, r[d])
            if mn == 'sb': return 0, lambda: m.sb((r[base] + off) & M, r[d])
            def lwl():
                a_ = (r[base] + off) & M; al = a_ & ~3; w = m.lw(al); k = a_ & 3
                sh = (3 - k) * 8; r[d] = ((w << sh) | (r[d] & ((1 << sh) - 1))) & M
            def lwr():
                a_ = (r[base] + off) & M; al = a_ & ~3; w = m.lw(al); k = a_ & 3
                sh = k * 8; keep = (~(M >> sh)) & M; r[d] = (r[d] & keep) | (w >> sh)
            def swl():
                a_ = (r[base] + off) & M; al = a_ & ~3; w = m.lw(al); k = a_ & 3
                sh = (3 - k) * 8; mask = M >> sh; m.sw(al, (w & ~mask & M) | (r[d] >> sh))
            def swr():
                a_ = (r[base] + off) & M; al = a_ & ~3; w = m.lw(al); k = a_ & 3
                sh = k * 8; mask = (M << sh) & M; m.sw(al, (w & ~mask & M) | ((r[d] << sh) & M))
            return 0, {'lwl': lwl, 'lwr': lwr, 'swl': swl, 'swr': swr}[mn]
        # ---- FPU
        if mn in ('lwc1', 'swc1', 'ldc1', 'sdc1'):
            ft = F(0); off, base = memop(1)
            if mn == 'lwc1': return 0, lambda: f.__setitem__(ft, m.lw((r[base] + off) & M))
            if mn == 'swc1': return 0, lambda: m.sw((r[base] + off) & M, f[ft])
            def ldc1():
                a_ = (r[base] + off) & M; f[ft] = m.lw(a_); f[ft + 1] = m.lw(a_ + 4)
            def sdc1():
                a_ = (r[base] + off) & M; m.sw(a_, f[ft]); m.sw(a_ + 4, f[ft + 1])
            return 0, ldc1 if mn == 'ldc1' else sdc1
        if mn in ('lwxc1', 'ldxc1', 'swxc1', 'sdxc1'):
            ft = F(0); off_r, base = ops[1][:-1].split('(')
            ix, bs = RI[off_r], RI[base]
            if mn == 'lwxc1': return 0, lambda: f.__setitem__(ft, m.lw((r[bs] + r[ix]) & M))
            if mn == 'swxc1': return 0, lambda: m.sw((r[bs] + r[ix]) & M, f[ft])
            def ldx():
                a_ = (r[bs] + r[ix]) & M; f[ft] = m.lw(a_); f[ft + 1] = m.lw(a_ + 4)
            def sdx():
                a_ = (r[bs] + r[ix]) & M; m.sw(a_, f[ft]); m.sw(a_ + 4, f[ft + 1])
            return 0, ldx if mn == 'ldxc1' else sdx
        if mn in ('movt', 'movf'):
            d, s_, cc = R(0), R(1), int(ops[2][4:])
            def mvt():
                if m.fcc[cc] == (mn == 'movt'): r[d] = r[s_]
            return 0, mvt
        if mn in ('movt.s', 'movf.s', 'movt.d', 'movf.d'):
            fd, fs, cc = F(0), F(1), int(ops[2][4:])
            def mvtf():
                if m.fcc[cc] == mn.startswith('movt'):
                    f[fd] = f[fs]
                    if mn.endswith('d'): f[fd + 1] = f[fs + 1]
            return 0, mvtf
        if mn == 'mtc1':
            s, ft = R(0), F(1); return 0, lambda: f.__setitem__(ft, r[s])
        if mn == 'mfc1':
            d, fs = R(0), F(1); return 0, lambda: r.__setitem__(d, f[fs])
        if mn == 'mthc1':
            s, ft = R(0), F(1); return 0, lambda: f.__setitem__(ft + 1, r[s])
        if mn == 'mfhc1':
            d, fs = R(0), F(1); return 0, lambda: r.__setitem__(d, f[fs + 1])
        def gs(k): return pf.unpack(pI.pack(f[k]))[0]
        def gd(k): return pd.unpack(pQ.pack(f[k] | f[k + 1] << 32))[0]
        def ps_(k, v): f[k] = f2u(v)
        def pd_(k, v):
            q = pQ.unpack(pd.pack(v))[0]; f[k] = q & M; f[k + 1] = q >> 32
        if '.' in mn and mn.split('.')[0] in ('add', 'sub', 'mul', 'div', 'abs', 'neg', 'mov', 'sqrt', 'madd', 'msub', 'nmadd', 'nmsub', 'movn', 'movz'):
            op, ty = mn.split('.')
            g, p = (gs, ps_) if ty == 's' else (gd, pd_)
            if op in ('movn', 'movz'):
                fd, fs, rt = F(0), F(1), R(2)
                def mv():
                    if (r[rt] != 0) == (op == 'movn'):
                        f[fd] = f[fs]
                        if ty == 'd': f[fd + 1] = f[fs + 1]
                return 0, mv
            if op in ('abs', 'neg', 'mov', 'sqrt'):
                fd, fs = F(0), F(1)
                if op == 'mov':
                    if ty == 's': return 0, lambda: f.__setitem__(fd, f[fs])
                    def mvd(): f[fd] = f[fs]; f[fd + 1] = f[fs + 1]
                    return 0, mvd
                fun = {'abs': abs, 'neg': lambda x: -x, 'sqrt': lambda x: x ** 0.5 if x >= 0 else float('nan')}[op]
                return 0, lambda: p(fd, fun(g(fs)))
            if op in ('madd', 'msub', 'nmadd', 'nmsub'):
                fd, fr, fs, ft = F(0), F(1), F(2), F(3)
                if ty == 's':
                    rnd = lambda x: pf.unpack(pf.pack(x))[0]
                    fun = {'madd': lambda: p(fd, rnd(gs(fs) * gs(ft)) + gs(fr)), 'msub': lambda: p(fd, rnd(gs(fs) * gs(ft)) - gs(fr)),
                           'nmadd': lambda: p(fd, -(rnd(gs(fs) * gs(ft)) + gs(fr))), 'nmsub': lambda: p(fd, -(rnd(gs(fs) * gs(ft)) - gs(fr)))}[op]
                else:
                    fun = {'madd': lambda: p(fd, gd(fs) * gd(ft) + gd(fr)), 'msub': lambda: p(fd, gd(fs) * gd(ft) - gd(fr)),
                           'nmadd': lambda: p(fd, -(gd(fs) * gd(ft) + gd(fr))), 'nmsub': lambda: p(fd, -(gd(fs) * gd(ft) - gd(fr)))}[op]
                return 0, fun
            fd, fs, ft = F(0), F(1), F(2)
            def divz(a_, b_):
                if b_ == 0: return float('inf') if a_ > 0 else float('-inf') if a_ < 0 else float('nan')
                return a_ / b_
            fun = {'add': lambda a_, b_: a_ + b_, 'sub': lambda a_, b_: a_ - b_, 'mul': lambda a_, b_: a_ * b_, 'div': divz}[op]
            if ty == 's':
                return 0, lambda: p(fd, fun(pf.unpack(pf.pack(gs(fs)))[0], gs(ft)))
            return 0, lambda: p(fd, fun(gd(fs), gd(ft)))
        if mn.startswith('cvt.') or mn.startswith('trunc.') or mn.startswith('round.') or mn.startswith('floor.') or mn.startswith('ceil.'):
            _, to, fr = mn.split('.'); fd, fs = F(0), F(1)
            def get():
                if fr == 's': return gs(fs)
                if fr == 'd': return gd(fs)
                return s32(f[fs])
            def toint(x):
                import math
                if x != x or abs(x) >= 2 ** 31: return 0x7fffffff
                if mn.startswith('trunc'): v = int(x)
                elif mn.startswith('floor'): v = math.floor(x)
                elif mn.startswith('ceil'): v = math.ceil(x)
                else: v = round(x)
                return v & M
            if to == 'w': return 0, lambda: f.__setitem__(fd, toint(get()))
            if to == 's': return 0, lambda: ps_(fd, get())
            if to == 'd': return 0, lambda: pd_(fd, get())
        if mn.startswith('c.'):
            _, cond, ty = mn.split('.')
            fs, ft = F(len(ops) - 2), F(len(ops) - 1)
            cc = int(ops[0][4:]) if ops[0].startswith('$fcc') else 0
            g = gs if ty == 's' else gd
            def cmp():
                a_, b_ = g(fs), g(ft); un = a_ != a_ or b_ != b_
                res = {'f': False, 'un': un, 'eq': a_ == b_, 'ueq': un or a_ == b_, 'olt': a_ < b_, 'ult': un or a_ < b_,
                       'ole': a_ <= b_, 'ule': un or a_ <= b_, 'sf': False, 'ngle': un, 'seq': a_ == b_, 'ngl': un or a_ == b_,
                       'lt': a_ < b_, 'nge': un or a_ < b_, 'le': a_ <= b_, 'ngt': un or a_ <= b_}[cond]
                m.fcc[cc] = int(res)
            return 0, cmp
        # ---- branches and jumps: return (taken, target, likely)
        likely = mn.endswith('l') and mn not in ('bal', 'jal', 'bgezal', 'bltzal') and mn.startswith('b') and mn != 'bal'
        bmn = mn[:-1] if likely else mn
        if bmn in ('b', 'bal', 'j', 'jal'):
            tgt = int(ops[-1], 0)
            if bmn in ('bal', 'jal'):
                def link(): r[31] = pc + 8; return True, tgt, False
                return 1, link
            return 1, lambda: (True, tgt, False)
        if bmn in ('jr', 'jalr'):
            if bmn == 'jr':
                s = R(0); return 1, lambda: (True, r[s], False)
            if len(ops) == 1: d, s = 31, R(0)
            else: d, s = R(0), R(1)
            def jalr():
                t_ = r[s]; r[d] = pc + 8; return True, t_, False
            return 1, jalr
        if bmn in ('beq', 'bne'):
            s, t, tgt = R(0), R(1), int(ops[2], 0)
            if bmn == 'beq': return 1, lambda: (r[s] == r[t], tgt, likely)
            return 1, lambda: (r[s] != r[t], tgt, likely)
        if bmn in ('beqz', 'bnez', 'bgez', 'bgtz', 'blez', 'bltz', 'bltzal', 'bgezal'):
            s, tgt = R(0), int(ops[1], 0)
            cond = {'beqz': lambda v: v == 0, 'bnez': lambda v: v != 0, 'bgez': lambda v: s32(v) >= 0, 'bgtz': lambda v: s32(v) > 0,
                    'blez': lambda v: s32(v) <= 0, 'bltz': lambda v: s32(v) < 0, 'bltzal': lambda v: s32(v) < 0,
                    'bgezal': lambda v: s32(v) >= 0}[bmn]
            if bmn.endswith('al'):
                def bal_():
                    v = r[s]; r[31] = pc + 8; return cond(v), tgt, False
                return 1, bal_
            return 1, lambda: (cond(r[s]), tgt, likely)
        if bmn in ('bc1t', 'bc1f'):
            tgt = int(ops[-1], 0); cc = int(ops[0][4:]) if ops[0].startswith('$fcc') else 0
            if bmn == 'bc1t': return 1, lambda: (m.fcc[cc] == 1, tgt, likely)
            return 1, lambda: (m.fcc[cc] == 0, tgt, likely)
        raise NotImplementedError('%s %s at %#x' % (mn, ops, pc))
