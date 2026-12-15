"""Run the F19 and F21 emulations on a combined player: stock + the given patch.json files.
Usage: python -E -P emulate_combined.py <stock player> <patch.json>...   (F19 and F21 must be among them)"""
import hashlib, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
sys.path.insert(0, here)
import gen_cue_folder as g
import gen_no_delete as f21

stock = open(sys.argv[1], 'rb').read()
img = bytearray(stock)
for p in sys.argv[2:]:
    for e in json.load(open(p))['edits']:
        o = int(e['file_offset'], 16); n = bytes.fromhex(e['new'])
        assert img[o:o + len(n)] == bytes.fromhex(e['orig']), (p, e['va'])
        img[o:o + len(n)] = n
img = bytes(img)
print('combined:', ' '.join(os.path.relpath(p) for p in sys.argv[2:]), 'md5', hashlib.md5(img).hexdigest())
labels = {}
cave, lab = g.gen_cave(); labels.update(lab)
cave2, lab2 = g.gen_cave2(labels); labels.update(lab2)
cave3, lab3 = g.gen_cave3(labels); labels.update(lab3)
spec = json.load(open(os.path.join(here, '..', '..', 'F19', 'patch.json')))
assert all(int(spec['functions'][k], 16) == labels[k] for k in spec['functions'])
g.emulate_all(stock, img, labels)
g.emulate_mark_locate(stock, img, labels, tag='[combined] ')
f21.emulate(stock, img, tag='[combined] ')
print('combined image: F19 (listing, sheet pages, play lists, mark mode and locate) and F21 emulations pass')
