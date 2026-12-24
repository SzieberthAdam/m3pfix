"""Writes F30's E_SCREENOFF table (research/work/F30/patch.json) into src/mods.c, in place of the one there.

Usage (repository root, after gen_f30.py): python -E -P research/work/F30/scripts/mods_c.py
"""
import json, os, re

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
BASE = 0x400000


def cstr(b, indent='     '):
    return '\n'.join(indent + '"' + ''.join('\\x%02x' % c for c in b[i:i + 32]) + '"' for i in range(0, len(b), 32))


def main():
    j = json.load(open(os.path.join(REPO, 'research', 'work', 'F30', 'patch.json')))
    p = os.path.join(REPO, 'src', 'mods.c')
    t = open(p, encoding='utf-8').read()
    out = ['static const ModEdit E_SCREENOFF[] = {']
    for e in j['edits']:
        va = int(e['va'], 16)
        new, orig = bytes.fromhex(e['new']), bytes.fromhex(e['orig'])
        out.append(f'    {{{va - BASE:#x}u, {len(new)},')
        out.append(cstr(orig) + ',')
        out.append(cstr(new) + f'}}, /* VA {va:#x}: {e["note"][:150].replace("*/", "* /")} */')
    out.append('};')
    t, n = re.subn(r'static const ModEdit E_SCREENOFF\[\] = \{.*?\n\};', lambda m: '\n'.join(out), t, count=1, flags=re.S)
    assert n == 1
    open(p, 'w', encoding='utf-8', newline='\n').write(t)
    print('E_SCREENOFF:', len(j['edits']), 'edits')


if __name__ == '__main__':
    main()
