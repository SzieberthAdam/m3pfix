import sys,bisect
from capstone import *
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
syms={}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type']=='STT_FUNC': syms.setdefault(s['st_value'],(s.name,s['st_size']))
addrs=sorted(syms)
lo=int(sys.argv[2],16);hi=int(sys.argv[3],16)
t=f.get_section_by_name('.text'); data=t.data(); base=t['sh_addr']
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
cnt={}
pos=0
while pos<len(data):
    n=0
    for a,sz,mn,op in md.disasm_lite(data[pos:],base+pos):
        n=a+sz-(base+pos)
        if lo<=a<hi and mn in('mul.s','mul.d','mul.d','div.s','div.d','add.s','add.d','cvt.s.w','cvt.d.w'):
            i=bisect.bisect_right(addrs,a)-1; cnt[syms[addrs[i]][0]]=cnt.get(syms[addrs[i]][0],0)+1
    pos+=n if n else 4
for k,v in sorted(cnt.items(),key=lambda x:-x[1]): print(v,k)
