"""Run the player's own M4A splitter (mov_read_header) and AAC decoder (aac_init / aac_set / aac_proc around FAAD's
NeAACDecDecode), stock and with the switch's AAC trimming, on the test files of make_aac_tests.py.

Usage: python -E -P aac_check.py <stock player> <test folder> [quick]

The splitter part runs mov_create and mov_read_header on the file (this is where the switch reads the edit list
and iTunSMPB); the packets (one AAC frame each, as stsz/stco give them) are cut in Python and fed to the decoder the
way play_pkt does: proc is called until the packet is used up.  The start packet (0x1915) is codec set(1).
"""
import array, os, struct, sys, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mipsemu import Machine
import make_aac_tests as mk

STUB = 0x00e00000
MOV_SIZE_VA, AAC_SIZE_VA = 0xada134, 0xadaaa4   # obj_mov_splitter / obj_aac_decoder: object size
AAC_CREATE = 0x8efc98                           # the decoder's aac_create (the ADTS splitter has one of the same name)


def frames_of(b):
    """[(offset, size)] of the first trak's samples (stsz, stsc, stco)."""
    st = lambda t: mk.find(b, [b'moov', b'trak', b'mdia', b'minf', b'stbl', t])[1]
    o = st(b'stsz')[0] + 8
    fixed, n = struct.unpack('>II', b[o + 4:o + 12])
    sizes = [fixed] * n if fixed else list(struct.unpack('>%dI' % n, b[o + 12:o + 12 + 4 * n]))
    o = st(b'stco')[0] + 8
    nc = struct.unpack('>I', b[o + 4:o + 8])[0]
    chunks = struct.unpack('>%dI' % nc, b[o + 8:o + 8 + 4 * nc])
    o = st(b'stsc')[0] + 8
    ne = struct.unpack('>I', b[o + 4:o + 8])[0]
    ents = [struct.unpack('>III', b[o + 8 + 12 * k:o + 20 + 12 * k]) for k in range(ne)]
    out = []; k = 0
    for ci, off in enumerate(chunks):
        per = [e[1] for e in ents if e[0] <= ci + 1][-1]
        for _ in range(per):
            if k == n: break
            out.append((off, sizes[k])); off += sizes[k]; k += 1
    assert k == n
    return out


class Player:
    def __init__(self, path, edits=()):
        self.m = m = Machine(path)
        for va, b in edits:
            m.write(va, b)

    def split(self, data):
        """mov_create + mov_read_header; returns the splitter context."""
        m = self.m; pos = [0]
        io = m.malloc(0x100)
        def a(i): return m.r[4 + i]
        def rd():
            buf, n = a(1), a(2); c = data[pos[0]:pos[0] + n]; m.write(buf, c); pos[0] += len(c); m.r[2] = len(c)
        def sk():
            off = a(2) | a(3) << 32; off = off - (1 << 64) if off >> 63 else off
            wh = m.lw(m.r[29] + 0x10)
            pos[0] = off if wh == 0 else pos[0] + off if wh == 1 else len(data) + off
            m.r[2] = pos[0] & 0xffffffff; m.r[3] = pos[0] >> 32
        def tl(): m.r[2] = pos[0]; m.r[3] = 0
        def ioc():
            if a(1) == 0x2bc: m.write(a(2), struct.pack('<q', len(data))); m.r[2] = 0
            else: m.r[2] = 0xffffffff
        def eof(): m.r[2] = int(pos[0] >= len(data))
        for off in range(0, 0x100, 4):
            m.stubs[STUB + off] = (lambda off=off: (_ for _ in ()).throw(RuntimeError('io method %#x' % off)))
            m.sw(io + off, STUB + off)
        for off, fn in ((0x24, rd), (0x28, sk), (0x2c, tl), (0x30, eof), (0x3c, ioc)):
            m.stubs[STUB + off] = fn
        ctx = m.malloc(m.lw(MOV_SIZE_VA)); m.call('mov_create', ctx); m.sw(ctx + 0x1c, io)
        r = m.call('mov_read_header', ctx, m.malloc(0x800))
        assert r == 0, r
        self.ctx = ctx
        return ctx

    def decoder(self):
        m = self.m; ctx = self.ctx
        obj = m.malloc(m.lw(AAC_SIZE_VA))          # av_create_object_by_templet: malloc(size), memset 0
        m.call(AAC_CREATE, obj)
        self.obj = obj; self.proc = m.lw(obj + 0x24)
        f = ctx + 0x6c4                            # the splitter's stream format, as av_open hands it on
        fmt = m.malloc(0x40)
        for k in (8, 0xc, 0x10, 0x14, 0x1c, 0x20, 0x24, 0x28, 0x30): m.sw(fmt + k, m.lw(f + k))
        m.sw(fmt + 4, 0x544b5041)
        pf = m.malloc(4); m.sw(pf, fmt)
        assert m.call(m.lw(obj + 0x1c), obj, pf) == 0
        self.outb = m.malloc(0x20000); self.ofmt = m.malloc(0x40); m.sw(self.ofmt + 0x20, m.lw(fmt + 0x20))
        self.out = m.malloc(0x40); m.sw(self.out, self.ofmt); m.sw(self.out + 0xc, self.outb)
        self.inb = m.malloc(0x20000); self.ind = m.malloc(0x40); m.sw(self.ind + 0xc, self.inb)
        m.sw(self.ind, self.ofmt)

    def start_es(self):
        m = self.m; m.call(m.lw(self.obj + 0x2c), self.obj, 1, 0, 0)   # packet 0x1915 -> codec set(1)

    def packet(self, chunk, t=0):
        """play_pkt: call proc until the packet is used up; returns the PCM bytes and the number of calls."""
        m = self.m; pcm = bytearray(); calls = 0
        m.write(self.inb, chunk); m.sw(self.ind + 0x2c, 0); m.sw(self.ind + 0x3c, len(chunk)); m.sw(self.ind + 8, t)
        while True:
            m.call(self.proc, self.obj, self.out, self.ind); calls += 1
            n = m.lw(self.out + 0x3c)
            pcm += m.read(self.outb, n)
            if m.lw(self.ind + 0x3c) == 0 and n == 0:
                return bytes(pcm), calls
            if m.lw(self.ind + 0x3c) == 0 and calls > 1 and n:
                pass

    def decode(self, data, seek_at=None, group=1, with_cut=False, log_calls=None):
        """Whole file as the player plays it.  seek_at = (frame index to stop at, frame index to go on from).
        group = frames per packet."""
        self.split(data)
        fr = frames_of(data)
        self.decoder(); self.start_es()
        pcm = bytearray(); k = 0; cut = 0; empty = 0
        while k < len(fr):
            if seek_at and k == seek_at[0]:
                self.start_es(); k = seek_at[1]; cut = len(pcm); seek_at = None
            chunk = b''.join(data[o:o + s] for o, s in fr[k:k + group])
            out, calls = self.packet(chunk, t=k)
            if log_calls is not None: log_calls.append((k, len(out), calls))
            pcm += out; k += group
        pcm += self.packet(b'')[0]                   # end of stream: nothing more comes out
        return (bytes(pcm), cut) if with_cut else bytes(pcm)


def read_wav(p):
    w = wave.open(p); a = array.array('h', w.readframes(w.getnframes())); return a, w.getnchannels(), w.getframerate()


def align(dec, src, ch, lo=-3000, hi=3000, base=None):
    """offset o so that dec[i + o] ~ src[i] (first channel), and the mean absolute error there."""
    D, S = dec[0::ch], src[0::ch]
    best = None
    base = min(6000, len(S) // 3) if base is None else base
    for o in range(lo, hi):
        if base + o < 0 or base + o + 2000 > len(D): continue
        e = sum(abs(D[base + o + k] - S[base + k]) for k in range(0, 2000, 5))
        if best is None or e < best[0]: best = (e, o)
    o = best[1]
    n = min(len(S), len(D) - o) if o >= 0 else min(len(S) + o, len(D))
    rng = range(max(0, -o), n, 3)
    err = sum(abs(D[i + o] - S[i]) for i in rng) / max(1, len(rng))
    return o, err


def window_err(dec, src, ch, lo, hi):
    D, S = dec[0::ch], src[0::ch]
    hi = min(hi, len(S), len(D))
    return sum(abs(D[i] - S[i]) for i in range(lo, hi)) / max(1, hi - lo)


def zero_runs(x, minlen=64):
    out = []; i = 0
    while i < len(x):
        if x[i] == 0:
            j = i
            while j < len(x) and x[j] == 0: j += 1
            if j - i >= minlen: out.append((i, j))
            i = j
        else:
            i += 1
    return out


class Suite:
    """Every case of the AAC trimming on the player's own code; the decoder always gives two channels (mono is
    doubled by FAAD), channel 0 is compared with the source."""
    def __init__(self, player, folder, log=print):
        import lossy_aac
        self.player, self.folder, self.log = player, folder, log
        self.E = [(va, b) for va, b, _, _ in lossy_aac.edits()]
        self.ok = True

    def dec(self, name, patched, **kw):
        data = open(os.path.join(self.folder, name), 'rb').read()
        p = Player(self.player, self.E if patched else ())
        out = p.decode(data, **kw)
        pcm = array.array('h', out[0] if isinstance(out, tuple) else out)
        assert p.m.lw(p.ofmt + 0x20) == 2
        return (pcm, out[1] // 2) if isinstance(out, tuple) else pcm

    def check(self, what, cond):
        self.ok &= bool(cond)
        self.log(f'{what}: {"OK" if cond else "FAIL"}')

    def groups(self, groups=('', 's48', 'm44', 'm22'), variants=('elst', 'smpb', 'both')):
        for g in groups:
            src, sch, rate = read_wav(os.path.join(self.folder, f'src{g}.wav'))
            S = src[0::sch]
            ref = {x: read_wav(os.path.join(self.folder, f'{x}{g}.wav'))[0][0::sch] for x in 'ab'}
            tag = g or 's44'
            st = self.dec(f'a{g}_elst.m4a', False)[0::2]
            o, e = align(st, ref['a'], 1)
            self.log(f'{tag} stock a_elst: {len(st)} samples (source {len(ref["a"])}), offset {o}, error {e:.0f}')
            for v in variants:
                a = self.dec(f'a{g}_{v}.m4a', True)[0::2]; b = self.dec(f'b{g}_{v}.m4a', True)[0::2]
                oa, ea = align(a, ref['a'], 1); ob, eb = align(b, ref['b'], 1)
                j = a + b
                oj, ej = align(j, S, 1, base=len(ref['a']) - 1000)
                jw = window_err(j, S, 1, len(ref['a']) - 1024, len(ref['a']) + 1024)
                good = (len(a), len(b)) == (len(ref['a']), len(ref['b'])) and oa == ob == oj == 0 and not zero_runs(j) \
                    and jw < 2 * ej + 50
                self.check(f'{tag} {v}: a {len(a)}, b {len(b)} samples (source {len(ref["a"])}, {len(ref["b"])}), offsets {oa} {ob}, '
                           f'a+b offset {oj}, error at the join {jw:.0f} vs {ej:.0f} overall', good)
            for x in 'ab':
                same = self.dec(f'{x}{g}_none.m4a', False) == self.dec(f'{x}{g}_none.m4a', True)
                self.check(f'{tag} {x}_none (no edit list, no iTunSMPB): byte-identical to stock', same)

    def garbage(self):
        import make_aac_tests as mk
        stock = self.dec('a_none.m4a', False)
        ref = read_wav(os.path.join(self.folder, 'a.wav'))[0][0::2]
        used = {'elst_empty_first', 'elst_v1', 'smpb_bad_elst_good'}
        for name in mk.GARBAGE:
            out = self.dec(f'garbage_{name}.m4a', True)
            if name in used:
                good = len(out) // 2 == len(ref) and align(out[0::2], ref, 1)[0] == 0
                self.check(f'garbage {name} ({mk.GARBAGE[name]}): {len(out) // 2} samples, in step', good)
            else:
                self.check(f'garbage {name} ({mk.GARBAGE[name]}): byte-identical to stock', out == stock)

    def seeks(self):
        # a seek while playing: frame 30 -> frame 60; after it everything as in stock, the start trimmed
        trimmed = self.dec('a_smpb.m4a', True)
        out = {}
        for patched in (False, True):
            out[patched] = self.dec('a_smpb.m4a', patched, seek_at=(30, 60), with_cut=True)
        (sp, sc), (pp, pc) = out[False], out[True]
        self.check(f'seek at frame 30 to frame 60: after the seek byte-identical to stock ({(len(pp) - pc) // 2} samples), '
                   f'before it the trimmed start ({pc // 2} samples)', sp[sc:] == pp[pc:] and pp[:pc] == trimmed[:pc])
        # a seek before the first frame (B8 resume, a cue entry start): mov_seek clears the values; the packets
        # from the seek position on are then decoded exactly as in stock
        data = open(os.path.join(self.folder, 'a_smpb.m4a'), 'rb').read()
        res = {}
        for patched in (False, True):
            p = Player(self.player, self.E if patched else ())
            ctx = p.split(data); m = p.m
            m.sw(ctx + 0xe94, 1)                               # seekable (set by the real io layer)
            m.call(m.syms['mov_seek'], ctx, 0, 1000, 0)
            ex = (m.lw(ctx + 0x6d4) + m.lw(ctx + 0x6d8) + 3) & ~3
            cleared = m.lw(ex) == 0
            p.decoder(); p.start_es()
            pcm = bytearray()
            for o, s in frames_of(data)[43:]:
                pcm += p.packet(data[o:o + s])[0]
            pcm += p.packet(b'')[0]
            res[patched] = (bytes(pcm), cleared)
        self.check(f'seek before the first frame (resume): values cleared, output byte-identical to stock '
                   f'({len(res[True][0]) // 4} samples)', res[True][1] and res[True][0] == res[False][0])
        # three frames in one packet: the same samples (a block dropped whole with input left goes on at once)
        g3 = self.dec('a_smpb.m4a', True, group=3)
        self.check(f'three frames per packet: same output as one frame per packet ({len(g3) // 2} samples)', g3 == trimmed)


if __name__ == '__main__':
    player, folder = sys.argv[1], sys.argv[2]
    quick = len(sys.argv) > 3 and sys.argv[3] == 'quick'
    s = Suite(player, folder)
    if quick:
        s.groups(groups=('',), variants=('elst', 'smpb'))
    else:
        s.groups(); s.garbage(); s.seeks()
    print('AAC ALL OK' if s.ok else 'AAC FAILURES')
