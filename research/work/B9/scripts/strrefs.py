import sys,bisect
from elftools.elf.elffile import ELFFile
from capstone import *
f=ELFFile(open('firmware/rootfs/out/usr/project/bin/player','rb'))
t=f.get_section_by_name('.text');base=t['sh_addr'];data=t.data()
fn=sorted((s['st_value'],s.name) for s in f.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
ad=[x[0] for x in fn]
targets=[int(x,16) for x in sys.argv[1:]]
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN)
hi={}
for i in md.disasm(data,base):
    p=[x.strip() for x in i.op_str.split(',')]
    if i.mnemonic=='lui': hi[p[0]]=int(p[1],0)<<16
    elif i.mnemonic in('addiu','ori') and p[1] in hi:
        v=hi[p[1]]+(int(p[2],0) if i.mnemonic=='ori' else int(p[2],0))
        v&=0xffffffff
        if v in targets:
            k=bisect.bisect_right(ad,i.address)-1
            print(hex(v),hex(i.address),fn[k][1],hex(fn[k][0]))
