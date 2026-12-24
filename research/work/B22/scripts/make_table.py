"""Markdown table of research/work/B22/tmp/measure.txt (b22_emu.py's measurement) for B22.md.
Usage: make_table.py <measure.txt>"""
import re, sys
NS = 2.9e-9                         # seconds per instruction on the device (calibration in B22.md)
order = ['1000 baseline', '1000 baseline hq', '1000 progressive', '1500 baseline', '1500 baseline hq',
         '1500 progressive', '1500 progressive hq', '2000 baseline', '2000 progressive hq', '2800 baseline',
         '2800 progressive']
rows = {}
for ln in open(sys.argv[1], encoding='utf-8'):
    m = re.match(r'(.+?)\s+([\d.]+) MB -> +(\d+): stock (ok|fails)\s+([\d.]+) M instr, B22 (ok|fails)\s+([\d.]+) M instr', ln)
    if not m: continue
    name, mb, t, s_ok, s, b_ok, b = m.groups()
    rows.setdefault(name.strip(), {'mb': float(mb)})[int(t)] = (s_ok, float(s), b_ok, float(b))
print('| Picture | File | 314 px: stock → B22 (M instructions) | 68 px: stock → B22 | Both, modelled device time: stock → B22 |')
print('| --- | --- | --- | --- | --- |')
for name in order:
    if name not in rows: continue
    r = rows[name]
    side, kind = name.split()[0], ' '.join(name.split()[1:])
    kind = kind.replace(' hq', ', fine grain')
    pic = f'{side} × {side} {kind}'
    if r[314][0] == 'fails':
        print(f'| {pic} | {r["mb"]:.2f} MB | fails at once (both) | fails at once (both) | fails (memory), both |')
        continue
    s3, b3, s6, b6 = r[314][1], r[314][3], r[68][1], r[68][3]
    print(f'| {pic} | {r["mb"]:.2f} MB | {s3:.0f} → {b3:.0f} ({s3 / b3:.1f}×) | {s6:.0f} → {b6:.0f} ({s6 / b6:.1f}×) | '
          f'{(s3 + s6) * 1e6 * NS:.1f} s → {(b3 + b6) * 1e6 * NS:.1f} s |')
