"""Collect the texts of m3pfix's window (T("...") and N_("...") in src/*.c) and bring the language files
resources/lang/m3pfix-lang-<code>.txt in step with them (format: src/i18n.h).

    python research/tools/dev/i18n_catalog.py          update the files: new texts get an empty 'tr', texts no
                                                       longer in the source are dropped, translations are kept
    python research/tools/dev/i18n_catalog.py --check  change nothing; list what is missing or wrong, exit 1 if any

Each entry is preceded by a '#' line with the places it comes from (file:line), for the translator."""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
SRC = os.path.join(ROOT, 'src')
LANG = os.path.join(ROOT, 'resources', 'lang')
CODES = ['zh_CN', 'zh_TW', 'ja', 'ko', 'fr', 'de', 'es', 'th', 'ru', 'it', 'hu',
         'sq', 'be', 'bg', 'ca', 'hr', 'cs', 'da', 'nl', 'et', 'fi', 'gl', 'el', 'is', 'id', 'lv', 'lt', 'mk', 'nb', 'pl', 'pt', 'ro', 'sr', 'sk', 'sl', 'sv', 'tr', 'uk']
NAMES = {'zh_CN': 'Chinese (Simplified)', 'zh_TW': 'Chinese (Traditional)', 'ja': 'Japanese', 'ko': 'Korean',
         'fr': 'French', 'de': 'German', 'es': 'Spanish', 'th': 'Thai', 'ru': 'Russian', 'it': 'Italian',
         'hu': 'Hungarian', 'sq': 'Albanian', 'be': 'Belarusian', 'bg': 'Bulgarian', 'ca': 'Catalan', 'hr': 'Croatian', 'cs': 'Czech', 'da': 'Danish', 'nl': 'Dutch', 'et': 'Estonian', 'fi': 'Finnish', 'gl': 'Galician', 'el': 'Greek', 'is': 'Icelandic', 'id': 'Indonesian', 'lv': 'Latvian', 'lt': 'Lithuanian', 'mk': 'Macedonian', 'nb': 'Norwegian', 'pl': 'Polish', 'pt': 'Portuguese', 'ro': 'Romanian', 'sr': 'Serbian', 'sk': 'Slovak', 'sl': 'Slovenian', 'sv': 'Swedish', 'tr': 'Turkish', 'uk': 'Ukrainian'}

LIT = r'"(?:[^"\\\n]|\\.)*"'
MARK = re.compile(r'\b(?:T|N_)\(\s*(' + LIT + r'(?:\s*' + LIT + r')*)\s*\)')
FORMAT = re.compile(r'%[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z)?[diouxXcsfeEgGp%]')


def c_string(seq):
    """the value of adjacent C string literals"""
    out = []
    for m in re.finditer(LIT, seq):
        s = m.group(0)[1:-1]
        i = 0
        while i < len(s):
            c = s[i]
            if c == '\\':
                n = s[i + 1]
                if n == 'n': out.append('\n'); i += 2
                elif n in '"\\\'': out.append(n); i += 2
                elif n == 'x':
                    h = re.match(r'[0-9a-fA-F]+', s[i + 2:]).group(0)
                    out.append(chr(int(h, 16))); i += 2 + len(h)
                else: raise ValueError(f'escape \\{n} in {seq}')
            else:
                out.append(c); i += 1
    return ''.join(out)


def collect():
    texts = {}
    for name in sorted(os.listdir(SRC)):
        if not name.endswith('.c'): continue
        src = open(os.path.join(SRC, name), encoding='utf-8').read()
        for m in MARK.finditer(src):
            line = src.count('\n', 0, m.start()) + 1
            texts.setdefault(c_string(m.group(1)), []).append(f'{name}:{line}')
    return texts


def esc(s):
    return s.replace('\\', '\\\\').replace('\n', '\\n')


def unesc(s):
    return re.sub(r'\\(n|\\)', lambda m: '\n' if m.group(1) == 'n' else '\\', s)


def read(path):
    pairs = {}
    if not os.path.exists(path): return pairs
    en = None
    for raw in open(path, encoding='utf-8-sig').read().split('\n'):
        line = raw.rstrip('\r')
        if line.startswith('en ') or line == 'en':
            en = unesc(line[3:]); pairs[en] = ''
        elif line.startswith('tr ') or line == 'tr':
            pairs[en] = unesc(line[3:])
    return pairs


def formats(s):
    return FORMAT.findall(s)


def main():
    check = '--check' in sys.argv
    texts = collect()
    bad = 0
    os.makedirs(LANG, exist_ok=True)
    for code in CODES:
        path = os.path.join(LANG, f'm3pfix-lang-{code}.txt')
        old = read(path)
        missing = [t for t in texts if not old.get(t)]
        wrong = [t for t in texts if old.get(t) and formats(old[t]) != formats(t)]
        gone = [t for t in old if t not in texts]
        print(f'{code}: {len(texts)} texts, {len(texts) - len(missing)} translated, {len(missing)} missing, '
              f'{len(wrong)} with other format specifiers, {len(gone)} no longer used')
        for t in wrong: print(f'  format: {t[:70]!r}')
        if check:
            bad += len(missing) + len(wrong)
            continue
        out = [f'# m3pfix window texts: {NAMES[code]} ({code}). Format: src/i18n.h; updated by '
               'research/tools/dev/i18n_catalog.py.',
               '# "en" is the English text (do not change it), "tr" its translation; \\n is a line break.',
               '# Keep every %s, %d, %02d, ... in the same order; keep m3pfix, M3 Pro, ADB, FW1.1.1 and file names.', '']
        for t, where in texts.items():
            out += ['# ' + ', '.join(where[:4]), 'en ' + esc(t), 'tr ' + esc(old.get(t, '')), '']
        open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
