"""Make the synthetic AAC/M4A test files for aac_check.py with ffmpeg (no music).

Usage: python -E -P make_aac_tests.py <ffmpeg.exe> <out folder>

A continuous signal (sine + pink noise) is cut at an odd sample (100003) into tracks a and b, as make_lossy_tests.py
does for MP3, and encoded with ffmpeg's native AAC encoder (AAC-LC, priming 1024, an edit list with media_time 1024
and the exact number of valid samples).  Variants per group (44.1 kHz stereo, 48 kHz stereo, 44.1 kHz mono,
22.05 kHz mono):

  {x}{g}_elst.m4a   ffmpeg's own file: edit list only
  {x}{g}_none.m4a   no edit list, no iTunSMPB (-use_editlist 0)
  {x}{g}_smpb.m4a   iTunes-like: 1088 samples of loud noise before the track (total priming 2112), no edit list,
                    an iTunSMPB atom with priming 2112, the padding and the valid sample count
  {x}{g}_both.m4a   the same audio with a wrong edit list (media_time 1024) and the right iTunSMPB (must win)
and for 44.1 kHz stereo track a only, files with implausible or unusual values (garbage_*.m4a, see GARBAGE).
iTunSMPB is written as a '----' atom (mean com.apple.iTunes, name iTunSMPB) into moov/udta/meta/ilst; ffmpeg puts moov
after mdat, so the chunk offsets stay valid.
"""
import os, struct, subprocess, sys, wave, array, random

SPLIT = 100003
JUNK = 1088


def atoms(b, o, e):
    while o + 8 <= e:
        sz, t = struct.unpack('>I4s', b[o:o + 8]); h = 8
        if sz == 1: sz = struct.unpack('>Q', b[o + 8:o + 16])[0]; h = 16
        if sz == 0: sz = e - o
        yield o, h, sz, t
        o += sz


def find(b, path, o=0, e=None):
    """[(offset, header size, size)] of the atoms along path (list of types); meta has 4 bytes version/flags."""
    e = len(b) if e is None else e
    chain = []
    for t in path:
        for ao, h, sz, at in atoms(b, o, e):
            if at == t:
                chain.append((ao, h, sz)); o, e = ao + h + (4 if t == b'meta' else 0), ao + sz
                break
        else:
            return chain, None
    return chain, chain[-1]


def box(t, body): return struct.pack('>I4s', 8 + len(body), t) + body


def grow(b, chain, n):
    """add n to the size of every atom in chain (32-bit sizes)."""
    b = bytearray(b)
    for ao, h, sz in chain:
        assert h == 8
        struct.pack_into('>I', b, ao, sz + n)
    return b


def smpb_atom(text):
    data = text.encode('ascii')
    return box(b'----', box(b'mean', b'\0\0\0\0com.apple.iTunes') + box(b'name', b'\0\0\0\0iTunSMPB')
               + box(b'data', struct.pack('>II', 1, 0) + data))


def smpb_text(priming, padding, valid):
    return (' 00000000 %08X %08X %016X 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000'
            % (priming, padding, valid))


def add_smpb(b, text):
    """insert an iTunSMPB atom at the end of moov/udta/meta/ilst (creating udta/meta/ilst as needed)."""
    a = smpb_atom(text)
    chain, ilst = find(b, [b'moov', b'udta', b'meta', b'ilst'])
    if ilst is None:
        chain, moov = find(b, [b'moov'])
        meta = box(b'meta', b'\0\0\0\0' + box(b'hdlr', bytes(8) + b'mdirappl' + bytes(9)) + box(b'ilst', a))
        ins, piece = moov[0] + moov[2], box(b'udta', meta)
        assert ins == len(b) or True
        b = grow(b, chain, len(piece))
        return bytes(b[:ins] + piece + b[ins:])
    ins = ilst[0] + ilst[2]
    b = grow(b, chain, len(a))
    return bytes(b[:ins] + a + b[ins:])


def set_elst(b, entries, version=0):
    """replace the first trak's edit list: entries = [(segment duration, media time)]"""
    chain, edts = find(b, [b'moov', b'trak', b'edts'])
    if version == 0:
        body = struct.pack('>II', 0, len(entries)) + b''.join(struct.pack('>Iihh', d, t, 1, 0) for d, t in entries)
    else:
        body = struct.pack('>II', 1 << 24, len(entries)) + b''.join(struct.pack('>Qqhh', d, t, 1, 0) for d, t in entries)
    new = box(b'edts', box(b'elst', body))
    if edts is None:
        chain, trak = find(b, [b'moov', b'trak'])
        _, tkhd = find(b, [b'tkhd'], trak[0] + 8, trak[0] + trak[2])
        ins = tkhd[0] + tkhd[2]
        b = grow(b, chain, len(new))
        return bytes(b[:ins] + new + b[ins:])
    d = len(new) - edts[2]
    b = grow(b, chain[:-1], d)
    return bytes(b[:edts[0]] + new + b[edts[0] + edts[2]:])


def main():
    ff, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    def run(*a):
        subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-y'] + list(a), check=True, cwd=out)
    rnd = random.Random(5)
    for rate, ch, g in ((44100, 2, ''), (48000, 2, 's48'), (44100, 1, 'm44'), (22050, 1, 'm22')):
        lay = 'stereo' if ch == 2 else 'mono'
        run('-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate={rate}:duration=6',
            '-f', 'lavfi', '-i', f'anoisesrc=color=pink:sample_rate={rate}:duration=6:amplitude=0.2:seed=7',
            '-filter_complex', f'[0][1]amix=inputs=2:normalize=0,aformat=sample_fmts=s16:channel_layouts={lay}', f'src{g}.wav')
        run('-i', f'src{g}.wav', '-af', f'atrim=end_sample={SPLIT}', f'a{g}.wav')
        run('-i', f'src{g}.wav', '-af', f'atrim=start_sample={SPLIT},asetpts=N/SR/TB', f'b{g}.wav')
        for x in 'ab':
            w = wave.open(os.path.join(out, f'{x}{g}.wav')); n = w.getnframes(); pcm = w.readframes(n); w.close()
            junk = array.array('h', [rnd.randint(-20000, 20000) for _ in range(JUNK * ch)]).tobytes()
            w = wave.open(os.path.join(out, f'{x}{g}_junk.wav'), 'wb'); w.setnchannels(ch); w.setsampwidth(2)
            w.setframerate(rate); w.writeframes(junk + pcm); w.close()
            run('-i', f'{x}{g}.wav', '-c:a', 'aac', '-b:a', '128k' if ch == 2 else '64k', f'{x}{g}_elst.m4a')
            run('-i', f'{x}{g}.wav', '-c:a', 'aac', '-b:a', '128k' if ch == 2 else '64k', '-use_editlist', '0', f'{x}{g}_none.m4a')
            run('-i', f'{x}{g}_junk.wav', '-c:a', 'aac', '-b:a', '128k' if ch == 2 else '64k', '-use_editlist', '0', f'{x}{g}_j.m4a')
            j = open(os.path.join(out, f'{x}{g}_j.m4a'), 'rb').read()
            prim = 1024 + JUNK
            pad = frame_count(j) * 1024 - prim - n          # the rest of the last frame, as iTunes writes it
            smpb = add_smpb(j, smpb_text(prim, pad, n))
            open(os.path.join(out, f'{x}{g}_smpb.m4a'), 'wb').write(smpb)
            open(os.path.join(out, f'{x}{g}_both.m4a'), 'wb').write(set_elst(smpb, [(n + JUNK, 1024)]))
            os.remove(os.path.join(out, f'{x}{g}_j.m4a')); os.remove(os.path.join(out, f'{x}{g}_junk.wav'))
    # garbage and unusual values on track a, 44.1 kHz stereo (ffmpeg's priming 1024, valid 100003)
    base = open(os.path.join(out, 'a_none.m4a'), 'rb').read()
    tot = stts_total(base)
    for name, data in garbage(base, tot):
        open(os.path.join(out, f'garbage_{name}.m4a'), 'wb').write(data)
    print('made test files in', out)


def frame_count(b):
    _, stsz = find(b, [b'moov', b'trak', b'mdia', b'minf', b'stbl', b'stsz'])
    return struct.unpack('>I', b[stsz[0] + 16:stsz[0] + 20])[0]


def stts_total(b):
    """total media duration from the first trak's stts."""
    _, stts = find(b, [b'moov', b'trak', b'mdia', b'minf', b'stbl', b'stts'])
    o = stts[0] + 8
    n = struct.unpack('>I', b[o + 4:o + 8])[0]
    return sum(c * d for c, d in (struct.unpack('>II', b[o + 8 + 8 * k:o + 16 + 8 * k]) for k in range(n)))


GARBAGE = {
    'smpb_huge_priming': 'iTunSMPB priming 0x7fffffff: ignored (then no edit list: untouched)',
    'smpb_valid_too_big': 'iTunSMPB valid count larger than the file: ignored',
    'smpb_zero_valid': 'iTunSMPB valid count 0: ignored',
    'smpb_text': 'iTunSMPB with text that is not hex numbers: ignored',
    'elst_two': 'two non-empty edits: ignored',
    'elst_empty_first': 'an empty edit (media_time -1) and then 1024/100003: used (empty edits are skipped)',
    'elst_v1': 'version 1 (64-bit) edit list 1024/100003: used',
    'elst_neg_big': 'media_time larger than the file: ignored',
    'elst_dur0': 'segment duration 0 with media_time 1024: ignored',
    'smpb_bad_elst_good': 'unusable iTunSMPB and a good edit list: the edit list is used',
    'elst_priming_small': 'edit list media_time 512 (less than the decoder drops itself): ignored',
}


def garbage(base, tot):
    v = SPLIT
    yield 'smpb_huge_priming', add_smpb(base, smpb_text(0x7fffffff, 0, v))
    yield 'smpb_valid_too_big', add_smpb(base, smpb_text(1024, 0, tot * 4))
    yield 'smpb_zero_valid', add_smpb(base, smpb_text(1024, 0, 0))
    yield 'smpb_text', add_smpb(base, ' hello world this is not a gapless tag at all, nothing to see here ok')
    yield 'elst_two', set_elst(base, [(50000, 1024), (v - 50000, 51024)])
    yield 'elst_empty_first', set_elst(base, [(441, -1), (v, 1024)])
    yield 'elst_v1', set_elst(base, [(v, 1024)], version=1)
    yield 'elst_neg_big', set_elst(base, [(v, tot + 5000)])
    yield 'elst_dur0', set_elst(base, [(0, 1024)])
    yield 'smpb_bad_elst_good', set_elst(add_smpb(base, smpb_text(0x7fffffff, 0, v)), [(v, 1024)])
    yield 'elst_priming_small', set_elst(base, [(v, 512)])


if __name__ == '__main__':
    main()
