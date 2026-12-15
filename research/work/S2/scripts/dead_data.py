# usage: dead_data.py <elf> <refs.pkl> -> .data/.bss OBJECT symbols with no code reference and no stored pointer into them
import sys, pickle, struct
from elftools.elf.elffile import ELFFile
path, cache = sys.argv[1], sys.argv[2]
data = open(path, 'rb').read()
f = ELFFile(open(path, 'rb'))
refs = pickle.load(open(cache, 'rb'))
rk = sorted(refs)
import bisect
ptrs = []
for seg in f.iter_segments():
    if seg['p_type'] != 'PT_LOAD': continue
    o, n = seg['p_offset'], seg['p_filesz']
    ptrs += [struct.unpack_from('<I', data, i)[0] for i in range(o, o + n - 3, 4)]
ptrs.sort()
secs = {s.name: (s['sh_addr'], s['sh_addr'] + s['sh_size']) for s in f.iter_sections()}
out = []
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type'] != 'STT_OBJECT': continue
    a, n = s['st_value'], s['st_size']
    sec = [k for k, (lo, hi) in secs.items() if k in ('.data', '.bss', '.sbss', '.sdata') and lo <= a < hi]
    if not sec or n < 16: continue
    i = bisect.bisect_left(rk, a); j = bisect.bisect_left(rk, a + n)
    p = bisect.bisect_left(ptrs, a); q = bisect.bisect_left(ptrs, a + n)
    if i == j and p == q: out.append((n, a, sec[0], s.name))
out.sort(reverse=True)
for n, a, sec, nm in out[:40]: print('%#x %6d %-6s %s' % (a, n, sec, nm))
