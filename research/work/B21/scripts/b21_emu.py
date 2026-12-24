"""B21 emulation: the player's own MP3 decoder (dec_set, dec_proc, hip) in the MIPS emulator of B1, stock and with
B21 (and with B1's mp3_trim), on synthetic files made by ffmpeg (libmp3lame) and, if given, on another MP3.

Usage: python -E -P b21_emu.py <stock player> [<tmp dir>] [<extra.mp3> <extra_ref_f32.raw>]
"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(here, '..', '..', 'B1', 'scripts'))
import numpy as np
from lossy_check import Player
from b21_decode import frames
from b21_seek import seek_decode, report
import b21_asm

# name: ffmpeg output options (libmp3lame); all from the same synthetic signal
FILES = {
    'cbr320': ['-ar', '44100', '-ac', '2', '-b:a', '320k'],
    'cbr128': ['-ar', '44100', '-ac', '2', '-b:a', '128k'],
    'v0': ['-ar', '44100', '-ac', '2', '-q:a', '0'],
    'v9': ['-ar', '44100', '-ac', '2', '-q:a', '9'],
    'cbr32': ['-ar', '44100', '-ac', '2', '-b:a', '32k'],
    'm22_32': ['-ar', '22050', '-ac', '2', '-b:a', '32k'],
    'mono64': ['-ar', '44100', '-ac', '1', '-b:a', '64k'],
}


def signal(path, secs=40):
    """loud synthetic music: chords, a kick, bursts of noise, hard-clipped above full scale in places."""
    sr = 44100; t = np.arange(secs * sr) / sr
    x = np.zeros((len(t), 2))
    for k, f in enumerate((110, 220, 277.2, 329.6, 440, 554.4, 659.3, 880)):
        x[:, 0] += 0.12 * np.sin(2 * np.pi * f * t + k) * (1 + 0.5 * np.sin(2 * np.pi * 0.31 * t * (k + 1)))
        x[:, 1] += 0.12 * np.sin(2 * np.pi * f * 1.003 * t + 2 * k)
    beat = (t * 2.1) % 1
    kick = np.sin(2 * np.pi * 50 * beat) * np.exp(-beat * 18)
    x += 0.6 * kick[:, None]
    rng = np.random.default_rng(21)
    bursts = ((t * 0.7) % 1 < 0.15)[:, None] * rng.normal(0, 0.25, x.shape)
    x += bursts
    x = np.clip(x * 1.15, -1, 1)
    (x * 32767).astype('<i2').tofile(path)


def make_files(tmp, log=print):
    os.makedirs(tmp, exist_ok=True)
    raw = os.path.join(tmp, 'src_s16.raw')
    if not os.path.exists(raw):
        signal(raw)
    out = {}
    for name, opt in FILES.items():
        mp3 = os.path.join(tmp, name + '.mp3'); ref = os.path.join(tmp, name + '_f32.raw')
        if not os.path.exists(mp3):
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 's16le', '-ar', '44100',
                            '-ac', '2', '-i', raw, '-c:a', 'libmp3lame'] + opt + [mp3], check=True)
        if not os.path.exists(ref):
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', mp3,
                            '-f', 'f32le', '-c:a', 'pcm_f32le', ref], check=True)
        out[name] = (mp3, ref)
    return out


def player(stock, b1=False, b21=False):
    pl = Player(stock, b1)
    if b21: b21_asm.apply(pl.m)
    return pl


def info(data, fr):
    h = int.from_bytes(data[fr[1]:fr[1] + 4], 'big')
    ver = h >> 19 & 3; ch = 1 if (h >> 6 & 3) == 3 else 2
    spf = 1152 if ver == 3 else 576
    return spf, ch


def frame_rows(y, r, spf, n):
    rows = []
    for f in range(n):
        a, b = f * spf, (f + 1) * spf
        e = np.abs(y[a:b] - r[a:b])
        rows.append((int(e.max()) if len(e) else 0, int(np.abs(y[a:b]).max()) if len(e) else 0, bool((y[a:b] == 0).all())))
    return rows


def seek_case(stock, mp3, ref, land, after=36, log=print):
    """stock and B21 for one landing frame; returns (stock wrong frames, B21 silenced frames, B21 ok)."""
    data = open(mp3, 'rb').read(); fr = frames(data)
    spf, ch = info(data, fr)
    R = np.fromfile(ref, dtype='<f4').reshape(-1, ch)
    _, size = Player(stock, False).split(data[fr[0]:])
    res = {}
    for b21 in (False, True):
        y, _ = seek_decode(stock, data, fr, land, after if size < 300 else 12, chunk=size, before=5, ch=ch,
                           pl=player(stock, b21=b21))
        res[b21] = y
    y0, y1 = res[False], res[True]
    if ch == 1: y0, y1 = y0.reshape(-1, 1), y1.reshape(-1, 1)
    # alignment: cross-correlate a late, clean part of the stock output with the reference around the landing
    rr = R
    seg = y0[-4 * spf:, 0].astype(np.float64)
    lo_ = max(0, (land - 8) * spf); hi_ = min(len(rr), (land + after + 16) * spf)
    win = rr[lo_:hi_, 0] * 32768.0
    c = np.correlate(win, seg, 'valid')
    cand = np.argsort(c)[-5:]
    best = None
    for i in cand:
        e = np.abs(np.clip(np.round(win[i:i + len(seg)]), -32768, 32767) - seg).mean()
        if best is None or e < best[0]: best = (e, int(i))
    off = lo_ + best[1] - (len(y0) - 4 * spf)
    n = min(len(y0), len(y1))
    r = np.clip(np.round(rr[off:off + n] * 32768), -32768, 32767)
    nf = n // spf
    s_rows = frame_rows(y0[:n], r, spf, nf); b_rows = frame_rows(y1[:n], r, spf, nf)
    wrong = [k for k, x in enumerate(s_rows) if x[0] > 8]
    silent = 0
    while silent < nf and b_rows[silent][2]: silent += 1
    # the faded frame: first 512 interleaved samples ramped, the rest exact; every later frame exact
    fa = silent * spf
    flat = y1[:n].reshape(-1); rf = r.reshape(-1)
    j = np.arange(min(512, len(flat) - fa * ch))
    want = np.floor(rf[fa * ch:fa * ch + len(j)] * j / 512)
    ramp_err = int(np.abs(flat[fa * ch:fa * ch + len(j)] - want).max()) if len(j) else 99
    after_ramp = np.abs(flat[fa * ch + 512:] - rf[fa * ch + 512:])
    exact = int(after_ramp.max()) if len(after_ramp) else 99
    ok = best[0] < 2 and off >= 0 and silent >= 2 and ramp_err <= 2 and exact <= 2
    steps0 = int(np.abs(np.diff(y0[:n].astype(np.int64), axis=0)).max())
    steps1 = int(np.abs(np.diff(y1[:n].astype(np.int64), axis=0)).max())
    stepr = int(np.abs(np.diff(r, axis=0)).max())
    log(f'  frame {land}: stock wrong frames {wrong} (worst {max(x[0] for x in s_rows)}, max step {steps0}); '
        f'B21: {silent} silent, fade error {ramp_err}, then max |out - ref| {exact}, max step {steps1} '
        f'(reference {stepr})' + ('' if ok else '  FAIL'))
    return wrong, silent, ok


def same_as_stock(stock, mp3, b1, npk=24, seek_early=False):
    """no seek (or a seek before the header is parsed): B21 gives the bytes of stock (or of B1) exactly."""
    data = open(mp3, 'rb').read(); fr = frames(data); d = data[fr[0]:]
    outs = []
    for b21 in (False, True):
        pl = player(stock, b1=b1, b21=b21)
        start, size = pl.split(d); pl.decoder(); pl.m.sw(pl.fmt + 0x20, info(data, fr)[1]); pl.start_es()
        pos = start; pcm = bytearray()
        for k in range(npk):
            if seek_early and k == 1:
                pl.start_es(); pos = fr[400] - fr[0]
            pcm += pl.packet(d[pos:pos + size]); pos += size
        outs.append(bytes(pcm))
    return outs[0] == outs[1], len(outs[0]) // 4


def b1_with_b21(stock, mp3, land):
    """B1 (mp3_trim) + B21 after a seek gives exactly B21's output (mp3_trim is off after a seek)."""
    data = open(mp3, 'rb').read(); fr = frames(data)
    _, size = Player(stock, False).split(data[fr[0]:])
    a, _ = seek_decode(stock, data, fr, land, 8, chunk=size, before=5, pl=player(stock, b21=True))
    b, _ = seek_decode(stock, data, fr, land, 8, chunk=size, before=5, pl=player(stock, b1=True, b21=True))
    return bool((a == b).all()) and len(a) == len(b)


def emulate(stock, tmp, extra=None, log=print):
    ok = True
    files = make_files(tmp, log)
    if extra: files['extra'] = extra
    hist = {}
    for name, (mp3, ref) in files.items():
        data = open(mp3, 'rb').read(); nfr = len(frames(data))
        log(f'{name}: {nfr} frames, {len(data)} bytes')
        lands = [157, 1009] if name != 'extra' else [12781, 9528]
        for land in lands:
            if land + 20 >= nfr: continue
            wrong, silent, good = seek_case(stock, mp3, ref, land, log=log)
            ok &= good
            hist.setdefault(name, []).append((len(wrong), silent))
    log('stock wrong frames / B21 silenced frames per seek: ' + '; '.join(f'{k} {v}' for k, v in hist.items()))
    for name in ('cbr128', 'v0', 'cbr32', 'mono64'):
        mp3 = files[name][0]
        for b1 in (False, True):
            s, n = same_as_stock(stock, mp3, b1)
            ok &= s
            log(f'{name} from the start without a seek, {"B1" if b1 else "stock"} vs + B21: identical ({n} samples): {s}')
        s, n = same_as_stock(stock, mp3, True, seek_early=True)
        ok &= s
        log(f'{name} with B1, seek between the Xing/Info packet and the next (header not parsed yet): '
            f'identical to B1 alone ({n} samples): {s}')
    for name in ('cbr128', 'v9'):
        s = b1_with_b21(stock, files[name][0], 311)
        ok &= s
        log(f'{name} seek with B1 + B21: identical to B21 alone: {s}')
    return ok


if __name__ == '__main__':
    stock = sys.argv[1]
    tmp = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, '..', 'tmp')
    extra = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else None
    print('B21 EMULATION OK' if emulate(stock, tmp, extra) else 'B21 EMULATION FAILURES')
