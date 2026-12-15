"""Print the C ModEdit tables for src/mods.c from the round-2 patch.json files."""
import json, sys
BS = chr(92)
def h(s):
    return ''.join(BS + 'x' + s[k:k+2] for k in range(0, len(s), 2))
# B5 is not a fixed table: mods.c writes its three touch limits (touch_write).
for name, i in [('N2', 'ADB_MS'), ('N3', 'UML_SAVE'), ('B2', 'LOCKSCREEN')]:
    j = json.load(open(f'research/work/{name}/patch.json'))
    print(f'static const ModEdit E_{i}[] = {{ /* {name}, research/work/{name}/patch.json */')
    for e in j['edits']:
        print(f'    {{{e["file_offset"]}u, {len(e["orig"])//2}, "{h(e["orig"])}", "{h(e["new"])}"}}, /* VA {e["va"]} */')
    print('};')
