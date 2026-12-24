"""GOT slot -> symbol name for the stock player (MIPS: global GOT entries follow .dynsym from DT_MIPS_GOTSYM)."""
import struct
from elftools.elf.elffile import ELFFile

def got_names(path):
    f = ELFFile(open(path, 'rb'))
    dyn = f.get_section_by_name('.dynamic')
    t = {tag.entry.d_tag: tag.entry.d_val for tag in dyn.iter_tags()}
    pltgot, local, gotsym = t['DT_PLTGOT'], t['DT_MIPS_LOCAL_GOTNO'], t['DT_MIPS_GOTSYM']
    syms = list(f.get_section_by_name('.dynsym').iter_symbols())
    out = {}
    for i, s in enumerate(syms[gotsym:]):
        out[pltgot + 4 * (local + i)] = (s.name, s['st_value'])
    return pltgot, out

if __name__ == '__main__':
    import sys
    base, names = got_names(sys.argv[1])
    gp = base + 0x7ff0
    for off in sys.argv[2:]:
        a = gp + int(off, 0)
        print(off, hex(a), names.get(a))
