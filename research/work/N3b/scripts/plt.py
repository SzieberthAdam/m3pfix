"""Resolve MIPS non-PIC PLT stub addresses to symbol names. Usage: plt.py <elf> [0xaddr ...]"""
import sys
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb'))
plt = e.get_section_by_name('.plt'); rel = e.get_section_by_name('.rel.plt')
dsym = e.get_section(rel['sh_link'])
gotplt = e.get_section_by_name('.got.plt')
# MIPS PLT: header 32 bytes, then 16-byte entries in .rel.plt order
out = {}
for i, r in enumerate(rel.iter_relocations()):
    out[plt['sh_addr'] + 32 + 16 * i] = dsym.get_symbol(r['r_info_sym']).name
want = [int(a, 16) for a in sys.argv[2:]]
for a in (want or sorted(out)):
    print(hex(a), out.get(a, '?'))
