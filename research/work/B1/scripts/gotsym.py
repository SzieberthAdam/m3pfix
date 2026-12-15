"""Resolve MIPS GOT slots ($gp-relative loads in the PIC av_* code) to dynamic symbol names.
usage: gotsym.py <elf> <gp> <off> [<off> ...]   (gp and off in hex/dec, off may be negative)"""
import sys
from elftools.elf.elffile import ELFFile

f = open(sys.argv[1], 'rb'); elf = ELFFile(f)
dyn = elf.get_section_by_name('.dynamic')
tags = {t.entry.d_tag: t.entry.d_val for t in dyn.iter_tags()}
gotsym = tags['DT_MIPS_GOTSYM']; local = tags['DT_MIPS_LOCAL_GOTNO']; pltgot = tags['DT_PLTGOT']
dynsym = elf.get_section_by_name('.dynsym')
got = elf.get_section_by_name('.got')
gp = int(sys.argv[2], 0)
for o in sys.argv[3:]:
    slot = (gp + int(o, 0)) & 0xffffffff
    idx = (slot - pltgot) // 4
    word = int.from_bytes(got.data()[slot - got['sh_addr']:slot - got['sh_addr'] + 4], 'little')
    name = dynsym.get_symbol(gotsym + idx - local).name if idx >= local else '(local)'
    print(f'{o:>8} slot {slot:#x} idx {idx} word {word:#x} {name}')

# Local GOT words that point into .plt: map the stub to its .rel.plt symbol (MIPS PLT: 32-byte header, 16-byte entries).
plt = elf.get_section_by_name('.plt'); relplt = elf.get_section_by_name('.rel.plt')
if plt and relplt:
    syms = elf.get_section(relplt['sh_link'])
    names = [syms.get_symbol(r['r_info_sym']).name for r in relplt.iter_relocations()]
    print('-- plt map')
    for o in sys.argv[3:]:
        slot = (gp + int(o, 0)) & 0xffffffff
        word = int.from_bytes(got.data()[slot - got['sh_addr']:slot - got['sh_addr'] + 4], 'little')
        i = (word - plt['sh_addr'] - 32) // 16
        if plt['sh_addr'] <= word < plt['sh_addr'] + plt['sh_size'] and 0 <= i < len(names):
            print(f'{o:>8} -> {word:#x} {names[i]}')
