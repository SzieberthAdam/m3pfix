import bisect
from elftools.elf.elffile import ELFFile
from capstone import *
f=ELFFile(open('firmware/rootfs/out/usr/project/bin/player','rb'))
t=f.get_section_by_name('.text');base=t['sh_addr'];data=t.data()
fn=sorted((s['st_value'],s.name) for s in f.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
ad=[x[0] for x in fn]
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN)
regs={}
for i in md.disasm(data,base):
    o=i.op_str
    if i.mnemonic=='addiu' and ',  $zero' in o.replace('$zero','  $zero') or (i.mnemonic=='addiu' and '$zero' in o):
        p=[x.strip() for x in o.split(',')]
        if p[1]=='$zero': regs[p[0]]=int(p[2],0)
    elif i.mnemonic=='sw' and o.endswith('0x6c8('+o.split('(')[-1]) :
        r=o.split(',')[0]
        k=bisect.bisect_right(ad,i.address)-1
        if 0x4a0000<base+0 : pass
        if 0x4a0000<=i.address<0x700000: print(hex(i.address),fn[k][1],r,regs.get(r))
