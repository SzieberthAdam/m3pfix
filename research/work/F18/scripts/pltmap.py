"""Map PLT stub addresses of the player to libc symbol names (.rel.plt order: PLT0 is 32 bytes, then 16 bytes an entry).

Usage: python -E -P pltmap.py <elf> [0xaddr ...]   (no address: print all)
"""
import sys
from elftools.elf.elffile import ELFFile


def plt_map(path):
    f = ELFFile(open(path, 'rb'))
    plt = f.get_section_by_name('.plt')['sh_addr']
    rel = f.get_section_by_name('.rel.plt')
    syms = f.get_section_by_name('.dynsym')
    return {plt + 32 + 16 * i: syms.get_symbol(r['r_info_sym']).name for i, r in enumerate(rel.iter_relocations())}


if __name__ == '__main__':
    m = plt_map(sys.argv[1])
    want = [int(a, 16) for a in sys.argv[2:]]
    for a in want or sorted(m):
        print(hex(a), m.get(a, '?'))
