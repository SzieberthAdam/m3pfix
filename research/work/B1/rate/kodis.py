"""Disassemble a kernel module (.ko, MIPS LE) with relocation names. Usage: kodis.py file.ko [func...]"""
import sys
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
e = ELFFile(open(sys.argv[1], 'rb'))
st = e.get_section_by_name('.symtab')
syms = list(st.iter_symbols())
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
want = set(sys.argv[2:])
for si, sec in enumerate(e.iter_sections()):
    if not sec.name.startswith(('.text', '.init', '.exit')): continue
    rel = {}
    for rs in e.iter_sections():
        if isinstance(rs, RelocationSection) and rs['sh_info'] == si:
            for r in rs.iter_relocations():
                s = syms[r['r_info_sym']]
                if s.name: nm = s.name
                elif isinstance(s['st_shndx'], int): nm = e.get_section(s['st_shndx']).name
                else: nm = '?'
                rel[r['r_offset']] = nm
    funcs = sorted((s['st_value'], s['st_size'], s.name) for s in syms if s['st_shndx'] == si and s['st_info']['type'] == 'STT_FUNC')
    data = sec.data()
    for a, n, nm in funcs:
        if want and nm not in want: continue
        print('==== %s %s @ %#x (%d)' % (sec.name, nm, a, n))
        for i in md.disasm(data[a:a + n], a):
            print('%5x: %-8s %-30s %s' % (i.address, i.mnemonic, i.op_str, ('; ' + rel[i.address]) if i.address in rel else ''))
