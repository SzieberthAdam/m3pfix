"""Apply every given patch.json onto the stock player and check for overlaps.
usage: check_all.py <stock player> <out file> <patch.json>..."""
import sys, json, hashlib
stock, out, specs = sys.argv[1], sys.argv[2], sys.argv[3:]
data = bytearray(open(stock, 'rb').read())
ranges = [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
mine = []
for p in specs:
    j = json.load(open(p))
    for e in j['edits']:
        off = int(e['file_offset'], 16); o = bytes.fromhex(e['orig']); n = bytes.fromhex(e['new'])
        assert len(o) == len(n), p
        if data[off:off+len(o)] != o:
            print(f'ORIG MISMATCH {p} {e["file_offset"]}')
        mine.append((off, off + len(o), f'{j.get("id", p)} {e["va"]}'))
        data[off:off+len(n)] = n
allr = sorted(ranges + mine)
bad = 0
for i, a in enumerate(allr):
    for b in allr[i+1:]:
        if b[0] < a[1]:
            print(f'OVERLAP: {a[2]} [{a[0]:#x},{a[1]:#x}) vs {b[2]} [{b[0]:#x},{b[1]:#x})'); bad += 1
open(out, 'wb').write(data)
print(f'{len(mine)} edits from {len(specs)} patches, {bad} overlaps; md5 {hashlib.md5(data).hexdigest()}')
