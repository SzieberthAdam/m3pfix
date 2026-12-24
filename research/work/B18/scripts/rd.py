# read words at VAs of the player (ELF segments mapped); usage: rd.py <elf> <va> <count>
import sys, struct
from elftools.elf.elffile import ELFFile
f = open(sys.argv[1], 'rb'); e = ELFFile(f)
def off(va):
    for s in e.iter_segments():
        if s['p_type'] == 'PT_LOAD' and s['p_vaddr'] <= va < s['p_vaddr'] + s['p_filesz']:
            return va - s['p_vaddr'] + s['p_offset']
va = int(sys.argv[2], 16)
for i in range(int(sys.argv[3])):
    o = off(va + 4*i); f.seek(o)
    print(hex(va+4*i), hex(o), hex(struct.unpack('<I', f.read(4))[0]))
