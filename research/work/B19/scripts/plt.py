"""PLT stub address -> library function name for the stock player (.plt entry k uses .got.plt slot k+2, .rel.plt entry k)."""
from elftools.elf.elffile import ELFFile

def plt_names(path):
    f = ELFFile(open(path, 'rb'))
    plt = f.get_section_by_name('.plt')
    rel = f.get_section_by_name('.rel.plt')
    syms = f.get_section_by_name(rel['sh_link'] and f.get_section(rel['sh_link']).name)
    gotplt = f.get_section_by_name('.got.plt')['sh_addr']
    data = plt.data()
    import struct
    slot2sym = {}
    for r in rel.iter_relocations():
        slot2sym[r['r_offset']] = syms.get_symbol(r['r_info_sym']).name
    out = {}
    # every PLT entry is 4 words: lui t7, %hi(slot); lw t9, %lo(slot)(t7); jr t9; addiu t8, t7, %lo(slot)
    for off in range(0, len(data) - 12, 4):
        w0, w1 = struct.unpack('<II', data[off:off + 8])
        if w0 >> 16 == 0x3c0f and w1 >> 16 == 0x8df9:
            lo = w1 & 0xffff; lo = lo - 0x10000 if lo & 0x8000 else lo
            slot = ((w0 & 0xffff) << 16) + lo
            if slot in slot2sym: out[plt['sh_addr'] + off] = slot2sym[slot]
    return out

if __name__ == '__main__':
    import sys
    m = plt_names(sys.argv[1])
    for a in sys.argv[2:]: print(a, m.get(int(a, 16)))
