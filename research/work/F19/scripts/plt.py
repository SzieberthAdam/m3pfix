"""Map MIPS non-PIC PLT stubs of the player to symbol names via .got.plt and .rel.plt.
Usage: plt.py <elf> <va>..."""
import sys, struct
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb'))
plt = e.get_section_by_name('.plt'); gotplt = e.get_section_by_name('.got.plt'); rel = e.get_section_by_name('.rel.plt')
dsym = e.get_section(rel['sh_link'])
slot2name = {r['r_offset']: dsym.get_symbol(r['r_info_sym']).name for r in rel.iter_relocations()}
d = plt.data(); base = plt['sh_addr']
# each stub: lui t7,%hi(slot); lw t9,%lo(slot)(t7); jr t9; addiu t8,t7,%lo(slot)
for a in sys.argv[2:]:
    va = int(a, 16); o = va - base
    w0, w1 = struct.unpack_from('<II', d, o)
    hi = w0 & 0xffff; lo = w1 & 0xffff
    slot = ((hi << 16) + (lo - 0x10000 if lo & 0x8000 else lo)) & 0xffffffff
    print(a, hex(w0), hex(w1), hex(slot), slot2name.get(slot))
