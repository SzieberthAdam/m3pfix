"""Check the player's menu texts that m3pfix adds (resources/m3pfix-player-<code>.txt, one per language of the Language
page's list) against the player's own language files in firmware/rootfs/out/usr/project/res/language:

- every module of the English folder is there, and every key any language's file has for it (a key missing from the
  current language's file may crash the player), no key extra or twice;
- every value keeps the printf specifiers of the English value, in order, and has no ASCII double quote (the player's
  "key":"value" lines have no escape for it);
- every character is in the player's font (Microsoft YaHei, /usr/share/minigui/res/font/msyh.ttf; needs fontTools),
  so nothing shows as an empty box;
- the language-name lines of sysset are FiiO's own (m3pfix rewrites them for the list it writes).

    python research/tools/dev/check_player_lang.py [<code> ...]      all files when no code is given; exit 1 on a problem
"""
import glob, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
LANG = os.path.join(ROOT, 'firmware', 'rootfs', 'out', 'usr', 'project', 'res', 'language')
FONT = os.path.join(ROOT, 'firmware', 'rootfs', 'out', 'usr', 'share', 'minigui', 'res', 'font', 'msyh.ttf')
RES = os.path.join(ROOT, 'resources')
LINE = re.compile(r'^"((?:[^"\\]|\\.)*)":"(.*)"$')
SPEC = re.compile(r'%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]')
NAME_KEYS = ['zh_CN', 'zh_TW', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'es', 'th', 'it']


def parse_file(path):
    out = {}
    for line in open(path, encoding='utf-8', errors='replace').read().splitlines():
        m = LINE.match(line.strip())
        if m: out[m.group(1)] = m.group(2)
    return out


def bundle(path):
    mods, cur, bad = {}, None, []
    for n, line in enumerate(open(path, encoding='utf-8').read().split('\n'), 1):
        if line.startswith('#') or not line: continue
        if line.startswith('== '):
            cur = line[3:].strip(); mods[cur] = []
            continue
        m = LINE.match(line)
        if not m or cur is None: bad.append(f'line {n}: not "key":"value": {line[:60]!r}'); continue
        mods[cur].append((m.group(1), m.group(2)))
    return mods, bad


def check(path, en_files, cmap):
    code = re.match(r'm3pfix-player-(.+)\.txt$', os.path.basename(path)).group(1)
    mods, problems = bundle(path)
    for mod in sorted(en_files):
        if mod not in mods: problems.append(f'{mod}: missing'); continue
        keys = [k for k, _ in mods[mod]]
        have = dict(mods[mod])
        en = en_files[mod]
        need = set(en)
        for lang in os.listdir(LANG):
            p = os.path.join(LANG, lang, mod)
            if os.path.exists(p): need |= set(parse_file(p))
        need.discard('Set it as your Wallpaper?:')   # a malformed line of the English pic_tips (no closing quote)
        problems += [f'{mod}: key {k!r} missing' for k in sorted(need - set(keys))]
        problems += [f'{mod}: key {k!r} not in the player\'s files' for k in sorted(set(keys) - need)]
        problems += [f'{mod}: key {k!r} twice' for k in sorted(set(k for k in keys if keys.count(k) > 1))]
        for k, v in have.items():
            ref = en.get(k)
            if ref is not None and SPEC.findall(ref) != SPEC.findall(v):
                problems.append(f'{mod}: {k!r}: specifiers {SPEC.findall(v)} instead of {SPEC.findall(ref)}')
            if '"' in v: problems.append(f'{mod}: {k!r}: an ASCII double quote in the value')
            if not v.strip(): problems.append(f'{mod}: {k!r}: empty')
            if cmap is not None:
                miss = sorted(set(c for c in v.replace('\\n', '') if ord(c) >= 32 and ord(c) not in cmap))
                if miss: problems.append(f'{mod}: {k!r}: not in the player\'s font: {"".join(miss)}')
        if mod == 'sysset':
            for k in NAME_KEYS:
                if have.get(k) != en.get(k): problems.append(f'sysset: {k!r} must stay {en.get(k)!r} (FiiO\'s name)')
    problems += [f'{m}: not a module of the player' for m in set(mods) - set(en_files)]
    n = sum(len(v) for v in mods.values())
    print(f'{code}: {len(mods)} modules, {n} texts: ' + ('ok' if not problems else f'{len(problems)} problems'))
    for p in problems[:40]: print('   ', p)
    return not problems


def main():
    if not os.path.isdir(LANG):
        print('no firmware copy in firmware/ (see README.md, "Building"): nothing checked'); return 0
    en_files = {m: parse_file(os.path.join(LANG, 'en', m)) for m in os.listdir(os.path.join(LANG, 'en'))}
    try:
        from fontTools.ttLib import TTFont
        cmap = TTFont(FONT, lazy=True).getBestCmap()
    except Exception as e:
        print(f'(font not checked: {e})'); cmap = None
    codes = sys.argv[1:]
    paths = [os.path.join(RES, f'm3pfix-player-{c}.txt') for c in codes] if codes else \
        sorted(glob.glob(os.path.join(RES, 'm3pfix-player-*.txt')))
    ok = True
    for p in paths:
        if not os.path.exists(p): print(f'{p}: missing'); ok = False; continue
        ok &= check(p, en_files, cmap)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
