"""Resolve MIPS PLT stub addresses of the player to symbol names (B22 reading aid). Usage: plt.py <elf> [0xaddr ...]"""
import sys
from elftools.elf.elffile import ELFFile
f = ELFFile(open(sys.argv[1], 'rb'))
plt = f.get_section_by_name('.plt'); rel = f.get_section_by_name('.rel.plt')
dsym = f.get_section(rel['sh_link'])
gotplt = f.get_section_by_name('.got.plt')
m = {}
for i, r in enumerate(rel.iter_relocations()):
    name = dsym.get_symbol(r['r_info_sym']).name
    m[plt['sh_addr'] + 32 + 16 * i] = name
want = [int(a, 16) for a in sys.argv[2:]]
for a in (want or sorted(m)):
    print(hex(a), m.get(a, '?'))
