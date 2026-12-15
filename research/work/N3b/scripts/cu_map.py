"""Annotate xrefs.py output lines with the DWARF source file of the calling function (by address).
Usage: python -E -P cu_map.py <funcs_cu.txt> <xrefs output>"""
import bisect, re, sys
rows = []
for l in open(sys.argv[1]):
    a, n, c = l.split(None, 2)
    rows.append((int(a, 16), n, c.strip().replace('/hdd/hdd3/FiiO/work/J3/MusicApp/', '')))
rows.sort(); keys = [r[0] for r in rows]
for l in open(sys.argv[2]):
    m = re.match(r'\s+([0-9a-f]+) ', l)
    if not m: print(l.rstrip()); continue
    i = bisect.bisect_right(keys, int(m.group(1), 16)) - 1
    print(f'{l.rstrip():50} [{rows[i][2]}]')
