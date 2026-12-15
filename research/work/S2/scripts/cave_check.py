# usage: cave_check.py <elf> <refs.pkl> lo:hi ...   (VA ranges, hi exclusive)
# Reports any branch/jump target, lui/addiu or load/store address, or stored 32-bit word
# that points into each range from outside it, and the range's segment flags.
import sys, pickle, struct
from capstone import *
from elftools.elf.elffile import ELFFile
path, cache = sys.argv[1], sys.argv[2]
rng = [tuple(int(x, 16) for x in a.split(':')) for a in sys.argv[3:]]
data = open(path, 'rb').read()
f = ELFFile(open(path, 'rb'))
refs = pickle.load(open(cache, 'rb'))
hits = {r: [] for r in rng}
def inr(v):
    return [r for r in rng if r[0] <= v < r[1]]
for v, lst in refs.items():
    for r in inr(v):
        for at, k in lst:
            if not (r[0] <= at < r[1]): hits[r].append(('xref', at, k, v))
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
for sec in ('.init', '.text', '.MIPS.stubs', '.fini', '.plt'):
    t = f.get_section_by_name(sec)
    for addr, size, mn, op in md.disasm_lite(t.data(), t['sh_addr']):
        if mn.startswith('b') or mn in ('j', 'jal'):
            last = op.split(', ')[-1]
            try: v = int(last, 0)
            except ValueError: continue
            for r in inr(v):
                if not (r[0] <= addr < r[1]): hits[r].append(('branch', addr, mn, v))
for seg in f.iter_segments():
    if seg['p_type'] != 'PT_LOAD': continue
    o, n, va = seg['p_offset'], seg['p_filesz'], seg['p_vaddr']
    for i in range(o, o + n - 3, 4):
        v = struct.unpack_from('<I', data, i)[0]
        for r in inr(v):
            at = va + i - o
            if not (r[0] <= at < r[1]): hits[r].append(('word', at, '', v))
for r in rng:
    seg = [s for s in f.iter_segments() if s['p_type'] == 'PT_LOAD' and s['p_vaddr'] <= r[0] and r[1] <= s['p_vaddr'] + ((s['p_memsz'] + 0xfff) & ~0xfff)]
    fl = seg[0]['p_flags'] if seg else None
    print('range %#x..%#x (%d bytes) segment flags %s: %d hits' % (r[0], r[1], r[1] - r[0], fl, len(hits[r])))
    for h in hits[r][:10]: print('   %s at %#x %s -> %#x' % h)
