"""List NUL-started strings (len >= minlen incl. NUL) in [lo,hi) whose every code reference lies in a
function that has no jal/j callers and whose entry address appears nowhere in the file as a 32-bit
value (so it is not a callback either), and that are not themselves pointed to.
Usage: dead_strings.py <elf> <cache.pkl> <lo> <hi> <minlen>"""
import sys, pickle, re, struct, bisect
from elftools.elf.elffile import ELFFile
elf, cache = sys.argv[1], sys.argv[2]
lo, hi, minlen = int(sys.argv[3], 16), int(sys.argv[4], 16), int(sys.argv[5])
raw = open(elf, 'rb').read(); f = ELFFile(open(elf, 'rb'))
refs = pickle.load(open(cache, 'rb'))
funcs = {}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type'] == 'STT_FUNC' and s['st_value']:
        funcs[s['st_value']] = (s.name, s['st_size'])
fa = sorted(funcs)
LOADED = 0x6e0f0c  # end of the loaded image in the file; .symtab etc. after it would give false pointers
ptrs = set(struct.unpack_from('<%dI' % (LOADED // 4), raw))
def owner(a):
    i = bisect.bisect_right(fa, a) - 1
    return fa[i] if i >= 0 else None
def dead(fn):
    return not refs.get(fn) and fn not in ptrs
base = 0x400000
for m in re.finditer(rb'(?<=\x00)[\x20-\x7e\n\t]{%d,}\x00' % (minlen - 1), raw[lo - base:hi - base]):
    va = lo + m.start(); L = len(m.group())
    if any((va + k) in ptrs for k in range(L)): continue
    rs = [r for k in range(L) for r in refs.get(va + k, [])]
    if not rs: continue  # unreferenced in cache: cannot tell (may be a missed ref)
    owners = {owner(at) for at, _ in rs}
    if all(o is not None and dead(o) for o in owners):
        print(hex(va), L, repr(m.group()[:50]), [funcs[o][0] for o in owners])
