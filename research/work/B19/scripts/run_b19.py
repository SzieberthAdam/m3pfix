"""B19: the stock MP3 splitter's open and seek on the synthetic files (make_files.py), in the emulator (b19_emu.py).

For every file: the splitter fields after fmt_read_header, then for each seek target the time fmt_seek returns (the
player's clock is set to it), the byte offset the file is left at, and the time of the audio found there.
Usage (repository root): python -E -P research/work/B19/scripts/run_b19.py [file ...]
"""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from b19_emu import Cpu, Split, bitsf                       # noqa: E402

BR = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]


def frames(data):
    """Offsets of the MPEG-1 Layer III frames after the ID3v2 tag (the first may be the Xing/Info frame)."""
    p = 0
    if data[:3] == b'ID3':
        s = data[6:10]; p = 10 + (s[0] << 21 | s[1] << 14 | s[2] << 7 | s[3])
    out = []
    while p + 4 <= len(data):
        h = data[p:p + 4]
        if h[0] == 0xff and h[1] & 0xfe == 0xfa:
            br = BR[h[2] >> 4]; pad = h[2] >> 1 & 1
            if br:
                out.append(p); p += 144000 * br // 44100 + pad; continue
        break
    info = data[out[0] + 36:out[0] + 40] in (b'Xing', b'Info', b'VBRI')
    return out, info


def where(off, fr, info):
    """Audio time (s) at byte offset `off`: the frame starting there (or the first frame after it)."""
    audio = fr[1:] if info else fr
    if off < fr[0]: return 'in the ID3 tag (%.1f MB before the audio)' % ((fr[0] - off) / 1e6)
    for k, a in enumerate(audio):
        if a >= off: return '%.2f s' % (k * 1152 / 44100)
    return 'past the audio'


def main(paths):
    cpu = Cpu()
    for p in paths:
        data = open(p, 'rb').read()
        fr, info = frames(data)
        sp = Split(data, cpu)
        rc = sp.open()
        F = sp.field
        dur = F(0x3c)
        print(f'== {os.path.basename(p)}: {len(data)} bytes, audio frames at {fr[0]}, Xing/Info: {info}, '
              f'{len(fr) - info} audio frames')
        print(f'   open={rc} +0x38(size)={F(0x38)} +0x3c(ms)={dur} +0x40(toc flag)={F(0x40) & 0xff} '
              f'+0x8c0(start)={F(0x8c0)} +0x8c4(frame bytes)={F(0x8c4)} +0x8c8(ms/frame)={bitsf(F(0x8c8)):.4f}')
        for t in (0, 10, 30, 60, 100, 120, 150, 160, 180, 190, 194, 200, 212):
            ms = t * 1000
            if ms > dur: continue
            ret, pos, log = sp.seek(ms)
            print(f'   seek {t:5.1f} s -> clock {ret / 1000:7.2f} s, offset {pos:9d}: audio at {where(pos, fr, info)}')


if __name__ == '__main__':
    args = sys.argv[1:] or [os.path.join('research/work/B19/tmp', n) for n in sorted(os.listdir('research/work/B19/tmp'))
                            if n.endswith('.mp3') and '.raw.' not in n]
    main(args)
