"""Run the player's own MP3 splitter and decoder (stock, and with the switch's trimming) on test files.

Usage: python -E -P lossy_check.py <stock player> <test folder>
The test folder is made by make_lossy_tests.py (synthetic signals split at odd sample positions, encoded by ffmpeg).
Checks: decoder delay of this build, start and end trim, the join of two tracks (sample count and continuity),
a seek, and files without a LAME tag (byte-identical to stock).
"""
import array, os, struct, sys, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mipsemu import Machine
import lossy_mp3

STUB = 0x00e00000


class Player:
    def __init__(self, path, patched):
        self.m = m = Machine(path)
        if patched:
            for va, b, _, _ in lossy_mp3.edits():
                m.write(va, b)

    def split(self, data):
        """fmt_read_header on data: returns (start position, packet size)."""
        m = self.m; pos = [0]
        io = m.malloc(0x100)
        def a(i): return m.r[4 + i]
        def rd():
            buf, n = a(1), a(2); c = data[pos[0]:pos[0] + n]; m.write(buf, c); pos[0] += len(c); m.r[2] = len(c)
        def sk():
            off = a(2) | a(3) << 32; off = off - (1 << 64) if off >> 63 else off
            wh = m.lw(m.r[29] + 0x10)
            pos[0] = off if wh == 0 else pos[0] + off if wh == 1 else len(data) + off
            m.r[2] = pos[0]; m.r[3] = 0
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
        ctx = m.malloc(0x8d0); m.call('fmt_create', ctx); m.sw(ctx + 0x1c, io)
        assert m.call('fmt_read_header', ctx, m.malloc(0x800)) == 0
        return pos[0], m.lw(ctx + 0x8c4)

    def decoder(self):
        m = self.m
        obj = m.malloc(m.lw(0xadac34))             # av_create_object_by_templet: malloc(size), memset 0
        m.call('dec_create', obj)
        self.obj = obj; self.proc = m.lw(obj + 0x24)
        m.call(m.lw(obj + 0x1c), obj)              # init
        fmt = m.malloc(0x40); m.sw(fmt + 0x20, 2); m.sw(fmt + 0x24, 44100)
        self.outb = m.malloc(0x10000); self.out = m.malloc(0x40); m.sw(self.out, fmt); m.sw(self.out + 0xc, self.outb)
        self.inb = m.malloc(0x10000); self.ind = m.malloc(0x40); m.sw(self.ind + 0xc, self.inb)
        self.fmt = fmt

    def start_es(self):
        m = self.m; m.call(m.lw(self.obj + 0x2c), self.obj, 1, 0, 0)   # packet 0x1915 -> codec set(1)

    def packet(self, chunk):
        """play_pkt: call proc until the packet is used up; returns the PCM bytes."""
        m = self.m; pcm = bytearray()
        m.write(self.inb, chunk); m.sw(self.ind + 0x2c, 0); m.sw(self.ind + 0x3c, len(chunk))
        while True:
            m.call(self.proc, self.obj, self.out, self.ind)
            n = m.lw(self.out + 0x3c)
            pcm += m.read(self.outb, n)
            if m.lw(self.ind + 0x3c) == 0 and n == 0:
                return pcm

    def decode(self, data, seek_at=None, with_cut=False):
        """Whole file as the player plays it; seek_at = (packet index, byte position) simulates a seek."""
        start, size = self.split(data)
        self.decoder(); self.start_es()
        pcm = bytearray(); pos = start; k = 0; cut = 0
        while pos < len(data):
            if seek_at and k == seek_at[0]:
                self.start_es(); pos = seek_at[1]; cut = len(pcm)
            pcm += self.packet(data[pos:pos + size]); pos += size; k += 1
        pcm += self.packet(b'')                      # end of stream: nothing more comes out
        return (bytes(pcm), start, size, cut) if with_cut else (bytes(pcm), start, size)


def read_wav(p):
    w = wave.open(p); a = array.array('h', w.readframes(w.getnframes())); return a, w.getnchannels()


def align(dec, src, ch, lo=-1400, hi=1400):
    """offset o so that dec[i + o] ~ src[i] (first channel), and the mean absolute error there."""
    D, S = dec[0::ch], src[0::ch]
    best = None
    base = min(4000, len(S) // 3)
    for o in range(lo, hi):
        if base + o < 0 or base + o + 2000 > len(D): continue
        e = sum(abs(D[base + o + k] - S[base + k]) for k in range(0, 2000, 5))
        if best is None or e < best[0]: best = (e, o)
    o = best[1]
    n = min(len(S), len(D) - o) if o >= 0 else min(len(S) + o, len(D))
    err = sum(abs(D[i + o] - S[i]) for i in range(max(0, -o), n, 3)) / max(1, len(range(max(0, -o), n, 3)))
    return o, err


def zero_runs(x, ch, minlen=64):
    L = x[0::ch]; out = []; i = 0
    while i < len(L):
        if L[i] == 0:
            j = i
            while j < len(L) and L[j] == 0: j += 1
            if j - i >= minlen: out.append((i, j))
            i = j
        else:
            i += 1
    return out


def window_err(dec, src, ch, lo, hi):
    D, S = dec[0::ch], src[0::ch]
    hi = min(hi, len(S), len(D))
    return sum(abs(D[i] - S[i]) for i in range(lo, hi)) / max(1, hi - lo)


def lame_tag(data):
    """(frames x samples per frame, delay, padding) from a Xing/Info tag with an encoder name, else None."""
    for tag in (b'Xing', b'Info'):
        i = data.find(tag, 0, 4096)
        if i >= 0 and 65 <= (data[i + 0x78] | 0x20) - 0x20 + 0x20 <= 0x7a:
            p = i + 0x78
            frames = int.from_bytes(data[i + 8:i + 12], 'big')
            h = data.rfind(b'\xff', 0, i)
            spf = 1152 if data[h + 1] & 0x18 == 0x18 else 576
            return frames * spf, data[p + 21] << 4 | data[p + 22] >> 4, (data[p + 22] & 15) << 8 | data[p + 23]
    return None


def mp3_suite(player, folder, groups=('', 'm22', 's48'), kinds=('cbr', 'vbr', 'noxing', 'noenc'), log=print):
    """Stock and switch, tracks a and b of every variant.  With a LAME tag the switch must give exactly the
    samples the tag names (as far as the player's decoder outputs them at all), start in step with the source
    and join a and b without a gap; without one it must give the stock bytes."""
    SPLIT = 100003
    ok = True
    for g in groups:
        src, ch = read_wav(os.path.join(folder, f'src{g}.wav'))
        ref_a, _ = read_wav(os.path.join(folder, f'a{g}.wav'))
        for kind in kinds:
            fa, fb = (os.path.join(folder, f'{x}{g}_{kind}.mp3') for x in 'ab')
            if not os.path.exists(fa): continue
            res = {}
            for patched in (False, True):
                res[patched] = [array.array('h', Player(player, patched).decode(open(f, 'rb').read())[0]) for f in (fa, fb)]
            sa, sb = res[False]; a, b = res[True]
            tags = [lame_tag(open(f, 'rb').read()) for f in (fa, fb)]
            os_, _ = align(sa, ref_a, ch)
            log(f'{g or "s44"} {kind:6} stock : a {len(sa) // ch} samples (source {len(ref_a) // ch}), offset {os_}, '
                f'zero runs {zero_runs(sa, ch)[:3]}')
            if tags[0] is None:
                same = (sa, sb) == (a, b); ok &= same
                log(f'{g or "s44"} {kind:6} switch: no LAME-style tag, output byte-identical to stock: {same}')
                continue
            exp = []
            for (tot, d, p), st in zip(tags, (sa, sb)):
                exp.append(min(tot - d - p, len(st) // ch - d - 529))
            oa, ea = align(a, ref_a, ch)
            j = array.array('h', bytes(a) + bytes(b))
            oj, ej = align(j, src, ch, lo=-1400, hi=3000)
            jw = window_err(j, src, ch, SPLIT - 1152, SPLIT + 1152)
            lost = [(tot - d - p) - e for (tot, d, p), e in zip(tags, exp)]
            good = len(a) // ch == exp[0] and len(b) // ch == exp[1] and oa == 0 and oj == 0 and not zero_runs(a, ch)
            if lost[0] == 0: good &= jw < 2 * ej + 50
            ok &= good
            log(f'{g or "s44"} {kind:6} switch: a {len(a) // ch}, b {len(b) // ch} samples (tags {tags[0][0] - tags[0][1] - tags[0][2]}, '
                f'{tags[1][0] - tags[1][1] - tags[1][2]}; the stock decoder never outputs {lost} of them), offset {oa}, '
                f'a+b offset {oj}, error at the join {jw:.0f} vs {ej:.0f} overall' + (' OK' if good else ' FAIL'))
    return ok


def seek_case(player, folder, log=print):
    """A seek after 30 packets to packet 60: from there the switch must give the stock bytes."""
    data = open(os.path.join(folder, 'a_cbr.mp3'), 'rb').read()
    out = {}
    start, size = Player(player, False).split(data)          # the same file position for both
    for patched in (False, True):
        pl = Player(player, patched)
        pcm, _, _, cut = pl.decode(data, seek_at=(30, start + 60 * size), with_cut=True)
        out[patched] = pcm[cut:]
    same = out[False] == out[True]
    log(f'seek after 30 packets to packet 60: output after the seek byte-identical to stock ({len(out[True]) // 4} samples): {same}')
    return same


if __name__ == '__main__':
    player, folder = sys.argv[1], sys.argv[2]
    r1 = mp3_suite(player, folder)
    r2 = seek_case(player, folder)
    print('MP3 ALL OK' if r1 and r2 else 'MP3 FAILURES')
