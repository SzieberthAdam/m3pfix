"""Print the E_CUEFOLDER (F19), E_CUETRACKNO (F20) and E_NODELETE (F21) tables for src/mods.c from their patch.json files.
Run from the repository root."""
import json
BS = chr(92)


def h(s):
    return ''.join(BS + 'x' + s[k:k + 2] for k in range(0, len(s), 2))


for name, var in (('F19', 'E_CUEFOLDER'), ('F20', 'E_CUETRACKNO'), ('F21', 'E_NODELETE')):
    j = json.load(open(f'research/work/{name}/patch.json'))
    print(f'static const ModEdit {var}[] = {{ /* {name}, research/work/{name}/patch.json */')
    for e in j['edits']:
        print(f'    {{{e["file_offset"]}u, {len(e["orig"]) // 2}, "{h(e["orig"])}",\n     "{h(e["new"])}"}}, /* VA {e["va"]} */')
    print('};')
