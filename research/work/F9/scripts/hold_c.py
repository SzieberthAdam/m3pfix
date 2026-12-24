"""Writes the slider hold's E_HOLD table (research/work/F9/hold.json) into src/mods.c, in place of the one there.

Usage (repository root, after gen_hold.py): python -E -P research/work/F9/scripts/hold_c.py
"""
import json, os, re

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
BASE = 0x400000


def cstr(b, indent='     '):
    return '\n'.join(indent + '"' + ''.join('\\x%02x' % c for c in b[i:i + 32]) + '"' for i in range(0, len(b), 32))


def main():
    j = json.load(open(os.path.join(REPO, 'research', 'work', 'F9', 'hold.json')))
    p = os.path.join(REPO, 'src', 'mods.c')
    t = open(p, encoding='utf-8').read()
    out = ['static const ModEdit E_HOLD[] = {']
    for e in j['edits']:
        va = int(e['va'], 16)
        new, orig = bytes.fromhex(e['new']), bytes.fromhex(e['orig'])
        out.append(f'    {{{va - BASE:#x}u, {len(new)},')
        out.append(cstr(orig) + ',')
        out.append(cstr(new) + f'}}, /* VA {va:#x}: {e["note"][:150].replace("*/", "* /")} */')
    out.append('};')
    t, n = re.subn(r'static const ModEdit E_HOLD\[\] = \{.*?\n\};', lambda m: '\n'.join(out), t, count=1, flags=re.S)
    assert n == 1
    t, n = re.subn(r'#define HOLD_TICKS_OFF 0x[0-9a-f]+u', f'#define HOLD_TICKS_OFF {int(j["ticks_file_offset"], 16):#x}u', t)
    assert n == 1
    open(p, 'w', encoding='utf-8', newline='\n').write(t)
    print('E_HOLD:', len(j['edits']), 'edits')


if __name__ == '__main__':
    main()
