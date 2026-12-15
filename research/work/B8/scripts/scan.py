import sys,bisect
from capstone import *
from elftools.elf.elffile import ELFFile
p='firmware/rootfs/out/usr/project/bin/player'
f=ELFFile(open(p,'rb'));raw=open(p,'rb').read()
syms={}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type']=='STT_FUNC': syms[s['st_value']]=s.name
ad=sorted(syms)
text=f.get_section_by_name('.text')
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
pats=sys.argv[1:]
data=text.data();base=text['sh_addr']
for i in md.disasm(data,base):
    if any(pt in i.op_str for pt in pats) and i.mnemonic in('lw','sw','lb','lbu','sb'):
        k=bisect.bisect_right(ad,i.address)-1
        print(hex(i.address),syms[ad[k]],i.mnemonic,i.op_str)
