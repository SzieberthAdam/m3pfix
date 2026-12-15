"""cus.py <symbol-elf> : list compile units with low_pc."""
import sys
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb')); d = e.get_dwarf_info()
for cu in d.iter_CUs():
    t = cu.get_top_DIE(); a = t.attributes
    lo = a.get('DW_AT_low_pc'); n = a.get('DW_AT_name')
    print(hex(lo.value) if lo else '-', n.value.decode() if n else '?')
