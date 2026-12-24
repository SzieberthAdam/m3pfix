"""B21: how many output frames after a seek are wrong (stock decoder), over many landing frames of one file.

Usage: python -E -P b21_survey.py <stock player> <file.mp3> <ref_f32.raw> <first frame> <step> <count>
A frame counts as wrong when it differs from the float reference by more than 8 (16-bit steps) anywhere.
"""
import io, os, sys, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from b21_decode import frames
from b21_seek import seek_decode, report

player, mp3, ref = sys.argv[1:4]
first, step, count = (int(x) for x in sys.argv[4:7])
data = open(mp3, 'rb').read(); fr = frames(data)
R = np.fromfile(ref, dtype='<f4').reshape(-1, 2)
hist = {}
for k in range(count):
    land = first + k * step
    y, _ = seek_decode(player, data, fr, land, 9)
    rows, _ = report(y, R, land, log=lambda *a: None, nfr=7)
    bad = [r[0] for r in rows if r[1] > 8]
    last = max(bad) + 1 if bad else 0
    hist[last] = hist.get(last, 0) + 1
    print(f'land {land} ({land * 1152 / 44100:.2f} s): wrong frames {bad}, worst error {max(r[1] for r in rows)}, '
          f'max step in wrong frames {max([r[4] for r in rows if r[0] in bad] or [0])}', flush=True)
print('frames to mute after the seek -> landings:', dict(sorted(hist.items())))
