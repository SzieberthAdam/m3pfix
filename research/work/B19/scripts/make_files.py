"""B19: synthetic MP3 test files (made-up content only) in research/work/B19/tmp/.

Audio from ffmpeg (CBR 128 kbps with and without the Info frame, VBR with a Xing TOC), the ID3v2.3 tag built
here with an APIC frame holding a JPEG of the wanted size (a noise picture from ffmpeg, padded by a COMMENT segment
inside the JPEG so it stays a valid JPEG), and a 128-byte ID3v1 tag at the end, like the owner's file.
Usage (repository root): python -E -P research/work/B19/scripts/make_files.py
"""
import os
import subprocess

FF = 'C:/bin/ffmpeg.exe'
OUT = 'research/work/B19/tmp'
DUR = 217.04


def ff(*a):
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', *a], check=True)


def audio():
    # a tone whose loudness and noise change every 10 s, so a VBR encode has a non-linear TOC
    src = ('aevalsrc=exprs=\'(0.3+0.25*sin(2*PI*t/37))*sin(2*PI*(220+110*floor(mod(t,40)/10))*t)'
           '+if(lt(mod(t,20),10),0.2*(random(0)-0.5),0)\':s=44100:c=stereo:d=%s' % DUR)
    for name, args in (('cbr_info', ['-b:a', '128k']), ('cbr_noxing', ['-b:a', '128k', '-write_xing', '0']),
                       ('vbr_xing', ['-q:a', '2'])):
        p = f'{OUT}/{name}.raw.mp3'
        if not os.path.exists(p):
            ff('-f', 'lavfi', '-i', src, '-c:a', 'libmp3lame', *args, '-id3v2_version', '0',
               '-write_id3v1', '0', '-map_metadata', '-1', p)


def jpeg(size):
    p = f'{OUT}/pic.jpg'
    if not os.path.exists(p):
        ff('-f', 'lavfi', '-i', 'nullsrc=s=160x160,geq=random(1)*255:128:128', '-frames:v', '1', '-q:v', '2', p)
    j = open(p, 'rb').read()
    pad = size - len(j)
    out = bytearray(j[:2])                                  # SOI, then COM segments of filler, then the rest
    while pad > 0:
        n = min(pad - 4, 65533) if pad > 4 else 0
        if n <= 0: break
        out += b'\xff\xfe' + (n + 2).to_bytes(2, 'big') + bytes((k * 7) & 0x7f for k in range(n))
        pad -= n + 4
    out += j[2:]
    return bytes(out)


def syncsafe(n): return bytes([n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127])


def id3v23(pic_size):
    frames = b''
    def fr(fid, body): return fid + len(body).to_bytes(4, 'big') + b'\0\0' + body
    frames += fr(b'TIT2', b'\0Test tone')
    frames += fr(b'TPE1', b'\0Nobody')
    if pic_size:
        frames += fr(b'APIC', b'\0image/jpeg\0\x03\0' + jpeg(pic_size))
    frames += bytes(2048)                                   # padding
    return b'ID3\x03\0\0' + syncsafe(len(frames)) + frames


def vbri(raw):
    """A CBR stream with a Fraunhofer VBRI frame put in front (version 1, 100 entries of 2 bytes, scale 1)."""
    br = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
    fr, p = [], 0
    while p + 4 <= len(raw) and raw[p] == 0xff:
        n = 144000 * br[raw[p + 2] >> 4] // 44100 + (raw[p + 2] >> 1 & 1); fr.append(n); p += n
    n = len(fr); per = -(-n // 100)
    ent = [sum(fr[k * per:(k + 1) * per]) for k in range(100)]
    hdr = bytes([raw[0], raw[1], raw[2] & ~2, raw[3]])
    body = bytearray(417 - 4)
    v = (b'VBRI' + (1).to_bytes(2, 'big') + (0).to_bytes(2, 'big') + (75).to_bytes(2, 'big') +
         (417 + p).to_bytes(4, 'big') + n.to_bytes(4, 'big') + (100).to_bytes(2, 'big') + (1).to_bytes(2, 'big') +
         (2).to_bytes(2, 'big') + per.to_bytes(2, 'big') + b''.join(e.to_bytes(2, 'big') for e in ent))
    body[32:32 + len(v)] = v
    return hdr + bytes(body) + raw[:p]


def main():
    os.makedirs(OUT, exist_ok=True)
    audio()
    if not os.path.exists(f'{OUT}/vbri.raw.mp3'):
        open(f'{OUT}/vbri.raw.mp3', 'wb').write(vbri(open(f'{OUT}/cbr_noxing.raw.mp3', 'rb').read()))
    v1 = b'TAG' + b'Test tone'.ljust(30, b'\0') + bytes(125 - 30)
    for name in ('cbr_info', 'cbr_noxing', 'vbr_xing', 'vbri'):
        a = open(f'{OUT}/{name}.raw.mp3', 'rb').read()
        for tag, pic in (('notag', None), ('small', 30_000), ('mid', 600_000), ('big', 7_935_851 - 2400 + 291)):
            t = id3v23(pic) if pic is not None else b''
            open(f'{OUT}/{name}_{tag}.mp3', 'wb').write(t + a + v1)
            print(name, tag, len(t), len(a))


if __name__ == '__main__':
    main()
