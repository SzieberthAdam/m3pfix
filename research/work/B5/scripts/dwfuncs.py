import sys,re
from elftools.elf.elffile import ELFFile
f=ELFFile(open('firmware/rootfs/out/usr/project/bin/player.symbol','rb'))
d=f.get_dwarf_info()
pat=sys.argv[1]
for cu in d.iter_CUs():
    n=cu.get_top_DIE().attributes.get('DW_AT_name')
    n=n.value.decode() if n else ''
    if re.search(pat,n):
        print('CU',n)
        for die in cu.iter_DIEs():
            if die.tag=='DW_TAG_subprogram':
                nm=die.attributes.get('DW_AT_name'); lo=die.attributes.get('DW_AT_low_pc')
                print(' ',nm.value.decode() if nm else '?', hex(lo.value) if lo else '')
