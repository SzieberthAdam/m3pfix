"""List FUNC symbols whose address lies in [lo, hi), sorted by address.

Usage: python -E -P symrange.py <elf> <lo> <hi>
"""
import sys
from elftools.elf.elffile import ELFFile

f = ELFFile(open(sys.argv[1], 'rb'))
lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
out = sorted((s['st_value'], s['st_size'], s.name) for s in f.get_section_by_name('.symtab').iter_symbols()
             if s['st_info']['type'] == 'STT_FUNC' and lo <= s['st_value'] < hi)
for a, n, name in out:
    print(f'{a:#x} {a+n:#x} {n:5d} {name}')
