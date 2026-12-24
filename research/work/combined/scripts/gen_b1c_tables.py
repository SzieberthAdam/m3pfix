"""Print the E_GAPLESS table for src/mods.c from research/work/B1/patch.json, which lists the whole Gapless switch
(B1 with its cue-sheet part B1c) as m3pfix writes it (research/work/B1/scripts/gen_gapless.py).
Run from the repository root."""
import json
BS = chr(92)
def h(b):
    return ''.join(f'{BS}x{x:02x}' for x in b)
spec = json.load(open('research/work/B1/patch.json'))
print('static const ModEdit E_GAPLESS[] = { /* B1 with B1c, research/work/B1/patch.json (research/work/B1/scripts/gen_gapless.py) */')
for e in spec['edits']:
    orig, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
    assert len(orig) == len(new)
    cue = ', cue part' if e['note'].startswith('cue part') else ''
    print(f'    {{{e["file_offset"]}u, {len(orig)}, "{h(orig)}",\n     "{h(new)}"}}, /* VA {e["va"]}{cue} */')
print('};')
