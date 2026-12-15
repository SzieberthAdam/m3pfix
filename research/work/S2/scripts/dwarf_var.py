# usage: dwarf_var.py <player.symbol> name... -> compile unit and declared type of global variables
import sys
from elftools.elf.elffile import ELFFile
f = ELFFile(open(sys.argv[1], 'rb')); want = set(sys.argv[2:])
d = f.get_dwarf_info()
for cu in d.iter_CUs():
    top = cu.get_top_DIE(); cn = top.attributes['DW_AT_name'].value.decode()
    for die in top.iter_children():
        if die.tag == 'DW_TAG_variable' and 'DW_AT_name' in die.attributes and die.attributes['DW_AT_name'].value.decode() in want:
            print(die.attributes['DW_AT_name'].value.decode(), cn, 'static' if 'DW_AT_external' not in die.attributes else 'extern')
