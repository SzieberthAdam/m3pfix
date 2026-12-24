"""Make the synthetic test files for lossy_check.py with ffmpeg (no music): a continuous signal (sine + pink noise)
split at an odd sample into two tracks, encoded in several MP3 and AAC/M4A variants.

Usage: python -E -P make_lossy_tests.py <ffmpeg.exe> <out folder>
"""
import os, subprocess, sys

ff, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
def run(*a):
    subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-y'] + list(a), check=True, cwd=out)
SPLIT = 100003
for rate, ch, tag in ((44100, 2, ''), (22050, 1, 'm22'), (48000, 2, 's48')):
    lay = 'stereo' if ch == 2 else 'mono'
    run('-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate={rate}:duration=6',
        '-f', 'lavfi', '-i', f'anoisesrc=color=pink:sample_rate={rate}:duration=6:amplitude=0.2:seed=7',
        '-filter_complex', f'[0][1]amix=inputs=2:normalize=0,aformat=sample_fmts=s16:channel_layouts={lay}', f'src{tag}.wav')
    run('-i', f'src{tag}.wav', '-af', f'atrim=end_sample={SPLIT}', f'a{tag}.wav')
    run('-i', f'src{tag}.wav', '-af', f'atrim=start_sample={SPLIT},asetpts=N/SR/TB', f'b{tag}.wav')
    for x in 'ab':
        run('-i', f'{x}{tag}.wav', '-c:a', 'libmp3lame', '-b:a', '128k' if ch == 2 else '64k', f'{x}{tag}_cbr.mp3')
        run('-i', f'{x}{tag}.wav', '-c:a', 'libmp3lame', '-q:a', '2', f'{x}{tag}_vbr.mp3')
        run('-i', f'{x}{tag}.wav', '-c:a', 'libmp3lame', '-b:a', '128k', '-write_xing', '0', f'{x}{tag}_noxing.mp3')
        run('-i', f'{x}{tag}.wav', '-c:a', 'aac', '-b:a', '128k', f'{x}{tag}_aac.m4a')
        run('-i', f'{x}{tag}.wav', '-c:a', 'aac', '-b:a', '128k', f'{x}{tag}_adts.aac')
print('made test files in', out)
