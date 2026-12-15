"""List strings in a virtual-address window that no code references (no jal/lui+addiu/load ref in the
xref cache) and that no 32-bit pointer anywhere in the file points to. Candidates for reuse as space.
Usage: free_strings.py <elf> <cache.pkl> <lo> <hi> <minlen>"""
import sys, pickle, re, struct
elf, cache, lo, hi, minlen = sys.argv[1], sys.argv[2], int(sys.argv[3], 16), int(sys.argv[4], 16), int(sys.argv[5])
raw = open(elf, 'rb').read()
refs = pickle.load(open(cache, 'rb'))
base = 0x400000  # first PT_LOAD maps file offset 0 to 0x400000 (rodata lives there)
ptrs = set(struct.unpack_from('<%dI' % (len(raw) // 4), raw[:len(raw) // 4 * 4]))
for m in re.finditer(rb'[\x20-\x7e\n\t]{%d,}\x00' % (minlen - 1), raw[lo - base:hi - base]):
    va = lo + m.start()
    pass
    if va in refs or va in ptrs: continue
    # also make sure nothing points into the middle of it
    inner = any((va + k) in refs or (va + k) in ptrs for k in range(1, len(m.group())))
    if inner: continue
    print(hex(va), len(m.group()), repr(m.group()[:60]))
