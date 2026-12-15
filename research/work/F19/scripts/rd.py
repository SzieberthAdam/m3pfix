"""Read words at VAs from the player ELF. Usage: rd.py <elf> <va> <count>"""
import sys, struct
from elftools.elf.elffile import ELFFile
f = open(sys.argv[1], 'rb'); e = ELFFile(f)
va = int(sys.argv[2], 16); n = int(sys.argv[3])
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD' and s['p_vaddr'] <= va < s['p_vaddr'] + s['p_filesz']:
        off = va - s['p_vaddr'] + s['p_offset']; break
f.seek(off); d = f.read(4 * n)
for i in range(n):
    print('%08x: %08x' % (va + 4 * i, struct.unpack_from('<I', d, 4 * i)[0]))
