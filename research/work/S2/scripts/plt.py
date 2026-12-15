# usage: plt.py <elf> name...  -> PLT stub address per imported function (MIPS .plt: 32-byte header, 16-byte entries in .rel.plt order)
import sys
from elftools.elf.elffile import ELFFile
f = ELFFile(open(sys.argv[1], 'rb'))
plt = f.get_section_by_name('.plt')['sh_addr']
rel = f.get_section_by_name('.rel.plt'); ds = f.get_section_by_name('.dynsym')
for i, r in enumerate(rel.iter_relocations()):
    n = ds.get_symbol(r['r_info_sym']).name
    if n in sys.argv[2:]: print(n, hex(plt + 32 + 16 * i))
