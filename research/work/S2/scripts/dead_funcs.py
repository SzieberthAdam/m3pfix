# usage: dead_funcs.py <elf> <refs.pkl>  -> functions with no jal/j/address/pointer reference
import sys, pickle, struct
from elftools.elf.elffile import ELFFile
path, cache = sys.argv[1], sys.argv[2]
data = open(path, 'rb').read()
f = ELFFile(open(path, 'rb'))
funcs = {}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type'] == 'STT_FUNC' and s['st_value'] and 0x418c90 <= s['st_value'] < 0x9f7980:
        funcs.setdefault(s['st_value'], (s.name, s['st_size']))
refs = pickle.load(open(cache, 'rb'))
# pointer words anywhere in loaded file bytes (both PT_LOADs)
ptrs = set()
for seg in f.iter_segments():
    if seg['p_type'] != 'PT_LOAD': continue
    o, n = seg['p_offset'], seg['p_filesz']
    for i in range(o, o + n - 3, 4):
        ptrs.add(struct.unpack_from('<I', data, i)[0])
# dynamic symbols (exported) count as referenced
dyn = set(s['st_value'] for s in f.get_section_by_name('.dynsym').iter_symbols())
dead = []
for a, (nm, sz) in funcs.items():
    if a in refs or a in ptrs or a in dyn: continue
    dead.append((sz, a, nm))
dead.sort(reverse=True)
tot = sum(d[0] for d in dead)
print('dead funcs:', len(dead), 'bytes:', tot)
for sz, a, nm in dead:
    print('%#x %6d %s' % (a, sz, nm))
