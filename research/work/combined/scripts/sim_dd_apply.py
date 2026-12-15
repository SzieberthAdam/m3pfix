"""Simulate m3pfix's region write (pp_apply): diff stock vs wanted, merge ranges closer than 16 bytes,
write both blobs, run the same dd lines (GNU dd from Git Bash) on a copy, and check the md5s both ways.
usage: sim_dd_apply.py <stock player> <wanted player> <work dir>"""
import hashlib, os, subprocess, sys

stock_p, want_p, wd = sys.argv[1:4]
a = open(stock_p, 'rb').read()
b = open(want_p, 'rb').read()
regions = []
for i in range(len(a)):
    if a[i] == b[i]:
        continue
    if regions and i - (regions[-1][0] + regions[-1][1]) < 16:
        regions[-1][1] = i + 1 - regions[-1][0]
    else:
        regions.append([i, 1])
nb = b''.join(b[o:o + n] for o, n in regions)
ob = b''.join(a[o:o + n] for o, n in regions)
os.makedirs(wd, exist_ok=True)
for name, data in (('new.bin', nb), ('old.bin', ob), ('f.bin', a)):
    open(os.path.join(wd, name), 'wb').write(data)


def run(blob):
    pos = 0
    for o, n in regions:
        subprocess.run(['dd', f'if={blob}', 'of=f.bin', 'bs=1', f'skip={pos}', f'seek={o}', f'count={n}',
                        'conv=notrunc'], cwd=wd, check=True, capture_output=True)
        pos += n


md5 = lambda p: hashlib.md5(open(os.path.join(wd, p), 'rb').read()).hexdigest()
run('new.bin')
print(f'{len(regions)} regions, {len(nb)} bytes; after write {md5("f.bin")} (want {hashlib.md5(b).hexdigest()})')
run('old.bin')
print(f'after restore {md5("f.bin")} (stock {hashlib.md5(a).hexdigest()})')
