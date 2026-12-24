"""Writes F24's E_MARQUEE table (the sites and the caves of research/work/F24/patch.json, without the Now Playing
layout words, which are E_MARQUEE_NP) into src/mods.c, in place of the one there.

Usage (repository root, after gen_f24.py): python -E -P research/work/F24/scripts/mods_c.py
"""
import json, os, re

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
BASE = 0x400000
NP = {0x5935c4, 0x5935cc, 0x5939a4, 0x58aae0, 0x58aae4}
FILES = {0x69eaf8}
# caves that an earlier form used further than the current code: the edit covers the whole old range (the rest is
# written with the factory bytes, so a write over that form leaves nothing of it)
OLD_LEN = {0x464adc: 388}   # the seventh form's f24_bar
STOCK = os.path.join(REPO, 'firmware', 'rootfs', 'out', 'usr', 'project', 'bin', 'player')


def cstr(b, indent='     '):
    lines = []
    for i in range(0, len(b), 32):
        lines.append(indent + '"' + ''.join('\\x%02x' % c for c in b[i:i + 32]) + '"')
    return '\n'.join(lines)


def main():
    j = json.load(open(os.path.join(REPO, 'research', 'work', 'F24', 'patch.json')))
    stock = open(STOCK, 'rb').read()
    p = os.path.join(REPO, 'src', 'mods.c')
    t = open(p, encoding='utf-8').read()
    for name, keep in (('E_MARQUEE', lambda va: va not in NP and va not in FILES), ('E_MARQUEE_FILES', lambda va: va in FILES)):
        out = [f'static const ModEdit {name}[] = {{']
        for e in j['edits']:
            va = int(e['va'], 16)
            if not keep(va): continue
            new, orig = bytes.fromhex(e['new']), bytes.fromhex(e['orig'])
            if len(new) < OLD_LEN.get(va, 0):
                tail = stock[va - BASE + len(new):va - BASE + OLD_LEN[va]]
                new, orig = new + tail, orig + tail
            out.append(f'    {{{va - BASE:#x}u, {len(new)},')
            out.append(cstr(orig) + ',')
            out.append(cstr(new) + f'}}, /* VA {va:#x}: {e["note"][:150].replace("*/", "* /")} */')
        out.append('};')
        t, n = re.subn(r'static const ModEdit ' + name + r'\[\] = \{.*?\n\};', lambda m: '\n'.join(out), t, count=1, flags=re.S)
        assert n == 1, name
        print(name + ':', len(out) // 3, 'edits')
    open(p, 'w', encoding='utf-8', newline='\n').write(t)


if __name__ == '__main__':
    main()
