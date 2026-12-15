"""Print the E_GAPLESS table for src/mods.c: B1 with B1c (cue sheets) merged into it.
B1c replaces two words inside B1's edit A (0xbb6f8, 148 bytes); its other two edits sit on stock bytes.
Run from the repository root."""
import json
BS = chr(92)
def h(b):
    return ''.join(f'{BS}x{x:02x}' for x in b)
b1 = json.load(open('research/work/B1/patch.json'))['edits']
b1c = json.load(open('research/work/B1c/patch.json'))['edits']
words = {int(e['file_offset'], 16): bytes.fromhex(e['new']) for e in b1c if e.get('orig_is') == 'B1'}
print('static const ModEdit E_GAPLESS[] = { /* B1, research/work/B1/patch.json and research/work/B1c/patch.json */')
for e in b1:
    off = int(e['file_offset'], 16); orig = bytes.fromhex(e['orig']); new = bytearray(bytes.fromhex(e['new']))
    merged = False
    for w, nb in words.items():
        if off <= w < off + len(new):
            assert bytes(new[w - off:w - off + 4]) == bytes.fromhex(next(x['orig'] for x in b1c if int(x['file_offset'], 16) == w))
            new[w - off:w - off + 4] = nb
            merged = True
    print(f'    {{{e["file_offset"]}u, {len(orig)}, "{h(orig)}",\n     "{h(new)}"}}, /* VA {e["va"]}{" (with two words of B1c)" if merged else ""} */')
for e in b1c:
    if e.get('orig_is') != 'stock':
        continue
    print(f'    {{{e["file_offset"]}u, {len(e["orig"])//2}, "{h(bytes.fromhex(e["orig"]))}",\n     "{h(bytes.fromhex(e["new"]))}"}}, /* VA {e["va"]}, B1c */')
print('};')
