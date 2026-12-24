"""B21: decode a stretch of an MP3 with the player's own MP3 decoder (stock dec_proc, in the MIPS emulator) and
compare it sample by sample with a float reference decode (ffmpeg, f32le, same file).

Usage: python -E -P b21_decode.py <stock player> <file.mp3> <ref_f32.raw> <start s> <seconds> [preroll frames] [out.raw]

The decode starts <preroll> frames before <start s> at a frame boundary, exactly like a seek in the player (the
splitter hands dec_proc fixed-size chunks from a frame position; codec set(1) marks the seek).
Reports: peaks above full scale in the reference, the player's values there, wrap-arounds (sign flips where the
reference is near full scale), the largest sample-to-sample jumps in both, and the error after alignment.
"""
import array, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B1', 'scripts'))
import numpy as np
from lossy_check import Player

SR = [[11025, 12000, 8000], [0, 0, 0], [22050, 24000, 16000], [44100, 48000, 32000]]
BR1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
BR2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]


def frames(data):
    """byte offsets of the MPEG audio frames (layer III), after an ID3v2 tag."""
    p = 0
    if data[:3] == b'ID3':
        sz = (data[6] & 127) << 21 | (data[7] & 127) << 14 | (data[8] & 127) << 7 | data[9] & 127
        p = 10 + sz
    out = []
    while p + 4 <= len(data):
        h = int.from_bytes(data[p:p + 4], 'big')
        if h >> 21 != 0x7ff:
            p += 1; continue
        ver = h >> 19 & 3; br = h >> 12 & 15; sr = h >> 10 & 3; pad = h >> 9 & 1
        if ver == 1 or br in (0, 15) or sr == 3 or (h >> 17 & 3) != 1:
            p += 1; continue
        rate = SR[ver][sr]
        if ver == 3: n = 144000 * BR1[br] // rate + pad
        else: n = 72000 * BR2[br] // rate + pad
        out.append(p); p += n
    return out


def decode_stretch(player, data, fr, k0, nfr, chunk):
    """decode frames k0 .. k0 + nfr as the player does after a seek to frame k0; returns int16 interleaved."""
    pl = Player(player, False)
    pl.decoder(); pl.start_es()
    pcm = bytearray(); pos = fr[k0]; end = fr[min(k0 + nfr, len(fr) - 1)]
    while pos < end:
        pcm += pl.packet(data[pos:pos + chunk]); pos += chunk
    return np.frombuffer(bytes(pcm), dtype='<i2').copy(), pl


def main():
    player, mp3, ref = sys.argv[1:4]
    t0, dur = float(sys.argv[4]), float(sys.argv[5])
    pre = int(sys.argv[6]) if len(sys.argv) > 6 else 4
    out = sys.argv[7] if len(sys.argv) > 7 else None
    data = open(mp3, 'rb').read()
    fr = frames(data)
    R = np.fromfile(ref, dtype='<f4').reshape(-1, 2)
    # ffmpeg drops the encoder delay + 529 (LAME tag): sample 0 of R = sample (1105) of the raw decoder output
    # counted from the first audio frame after the Info frame.  We align by search anyway.
    k0 = int(t0 * 44100 / 1152) - pre
    nfr = int(dur * 44100 / 1152) + pre + 1
    _, size = Player(player, False).split(data[fr[0]:])      # without the ID3v2 tag (its parser needs more libc)
    print("splitter packet size", size)
    y, pl = decode_stretch(player, data, fr, k0, nfr, size)
    y = y.reshape(-1, 2)
    if out: y.tofile(out)
    # alignment: decoder output sample 0 = (k0 - 1) * 1152 - delay in R terms (frame 0 = Info frame), search +-3000
    guess = (k0 - 1) * 1152 - 1105
    skip = (pre + 1) * 1152                        # compare after the preroll
    best = None
    for o in range(-3000, 3001):
        a = guess + o + skip
        seg = R[a:a + 4000, 0] * 32768.0
        e = np.mean(np.abs(np.clip(seg, -32768, 32767) - y[skip:skip + 4000, 0]))
        if best is None or e < best[0]: best = (e, o)
    off = guess + best[1]
    n = min(len(y), len(R) - off)
    y = y[:n]; r = R[off:off + n] * 32768.0
    rc = np.clip(np.round(r), -32768, 32767)
    print(f'frames {k0}..{k0 + nfr} (preroll {pre}), player samples {n}, alignment offset {best[1]} (mean err {best[0]:.2f})')
    s = slice(skip, n)
    err = np.abs(y[s].astype(np.int32) - rc[s])
    print(f'after preroll: mean |player - clipped ref| {err.mean():.3f}, max {err.max():.0f} at '
          f'{(off + skip + np.argmax(err) // 2) / 44100:.4f} s (ch {np.argmax(err) % 2})')
    over = np.argwhere(np.abs(r[s]) > 32767.5)
    print(f'reference samples above full scale in the stretch: {len(over)}')
    for i, c in over[:12]:
        j = i + skip
        print(f'  t {(off + j) / 44100:.5f} s ch {c}: ref {r[j, c] / 32768:+.4f} FS ({r[j, c]:+.0f}), player {y[j, c]:+d}, '
              f'neighbours player {y[j - 1, c]:+d} {y[j + 1, c]:+d}')
    wrap = [(i, c) for i, c in over if np.sign(y[i + skip, c]) != np.sign(r[i + skip, c])]
    print(f'wrap-arounds (sign of the player sample opposite to the over-full-scale reference): {len(wrap)}')
    for name, x in (('player', y[s].astype(np.int32)), ('ref clipped', rc[s])):
        d = np.abs(np.diff(x, axis=0))
        i = np.argmax(d)
        print(f'largest sample-to-sample step, {name}: {d.max():.0f} at {(off + skip + i // 2) / 44100:.4f} s; '
              f'steps > 30000: {(d > 30000).sum()}')
    # the start (first frames after the seek)
    for f in range(0, skip // 1152 + 2):
        a, b = f * 1152, (f + 1) * 1152
        e = np.abs(y[a:b].astype(np.int32) - rc[a:b])
        print(f'  frame {f} after the landing: max |player - ref| {e.max():.0f}, mean {e.mean():.1f}, '
              f'player peak {np.abs(y[a:b]).max()}, ref peak {np.abs(rc[a:b]).max():.0f}, '
              f'max step player {np.abs(np.diff(y[a:b].astype(np.int32), axis=0)).max()} ref {np.abs(np.diff(rc[a:b], axis=0)).max():.0f}')
    head = y[:skip]
    print(f'first {skip} samples (preroll, seek landing): peak {np.abs(head).max()}, '
          f'max step {np.abs(np.diff(head.astype(np.int32), axis=0)).max()}, '
          f'zero samples {int((head == 0).all(axis=1).sum())}')


if __name__ == '__main__':
    main()
