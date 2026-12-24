"""Find albums on the player's card whose tracks run into each other (they need gapless playback).

Usage (from the repo root, player connected with ADB):
    python -E -P research/tools/dev/gapless_scan.py <card folder> <work folder> <ffmpeg.exe> [<earlier report>]
Albums that an earlier report measured completely are skipped.

Only the parts of each file that decoding the start and the end needs are read from the player: the head and
the tail, and for MP4/M4A also the `moov` box wherever it is.  They are written into a sparse local copy of the
same size (the rest stays zero), and ffmpeg measures the level of the last and the first 0.3 s.  A join between
two consecutive tracks of a folder (by file name) "runs on" when both sides are louder than -45 dBFS.
The local copies are deleted after each track.  The report (album, join, levels) goes to stdout as TSV; it holds
the owner's folder names, so keep it out of git.
"""
import os
import re
import struct
import subprocess
import sys

CHUNK = 768 * 1024
EXT = ('.mp3', '.m4a', '.mp4', '.aac')
THRESH = -45.0


def sh(cmd):
    """Text output of a command on the player."""
    return subprocess.run(['adb', 'shell', cmd], capture_output=True).stdout


TMP_DEV, TMP_PC = '/tmp/m3pfix_gscan.bin', None


def fetch(cmd):
    """Binary output of a command: written to RAM (/tmp) on the player and pulled, because the player's adbd
    has no exec-out and `adb shell` turns LF into CRLF."""
    sh(f'{cmd} > {TMP_DEV}; echo done')   # a command that ends with the redirect alone is cut short by adbd
    subprocess.run(['adb', 'pull', TMP_DEV, TMP_PC], capture_output=True)
    sh(f'rm -f {TMP_DEV}')
    with open(TMP_PC, 'rb') as f:
        return f.read()


def q(path):
    return "'" + path.replace("'", "'\\''") + "'"


def read(path, off, n):
    """n bytes of a file on the player from off (busybox dd in 4 KB blocks; the extra bytes are cut off)."""
    a = off - off % 4096
    blocks = (off + n - a + 4095) // 4096
    data = fetch(f'dd if={q(path)} bs=4096 skip={a // 4096} count={blocks} 2>/dev/null')
    return data[off - a:off - a + n]


def regions(path, size):
    """(offset, length) ranges to copy."""
    out = [(0, min(size, CHUNK))]
    head = read(path, 0, 10)
    if head[:3] == b'ID3' and len(head) == 10:                   # skip a (possibly huge) ID3v2 tag
        tag = 10 + (head[6] << 21 | head[7] << 14 | head[8] << 7 | head[9])
        out.append((tag - tag % 4096, min(size, CHUNK)))
    if path.lower().endswith(('.m4a', '.mp4')):                  # the moov box, wherever it is
        off = 0
        while off + 8 <= size:
            h = read(path, off, 16)
            if len(h) < 8:
                break
            n, kind = struct.unpack('>I4s', h[:8])
            if n == 1 and len(h) >= 16:
                n = struct.unpack('>Q', h[8:16])[0]
            if n < 8:
                break
            if kind == b'moov':
                out.append((off, n))
            off += n
    out.append((max(0, size - CHUNK), CHUNK))
    return out


def level(local, start, ffmpeg):
    """Mean volume (dBFS) of 0.3 s at the start (start=True) or the end of the file.
    The end is measured by decoding the file and reversing it, so no seek into the zeroed middle is needed;
    an MP3 is decoded from its tail alone (MP3 frames resynchronise), an MP4 from the sparse copy."""
    if start:
        args = ['-i', local, '-af', 'atrim=start=0.05:end=0.35,volumedetect']
    else:
        src = local
        if local.endswith('.mp3'):
            src = local + '.tail.mp3'
            with open(local, 'rb') as f, open(src, 'wb') as t:
                f.seek(max(0, os.path.getsize(local) - CHUNK))
                t.write(f.read())
        args = ['-i', src, '-af', 'areverse,atrim=start=0.05:end=0.35,volumedetect']
    r = subprocess.run([ffmpeg, '-v', 'info', *args, '-f', 'null', '-'],
                       capture_output=True, text=True, errors='replace')
    if not start and local.endswith('.mp3'):
        os.remove(local + '.tail.mp3')
    m = re.search(r'mean_volume: (-?[\d.]+) dB', r.stderr)
    return float(m.group(1)) if m else None


def main():
    root, work, ffmpeg = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(work, exist_ok=True)
    global TMP_PC
    TMP_PC = os.path.join(work, 'part.bin')
    listing = sh(f'cd {q(root)} && find . -type f -exec ls -li {{}} \\;').decode('utf-8', 'replace')
    files = {}
    for line in re.sub(r'\x1b\[[0-9;]*m', '', listing).splitlines():   # ls colours its names
        m = re.match(r'(\d+)\s+\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s+\S+\s+\d+\s+[\d:]+\s+(\./.*)$', line.strip())
        if m and m.group(3).lower().endswith(EXT):
            files[m.group(3)[2:]] = (int(m.group(2)), int(m.group(1)))
    done = set()
    if len(sys.argv) > 4:
        rows = [l.rstrip('\n').split('\t') for l in open(sys.argv[4], encoding='utf-8')][1:]
        bad = {r[0] for r in rows if 'None' in r[2:4]}
        done = {r[0] for r in rows} - bad
    albums = {}
    for p in sorted(files):
        if os.path.dirname(p) in done:
            continue
        albums.setdefault(os.path.dirname(p), []).append(p)
    print('album\tjoin\tend_db\tstart_db\truns_on', flush=True)
    local = os.path.join(work, 'track')
    for album, tracks in albums.items():
        if len(tracks) < 2:
            continue
        lv = []
        for p in tracks:
            size, inode = files[p]
            ext = os.path.splitext(p)[1].lower()
            # Windows hands adb non-ASCII arguments in the ANSI code page, so the file is reached through an
            # ASCII-named link in RAM, found by its inode
            full = '/tmp/m3pfix_gscan' + ext
            sh(f'rm -f {full}; ln -s "$(find {q(root)} -xdev -inum {inode} | head -n 1)" {full}')
            dst = local + ext
            with open(dst, 'wb') as f:
                f.truncate(size)
                for off, n in regions(full, size):
                    data = read(full, off, n)
                    f.seek(off)
                    f.write(data)
            lv.append((level(dst, True, ffmpeg), level(dst, False, ffmpeg)))
            os.remove(dst)
            sh(f'rm -f {full}')
        for i in range(len(tracks) - 1):
            end, start = lv[i][1], lv[i + 1][0]
            on = end is not None and start is not None and end > THRESH and start > THRESH
            print(f'{album}\t{i + 1}->{i + 2}\t{end}\t{start}\t{int(on)}', flush=True)


if __name__ == '__main__':
    main()
