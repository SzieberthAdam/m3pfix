import sys,bisect,re
from capstone import *
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
syms={}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type']=='STT_FUNC': syms.setdefault(s['st_value'],s.name)
addrs=sorted(syms)
def nm(a):
    i=bisect.bisect_right(addrs,a)-1; return '%s+%#x'%(syms[addrs[i]],a-addrs[i])
offs=set(int(x,16) for x in sys.argv[2].split(','))
t=f.get_section_by_name('.text'); data=t.data(); base=t['sh_addr']
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
pos=0
while pos<len(data):
    n=0
    for a,sz,mn,op in md.disasm_lite(data[pos:],base+pos):
        n=a+sz-(base+pos)
        if mn in('lw','sw','lwc1','swc1','lb','lbu','sb','lh','lhu','sh','addiu') :
            m=re.match(r'(\$\w+), (-?0x[0-9a-f]+|-?\d+)\((\$\w+)\)$',op) if mn!='addiu' else re.match(r'(\$\w+), (\$\w+), (-?0x[0-9a-f]+)$',op)
            if m:
                imm=int(m.group(2 if mn!='addiu' else 3),0)
                if imm in offs and (mn!='addiu' or True): print(hex(a),nm(a),mn,op)
    pos+=n if n else 4
