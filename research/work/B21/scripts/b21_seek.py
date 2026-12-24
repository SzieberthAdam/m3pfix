"""B21: a seek as the player does it, with the player's own MP3 decoder (stock dec_proc, or with B1's mp3_trim).

Usage: python -E -P b21_seek.py <stock player> <file.mp3> <ref_f32.raw> <land frame> [b1] [frames after]

Plays 12 frames from 40 frames before the landing frame (so the decoder runs with a parsed header and a filled
bit reservoir, as during playback), then dec_set(1) (packet 0x1915: what the player sends after every seek) and
continues from the byte position of the landing frame, as fmt_seek does after it has found a frame header.
Prints, for the frames around the landing, how far the output is from the float reference.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B1', 'scripts'))
import numpy as np
from lossy_check import Player
from b21_decode import frames


def seek_decode(player, data, fr, land, after, patched=False, chunk=417, before=12, start_back=40, pl=None, ch=2):
    pl = pl or Player(player, patched)
    pl.decoder(); pl.m.sw(pl.fmt + 0x20, ch); pl.start_es()       # the splitter's channel count
    pos = fr[land - start_back]; pre = bytearray()
    for _ in range(before * 2):
        pre += pl.packet(data[pos:pos + chunk]); pos += chunk
    pl.start_es()                                   # the seek: dec_set(1) -> fresh hip, first output muted
    pos = fr[land]; end = fr[land + after]; out = bytearray()
    while pos < end:
        out += pl.packet(data[pos:pos + chunk]); pos += chunk
    return np.frombuffer(bytes(out), dtype='<i2').reshape(-1, 2).astype(np.int32), pl


def report(y, R, land, log=print, nfr=6):
    """y = output after the seek; its sample 0 is frame `land`'s first sample in the decoder's timeline."""
    off = (land - 1) * 1152 - 1105 + 0          # frame 0 = the Info frame; 1105 = 576 + 529 dropped by ffmpeg
    # find the exact alignment on the clean part (frame 3 on)
    best = None
    for o in range(-2400, 2401):
        a = off + o + 3 * 1152
        if a < 0: continue
        e = np.abs(np.clip(np.round(R[a:a + 2304, 0] * 32768), -32768, 32767) - y[3 * 1152:5 * 1152, 0]).mean()
        if best is None or e < best[0]: best = (e, o)
    off += best[1]
    r = np.clip(np.round(R[off:off + len(y)] * 32768), -32768, 32767)
    rows = []
    for f in range(nfr):
        a, b = f * 1152, (f + 1) * 1152
        e = np.abs(y[a:b] - r[a:b])
        st = np.abs(np.diff(y[max(a - 1, 0):b], axis=0))
        rows.append((f, int(e.max()), float(e.mean()), int(np.abs(y[a:b]).max()), int(st.max()),
                     int(np.abs(np.diff(r[max(a - 1, 0):b], axis=0)).max()), int((y[a:b] == 0).all(axis=1).sum())))
        log(f'  frame {f}: max |out - ref| {rows[-1][1]}, mean {rows[-1][2]:.1f}, out peak {rows[-1][3]}, '
            f'max step out {rows[-1][4]} (ref {rows[-1][5]}), silent samples {rows[-1][6]}')
    log(f'  (alignment {best[1]}, mean error there {best[0]:.2f}; {len(y)} samples after the seek)')
    return rows, off


if __name__ == '__main__':
    player, mp3, ref, land = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    patched = len(sys.argv) > 5 and sys.argv[5] == 'b1'
    after = int(sys.argv[6]) if len(sys.argv) > 6 else 8
    data = open(mp3, 'rb').read(); fr = frames(data)
    R = np.fromfile(ref, dtype='<f4').reshape(-1, 2)
    y, _ = seek_decode(player, data, fr, land, after, patched)
    print(f'seek to frame {land} ({land * 1152 / 44100:.3f} s), {"B1 mp3_trim" if patched else "stock"}:')
    report(y, R, land)
