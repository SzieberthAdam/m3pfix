"""F1 emulation: a MIPS32 + FPU interpreter over the patched player image, and the fake card, libc and av_open."""
import math
import re
import struct

from f1_asm import TAB, PLT, AV_OPEN, P_CONFIG, PS, BUFSZ, g

BASE = g.BASE
f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]


def fbits(x): return struct.unpack('<I', struct.pack('<f', x))[0]
def bitsf(b): return struct.unpack('<f', struct.pack('<I', b & 0xffffffff))[0]


class Interp:
    """Both load segments are mapped; a store into the read-only one raises WriteFault; every stub (a library or
    player function that is not run) clobbers all caller-saved registers."""
    def __init__(self, img):
        self.img, self.m, self.r, self.f = img, g.Mem(img), [0] * 32, [0] * 32
        self.hi_ = self.lo_ = self.cc = 0
        self.stubs, self.heap, self.live = {}, 0x20000000, {}
        self.text = (0x418c90, 0x418c90 + 0x5decf0)
        for k in range(0x6c9000, 0x6c9000 + 0x17f0c, 4):
            v = int.from_bytes(img[k:k + 4], 'little')
            if v: self.m.w32(k + 0x410000, v)

    def alloc(self, n, fill=0):
        a = self.heap; self.heap += (n + 47) & ~15          # never reused, so fresh pages are zero
        if fill:
            for k in range(a, a + n): self.m.wb(k, fill)
        self.live[a] = n
        return a
    def put(self, a, b):
        for k, x in enumerate(b): self.m.wb(a + k, x)
    def get(self, a, n): return bytes(self.m.rb(a + k) for k in range(n))
    def cstr(self, a): return self.m.cstr(a).encode('latin-1')
    def d(self, k): return struct.unpack('<d', struct.pack('<II', self.f[k], self.f[k + 1]))[0]
    def setd(self, k, v): self.f[k], self.f[k + 1] = struct.unpack('<II', struct.pack('<d', v))

    def call(self, pc, *args, fp=None):
        r = self.r
        saved = list(r)
        r[29] = (saved[29] - 0x200 if saved[29] else 0x7fe00000) & ~7
        r[30] = fp if fp is not None else 0x7fe10000
        r[31] = g.RET
        r[25] = pc                                          # PIC functions take their own address in $t9
        for k, v in enumerate(args): r[4 + k] = v & 0xffffffff
        if saved[29] == 0:
            for k in range(16, 24): r[k] = 0x5a5a0000 + k
        before = list(r)
        self.f[20:32] = fs = [0x41410000 + k for k in range(12)]
        self.run(pc)
        for k in (16, 17, 18, 19, 20, 21, 22, 23, 29, 30):
            assert r[k] == before[k], f'${k} not restored by {pc:#x}'
        assert self.f[20:32] == fs, 'callee-saved FPU register'
        v0 = r[2]
        r[:] = saved; r[2] = v0
        return v0

    def run(self, pc, limit=30_000_000):
        r, m, f = self.r, self.m, self.f
        u = lambda x: x & 0xffffffff
        s32 = lambda x: x - (1 << 32) if x & 0x80000000 else x
        npc = pc + 4
        for _ in range(limit):
            r[0] = 0
            if pc == g.RET: return
            if pc in self.stubs:
                v = self.stubs[pc](self)
                ra = r[31]
                for k in (1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 24, 25, 28): r[k] = 0xdead0000 + k
                if v is not None: r[2] = u(v)
                pc, npc = ra, ra + 4
                continue
            assert self.text[0] <= pc < self.text[1], f'jump to {pc:#x} from {r[31]:#x}'
            w = int.from_bytes(self.img[pc - BASE:pc - BASE + 4], 'little')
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
                elif fn == 0x01:                                    # movf / movt, condition 0
                    if (w >> 16 & 1) == self.cc: r[rd] = r[rs]
                elif fn == 0x18: p = s32(r[rs]) * s32(r[rt]); self.hi_, self.lo_ = u(p >> 32), u(p)
                elif fn == 0x10: r[rd] = self.hi_
                elif fn == 0x12: r[rd] = self.lo_
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 1:
                assert rt in (0, 1, 0x11), hex(pc)
                if rt == 0x11: r[31] = pc + 8
                if (s32(r[rs]) >= 0) == bool(rt & 1): nxt = u(npc + (simm << 2))
            elif op == 2: nxt = (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (w & 0x03ffffff) << 2
            elif op == 4:
                if r[rs] == r[rt]: nxt = u(npc + (simm << 2))
            elif op == 5:
                if r[rs] != r[rt]: nxt = u(npc + (simm << 2))
            elif op == 6:
                if s32(r[rs]) <= 0: nxt = u(npc + (simm << 2))
            elif op == 7:
                if s32(r[rs]) > 0: nxt = u(npc + (simm << 2))
            elif op == 9: r[rt] = ea
            elif op == 0xa: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0xb: r[rt] = int(r[rs] < u(simm))
            elif op == 0xc: r[rt] = r[rs] & imm
            elif op == 0xd: r[rt] = r[rs] | imm
            elif op == 0xe: r[rt] = r[rs] ^ imm
            elif op == 0xf: r[rt] = imm << 16
            elif op == 0x1c and fn == 2: r[rd] = u(s32(r[rs]) * s32(r[rt]))
            elif op == 0x1f and fn == 0x20 and sa == 2:             # wsbh
                v = r[rt]; r[rd] = (v & 0xff00ff) << 8 | (v >> 8) & 0xff00ff
            elif op == 0x20: v = m.rb(ea); r[rt] = u(v - 0x100 if v & 0x80 else v)
            elif op == 0x24: r[rt] = m.rb(ea)
            elif op in (0x21, 0x25):
                assert ea % 2 == 0, hex(pc)
                v = m.rb(ea) | m.rb(ea + 1) << 8
                r[rt] = u(v - 0x10000 if op == 0x21 and v & 0x8000 else v)
            elif op == 0x22:                                        # lwl, little endian
                n = ea & 3; v = int.from_bytes(self.get(ea - n, n + 1), 'little')
                r[rt] = u(v << 8 * (3 - n)) | r[rt] & (1 << 8 * (3 - n)) - 1
            elif op == 0x26:                                        # lwr, little endian
                n = ea & 3; v = int.from_bytes(self.get(ea, 4 - n), 'little')
                r[rt] = v | (r[rt] & ~((1 << 8 * (4 - n)) - 1) & 0xffffffff)
            elif op == 0x23: r[rt] = m.r32(ea)
            elif op == 0x28: m.wb(ea, r[rt])
            elif op == 0x29: assert ea % 2 == 0, hex(pc); m.wb(ea, r[rt]); m.wb(ea + 1, r[rt] >> 8)
            elif op == 0x2b: m.w32(ea, r[rt])
            elif op == 0x31: f[rt] = m.r32(ea)
            elif op == 0x39: m.w32(ea, f[rt])
            elif op == 0x35: assert ea % 8 == 0 and rt % 2 == 0; f[rt], f[rt + 1] = m.r32(ea), m.r32(ea + 4)
            elif op == 0x3d: assert ea % 8 == 0 and rt % 2 == 0; m.w32(ea, f[rt]); m.w32(ea + 4, f[rt + 1])
            elif op == 0x11:
                if rs == 0: r[rt] = f[rd]
                elif rs == 4: f[rd] = r[rt]
                elif rs == 8:
                    if (rt & 1) == self.cc: nxt = u(npc + (simm << 2))
                elif rs == 20:
                    if fn == 0x20: f[sa] = fbits(f32(float(s32(f[rd]))))
                    elif fn == 0x21: self.setd(sa, float(s32(f[rd])))
                    else: raise ValueError(f'{pc:#x}: {w:#010x}')
                else:
                    dbl = rs == 17
                    get = self.d if dbl else (lambda k: bitsf(f[k]))
                    def put(v):
                        if dbl: self.setd(sa, v)
                        else: f[sa] = fbits(f32(v))
                    if fn == 0: put(get(rd) + get(rt))
                    elif fn == 1: put(get(rd) - get(rt))
                    elif fn == 2: put(get(rd) * get(rt))
                    elif fn == 3: put(get(rd) / get(rt))
                    elif fn == 6: put(get(rd))
                    elif fn == 0xd:
                        v = math.trunc(get(rd))
                        f[sa] = u(v) if -2 ** 31 <= v < 2 ** 31 else 0x7fffffff
                    elif fn == 0x21 and rs == 16: self.setd(sa, get(rd))
                    elif fn == 0x20 and rs == 17: f[sa] = fbits(f32(get(rd)))
                    elif fn == 0x3c: self.cc = int(get(rd) < get(rt))
                    elif fn == 0x3e: self.cc = int(get(rd) <= get(rt))
                    else: raise ValueError(f'{pc:#x}: {w:#010x}')
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


class Player:
    """A patched (or stock) player with files on a fake card and stubs for libc and av_open."""
    def __init__(self, img, lab=None):
        c = self.c = Interp(img)
        self.lab = lab
        self.files, self.handles, self.reads, self.next_open = {}, {}, 0, {}
        self.cfg = c.alloc(0x100); c.m.w32(P_CONFIG, self.cfg)
        self.ps = c.alloc(0x840); c.m.w32(PS, self.ps)
        for o in (0x788, 0x790, 0x794, 0x798): c.m.w32(self.ps + o, 0x3f800000)
        r, m = c.r, c.m

        def fopen(c):
            n = c.cstr(r[4]).decode()
            assert c.cstr(r[5]) == b'rb'
            if n not in self.files: return 0
            h = c.alloc(4); self.handles[h] = [self.files[n], 0]
            return h

        def fseek(c):
            fh = self.handles[r[4]]; off = r[5] - (1 << 32) if r[5] >> 31 else r[5]
            assert r[6] in (0, 2)
            new = off + (len(fh[0]) if r[6] == 2 else 0)
            if new < 0: return -1
            fh[1] = new
            return 0

        def fread(c):
            fh = self.handles[r[7]]; n = r[5] * r[6]; self.reads += 1
            b = fh[0][fh[1]:fh[1] + n]; fh[1] += len(b)
            base = max(a for a in c.live if a <= r[4])
            assert r[4] + n < base + c.live[base], 'read larger than the buffer'
            c.put(r[4], b)
            return len(b)

        def atof(c):
            t = re.match(rb'\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?', c.cstr(r[4]))
            c.setd(0, float(t.group(0)) if t else 0.0)

        def pow_(c): c.setd(0, math.pow(c.d(12), c.d(14)))

        def cmp(fold):
            def fn(c):
                for k in range(r[6]):
                    a, b = m.rb(r[4] + k), m.rb(r[5] + k)
                    if fold: a, b = (x | 0x20 if 65 <= x <= 90 else x for x in (a, b))
                    if a != b: return a - b
                    if a == 0: return 0
                return 0
            return fn

        def free(c): del c.live[r[4]]
        def memcpy(c): d = r[4]; c.put(d, c.get(r[5], r[6])); return d
        def fclose(c): del self.handles[r[4]]; return 0
        c.stubs.update({PLT['fopen64']: fopen, PLT['fseek']: fseek, PLT['fread']: fread, PLT['fclose']: fclose,
                        PLT['ftell']: lambda c: self.handles[r[4]][1],
                        PLT['malloc']: lambda c: c.alloc(r[4], 0xcc), PLT['calloc']: lambda c: c.alloc(r[4] * r[5]),
                        PLT['free']: free, PLT['atof']: atof, PLT['pow']: pow_,
                        PLT['strncasecmp']: cmp(True), PLT['strncmp']: cmp(False),
                        PLT['strlen']: lambda c: len(c.cstr(r[4])), PLT['memcpy']: memcpy, AV_OPEN: self.av_open})

    def av_open(self, c):
        """Stands for the real av_open: index, codec and the splitter strings come from self.next_open."""
        o = self.next_open
        assert o.get('flags', 0) == c.r[6] and c.cstr(c.r[4]).decode() == o['path'] and c.cstr(c.r[5]) == b'file'
        if o.get('fail'): return 0
        h, sp = c.alloc(0x404b8), c.alloc(0x900)
        c.m.w32(h, sp); c.m.w32(h + 0x404b4, o.get('index', 0) & 0xffffffff)
        c.m.w32(sp + 0x5c, o.get('codec', 5) << 16)
        for key, off, bit in (('ag', 0x29c, 0x40000), ('tg', 0x2a0, 0x80000)):
            if key in o:
                s = c.alloc(80); c.put(s, o[key]); c.m.w32(sp + off, s)
                c.m.w32(sp + 0x28, c.m.r32(sp + 0x28) | bit)
        for k, v in o.get('kv', ()):                        # what the M4A / WMA hooks do during the open
            ks, vs = c.alloc(64), c.alloc(80); c.put(ks, k); c.put(vs, v)
            c.call(self.lab['f1_kv'], ks, vs)
        return h

    def open(self, path, data=None, **o):
        """Run f1_open on a file; returns the (album, track) factors of the stream, or the handle."""
        c = self.c
        if data is not None: self.files[path] = data
        p = c.alloc(len(path) + 1); c.put(p, path.encode())
        f_ = c.alloc(8); c.put(f_, b'file')
        self.next_open = dict(o, path=path)
        h = c.call(self.lab['f1_open'], p, f_, o.get('flags', 0))
        assert (h == 0) == bool(o.get('fail'))
        assert not self.handles, 'file left open'
        assert not [1 for n in c.live.values() if n == BUFSZ + 16], 'buffer leaked'
        i = o.get('index', 0)
        if h and 0 <= i < 3: return tuple(bitsf(c.m.r32(TAB + 8 * i + 4 * k)) for k in (0, 1))
        return h

    def mode(self, v): self.c.m.w32(self.cfg + 0x34, v & 0xffffffff)


# ---- synthetic files (made-up contents only) ---------------------------------------------------------------------------

def vcomment(tags, vendor=b'test'):
    b = struct.pack('<I', len(vendor)) + vendor + struct.pack('<I', len(tags))
    return b + b''.join(struct.pack('<I', len(t)) + t for t in tags)


def flac(tags, pic=0):
    blk = lambda t, d, last=0: bytes([last << 7 | t]) + len(d).to_bytes(3, 'big') + d
    b = b'fLaC' + blk(0, bytes(34))
    if pic: b += blk(6, b'\xee' * pic)
    return b + blk(4, vcomment(tags)) + blk(1, bytes(100), 1) + b'\xff\xf8' * 500


def ogg(tags, page=4080):
    ident = b'\x01vorbis' + bytes(23); com = b'\x03vorbis' + vcomment(tags) + b'\x01'
    setup = b'\x05vorbis' + b'\x77' * 3000

    def pages(payloads):
        out, stream, lace, k = b'', b'', [], 0
        for p in payloads:
            lace += [255] * (len(p) // 255) + [len(p) % 255]; stream += p
        per = max(1, min(255, page // 255))
        while k < len(lace):
            seg = lace[k:k + per]; n = sum(seg); k += per
            out += b'OggS' + bytes(22) + bytes([len(seg)]) + bytes(seg) + stream[:n]; stream = stream[n:]
        return out
    return pages([ident]) + pages([com, setup]) + b'OggS' + bytes(200)


def syncsafe(n): return bytes([n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127])


def txxx(k, v, enc=0):
    if enc == 0: return b'\0' + k.encode('latin-1') + b'\0' + v.encode('latin-1')
    if enc == 3: return b'\3' + k.encode() + b'\0' + v.encode() + b'\0'
    if enc == 1: return b'\1\xff\xfe' + k.encode('utf-16le') + b'\0\0\xff\xfe' + v.encode('utf-16le')
    if enc == 'be': return b'\1\xfe\xff' + k.encode('utf-16be') + b'\0\0\xfe\xff' + v.encode('utf-16be')
    return b'\2' + k.encode('utf-16be') + b'\0\0' + v.encode('utf-16be') + b'\0\0'


def id3(frames, ver=3, plain=False, ext=False, pad=200):
    b = b''
    for fid, d in frames:
        n = syncsafe(len(d)) if ver == 4 and not plain else struct.pack('>I', len(d))
        b += fid + n + b'\0\0' + d
    if ext: b = (syncsafe(6) + b'\1\0' if ver == 4 else struct.pack('>I', 6) + bytes(6)) + b
    b += bytes(pad)
    return b'ID3' + bytes([ver, 0, 0x40 if ext else 0]) + syncsafe(len(b)) + b


def apev2(items, v1=False):
    b = b''.join(struct.pack('<II', len(v), 0) + k + b'\0' + v for k, v in items)
    head = b'APETAGEX' + struct.pack('<IIII', 2000, len(b) + 32, len(items), 0xa0000000) + bytes(8)
    foot = b'APETAGEX' + struct.pack('<IIII', 2000, len(b) + 32, len(items), 0x80000000) + bytes(8)
    return head + b + foot + (b'TAG' + bytes(125) if v1 else b'')


def iff(chunks, big):
    e = '>' if big else '<'
    b = b''.join(i + struct.pack(e + 'I', len(d)) + d + bytes(len(d) & 1) for i, d in chunks)
    return (b'FORM' if big else b'RIFF') + struct.pack(e + 'I', len(b) + 4) + (b'AIFF' if big else b'WAVE') + b
