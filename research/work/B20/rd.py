# read 32-bit words at a VA from the player ELF: rd.py <elf> <va> <n>
import sys, struct
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb'))
va = int(sys.argv[2], 16); n = int(sys.argv[3])
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD' and s['p_vaddr'] <= va < s['p_vaddr'] + s['p_filesz']:
        d = s.data()[va - s['p_vaddr']:va - s['p_vaddr'] + 4 * n]
        for i in range(n):
            print('%d: 0x%08x' % (i, struct.unpack_from('<I', d, 4 * i)[0]))
