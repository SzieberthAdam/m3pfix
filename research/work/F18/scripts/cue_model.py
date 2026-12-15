"""F18 reference model: how the FW1.1.1 player turns a cue sheet into entries, stock and with F18.

Usage: python -E -P cue_model.py [<sheets dir>]      (default research/work/F18/sheets)
Prints the entry table of every test sheet in research/work/F18/sheets, stock and F18, for the fake card in CARD.
gen_cue_files.py imports this module and checks the instruction-level emulation of the patched player against it.

Rules modelled (research/investigations/F18.md):
- Parser (new_cue_parse): a track's file is the FILE line in force at its last INDEX line, so INDEX 01 decides
  ("Append Gaps To Previous Track": INDEX 00 in the previous FILE, INDEX 01 00:00:00 in the next one).
  Stock takes only the first FILE line (START_DEAL); F18 takes every FILE line.
  PREGAP and INDEX 00 never move a start: start = INDEX 01, as stock.
  Time: mm:ss:ff -> (mm*60 + ss)*1000 + ff*10 ms (stock get_time_from_date reads frames as centiseconds).
- Resolution (get_audio_path_by_cue_path, F18 find): <cue dir>/<FILE name>, '\\' -> '/'; the directory of the
  file is read once: an entry equal to the name with ASCII case ignored wins, otherwise the same base name with any
  audio extension of the player (POSTFIXS, best in F18_ORDER); the path then carries the name as it is on the card,
  so the plain-file removal (strstr, SQL '=') matches it.
  Stock: the first FILE only, as written (case-insensitively), no other extension.
- A sheet is accepted only if every FILE resolves and its first file is not already covered by an earlier sheet
  of the same handle_cue call (F18); otherwise it is rejected and its audio files stay plain files.
- Entry duration: up to the next entry's INDEX 01 when that entry is in the same file, else to the end of the
  entry's own file (stock: always the next entry's INDEX 01, the last one to the end of the first file).
"""
import os, sys

POSTFIXS = ['mp3', 'wav', 'flac', 'm4a', 'aac', 'aif', 'aiff', 'ape', 'ogg', 'wma', 'dsf', 'dff', 'dts']
# F18 search order (indices into POSTFIXS): lossless first, then DSD, then lossy
F18_ORDER = [2, 1, 7, 6, 5, 3, 10, 11, 9, 8, 0, 4, 12]

# fake card: directory -> {file name: length in ms (av_get_info dwDuration)}
CARD = {
    '/mnt/sd_0/T/Single': {'Single WAV File.flac': 900000},
    '/mnt/sd_0/T/Noncompliant': {'01. One.flac': 240000, '02. Two.flac': 300000, '03. Three.flac': 200000},
    '/mnt/sd_0/T/Corrected': {'01. One.flac': 180000, '02. Two.flac': 241450, '03. Three.flac': 197000},
    '/mnt/sd_0/T/LeftOut': {'01. One.flac': 180000, '02. Two.flac': 240000, '03. three.FLAC': 200000},
    '/mnt/sd_0/T/HTOA': {'01. One.flac': 301000, '02. Two.flac': 250000},
    '/mnt/sd_0/T/Gazel': {'01. gelirsin sen.FLAC': 210000, '02. Gönül Yolu.flac': 220000},
    '/mnt/sd_0/T/Missing': {'01. One.flac': 100000},
    '/mnt/sd_0/T/Dup': {'Dup.flac': 400000},
}
# (directory, sheet file) in the order handle_cue gets them (one call, as the library scan does)
SHEETS = [
    ('/mnt/sd_0/T/Single', 'Single WAV File.cue'),
    ('/mnt/sd_0/T/Noncompliant', 'Multiple WAV Files With Gaps (Noncompliant).cue'),
    ('/mnt/sd_0/T/Corrected', 'Multiple WAV Files With Corrected Gaps.cue'),
    ('/mnt/sd_0/T/LeftOut', 'Multiple WAV Files With Left Out Gaps.cue'),
    ('/mnt/sd_0/T/HTOA', 'Multiple WAV Files With Gaps (Noncompliant) HTOA.cue'),
    ('/mnt/sd_0/T/Gazel', 'Gazel UTF-8.cue'),
    ('/mnt/sd_0/T/Missing', 'Missing File.cue'),
    ('/mnt/sd_0/T/Dup', 'Dup.cue'),
    ('/mnt/sd_0/T/Dup', 'Dup_flac.cue'),
]


def ascii_fold(s):
    return ''.join(c.lower() if 'A' <= c <= 'Z' else c for c in s)


def lookup(path, card=CARD):
    """Case-insensitive (ASCII only, as exFAT namecase=0 showed on the device) lookup: actual path or None."""
    d, _, name = path.rpartition('/')
    for dd, files in card.items():
        if ascii_fold(dd) == ascii_fold(d):
            for f in files:
                if ascii_fold(f) == ascii_fold(name):
                    return dd + '/' + f
    return None


def length(path, card=CARD):
    p = lookup(path, card)
    d, _, n = p.rpartition('/')
    return card[d][n]


def cue_time(s):
    parts = [int(x) for x in s.split(':')]
    if len(parts) == 3:
        mm, ss, ff = parts
        return (mm * 60 + ss) * 1000 + ff * 10
    mm, ss = parts
    return (mm * 60 + ss) * 1000


def parse(text, f18):
    """Track list as the parser leaves it: dicts with track, title, file (name as written), idx01."""
    tracks, cur_file, started = [], None, False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('﻿'):
            line = line[1:]
        tok = line.split(None, 1)
        if not tok:
            continue
        kw = tok[0]
        if kw == 'FILE' and (f18 or not started):
            rest = tok[1]
            name = rest[1:rest.index('"', 1)] if rest.startswith('"') else rest.split()[0]
            cur_file, started = name, True
        elif kw == 'TRACK' and started:
            tracks.append({'track': int(tok[1].split()[0]), 'title': None, 'file': None, 'idx01': None})
        elif kw == 'TITLE' and tracks:
            v = tok[1]
            tracks[-1]['title'] = v[1:v.index('"', 1)] if v.startswith('"') else v
        elif kw == 'INDEX' and tracks:
            n, t = tok[1].split()
            tracks[-1]['file'] = cur_file
            if n == '01':
                tracks[-1]['idx01'] = t
    return tracks


def listdir(d, card=CARD):
    for dd, files in card.items():
        if dd == d:
            return list(files)
    return None


def resolve(cue_dir, name, f18, card=CARD):
    """Stock: <cue dir>/<name> as written if it opens.  F18: one readdir of the file's directory; an entry equal
    to the name (ASCII case ignored) wins, else <stem>.<ext> with ext in POSTFIXS, best by F18_ORDER; the path
    gets the name as it is on the card."""
    path = cue_dir + '/' + (name.replace('\\', '/') if f18 else name)
    if not f18:
        return path if lookup(path, card) else None
    d, _, base = path.rpartition('/')
    files = listdir(d, card)
    if files is None:
        return None
    dot = base.rfind('.')
    stem = len(base) - (len(base) - dot) if dot >= 0 and len(base) - dot <= 5 else len(base)
    best, rank = None, 99
    for f in files:
        if ascii_fold(f) == ascii_fold(base):
            best = f; break
        if ascii_fold(f[:stem]) == ascii_fold(base[:stem]) and f[stem:stem + 1] == '.':
            ext = ascii_fold(f[stem + 1:])
            for k, i in enumerate(F18_ORDER):
                if ext == POSTFIXS[i] and k < rank:
                    best, rank = f, k
    return d + '/' + best if best else None


def handle(sheets, f18, sheets_dir, card=CARD):
    """One handle_cue call: (entries, covered files, rejected sheets)."""
    entries, covered, rejected = [], [], []
    for d, sheet in sheets:
        text = open(os.path.join(sheets_dir, sheet), encoding='utf-8-sig', errors='surrogateescape').read()
        tr = parse(text, f18)
        if not tr:
            rejected.append(sheet); continue
        paths = []
        ok = True
        for i, t in enumerate(tr):
            if i and t['file'] == tr[i - 1]['file']:
                paths.append(paths[-1]); continue
            if i and not f18:
                paths.append(paths[0]); continue
            p = resolve(d, t['file'], f18, card)
            if p is None or (f18 and i == 0 and p in covered):
                ok = False; break
            paths.append(p)
        if not ok:
            rejected.append(sheet); continue
        for i, t in enumerate(tr):
            start = cue_time(t['idx01'])
            if i + 1 < len(tr) and (not f18 or paths[i + 1] == paths[i]):
                dur = cue_time(tr[i + 1]['idx01']) - start
            else:
                dur = length(paths[i] if f18 else paths[0], card) - start
            entries.append((sheet, t['track'], t['title'], paths[i], start, dur))
        for i, p in enumerate(paths):
            if i == 0 or p != paths[i - 1]:
                covered.append(p)
            if not f18:
                break
    return entries, covered, rejected


def show(entries, covered, rejected):
    for sheet, n, title, path, start, dur in entries:
        print(f'  {sheet[:44]:44} {n:2d} {title or "":16.16} {path.rsplit("/", 1)[1]:26.26} start {start:7d} dur {dur:7d}')
    print('  covered (not listed as plain files):', [p.rsplit('/', 1)[1] for p in covered])
    print('  rejected (files stay plain):', rejected)


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sheets_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, 'sheets')
    for f18 in (False, True):
        print('== F18' if f18 else '== stock FW1.1.1')
        show(*handle(SHEETS, f18, sheets_dir))


if __name__ == '__main__':
    main()
