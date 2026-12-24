"""B19: does the FLAC splitter's seek (flac_seek 0x8c3548) handle a large picture block?  Emulated like run_b19.py.

Builds FLAC files from research/work/B19/tmp/cbr_info.raw.mp3 (ffmpeg), with a SEEKTABLE written here (a point
every 10 s, offsets relative to the first frame as the format says) and a PICTURE block of 0, 30 KB or 7.9 MB.
Usage (repository root): python -E -P research/work/B19/scripts/run_flac.py
"""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
import b19_emu as E                                          # noqa: E402

OUT = 'research/work/B19/tmp'
FLAC_READ_HEADER, FLAC_SEEK, FLAC_CTX = 0x8c4550, 0x8c3548, 0x958


def crc8(b):
    c = 0
    for x in b:
        c ^= x
        for _ in range(8): c = (c << 1 ^ 7) & 0xff if c & 0x80 else c << 1 & 0xff
    return c


def frames(d, start):
    """(offset, first sample) of every frame: sync 0xFFF8, UTF-8 frame number, header CRC-8 checked."""
    out, p = [], start
    while p < len(d) - 16:
        p = d.find(b'\xff\xf8', p)
        if p < 0: break
        b0 = d[p + 4]
        n = (b0 ^ 0xff).bit_length()
        ln = 1 if b0 < 0x80 else 8 - n
        if b0 >= 0x80 and not 2 <= ln <= 7: p += 1; continue
        v = b0 if ln == 1 else b0 & (0x7f >> ln)
        for k in range(1, ln): v = v << 6 | d[p + 4 + k] & 0x3f
        q = p + 4 + ln
        bs = d[p + 2] >> 4
        q += 1 if bs == 6 else 2 if bs == 7 else 0
        sr = d[p + 2] & 15
        q += 1 if sr == 12 else 2 if sr in (13, 14) else 0
        if crc8(d[p:q]) == d[q]: out.append((p, v))
        p += 2
    return out


def build(pic, pic_first=False, table=True):
    raw = f'{OUT}/plain.flac'
    if not os.path.exists(raw):
        subprocess.run(['C:/bin/ffmpeg.exe', '-hide_banner', '-loglevel', 'error', '-y', '-i', f'{OUT}/cbr_info.raw.mp3',
                        '-c:a', 'flac', '-map_metadata', '-1', raw], check=True)
    d = open(raw, 'rb').read()
    p, blocks = 4, []
    while True:
        h = d[p]; n = int.from_bytes(d[p + 1:p + 4], 'big'); blocks.append((h & 0x7f, d[p + 4:p + 4 + n])); p += 4 + n
        if h & 0x80: break
    audio = d[p:]
    si = blocks[0][1]
    bsize = int.from_bytes(si[0:2], 'big')                  # fixed block size: frame number * block size = sample
    fr = [(o, n * bsize) for o, n in frames(audio, 0)]
    st = b''
    for t in range(0, 220, 10):
        s = t * 44100
        o, smp = max((x for x in fr if x[1] <= s), key=lambda x: x[1])
        st += smp.to_bytes(8, 'big') + o.to_bytes(8, 'big') + bsize.to_bytes(2, 'big')
    meta = [(0, si), (3, st)] if table else [(0, si)]
    if pic:
        jpg = open(f'{OUT}/pic.jpg', 'rb').read()
        body = (3).to_bytes(4, 'big') + (10).to_bytes(4, 'big') + b'image/jpeg' + bytes(4) + \
            (160).to_bytes(4, 'big') * 2 + (24).to_bytes(4, 'big') + bytes(4) + (pic).to_bytes(4, 'big') + \
            (jpg + bytes(pic - len(jpg)))
        meta.insert(1 if pic_first else len(meta), (6, body))
    out = b'fLaC'
    for k, (t, b) in enumerate(meta):
        out += bytes([t | (0x80 if k == len(meta) - 1 else 0)]) + len(b).to_bytes(3, 'big') + b
    return out + audio, len(out), fr


def main():
    cpu = E.Cpu()
    for pic, first, table in ((0, 0, 1), (30_000, 0, 1), (7_900_000, 0, 1), (7_900_000, 1, 1), (0, 0, 0),
                              (7_900_000, 0, 0)):
        data, start, fr = build(pic, first, table)
        sp = E.Split(data, cpu)
        ctx = cpu.alloc(FLAC_CTX); cpu.m.w32(ctx + 0x1c, sp.io)
        rc, _ = cpu.call(FLAC_READ_HEADER, ctx, 0)
        print(f'== FLAC with a {pic}-byte picture {"before" if first else "after"} the SEEKTABLE{"" if table else " (no SEEKTABLE)"}: {len(data)} bytes, frames from {start}; open={E.s32(rc)}, '
              f'ms={cpu.m.r32(ctx + 0x3c)}')
        for t in (0, 30, 100, 150, 194, 212):
            sp.log.clear()
            v, _ = cpu.call(FLAC_SEEK, ctx, 1, t * 1000, 0)
            pos = sp.pos
            k = max((x for x in fr if x[0] + start <= pos), key=lambda x: x[0], default=None)
            at = 'in the metadata' if pos < start else '%.2f s' % (k[1] / 44100) if k and k[0] + start == pos else \
                'between frames, after %.2f s' % (k[1] / 44100)
            print(f'   seek {t:4d} s -> returns {E.s32(v)}, offset {pos}: audio at {at}')


if __name__ == '__main__':
    main()
