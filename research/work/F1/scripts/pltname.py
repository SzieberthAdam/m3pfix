import sys
from capstone import *
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
dynsym=f.get_section_by_name('.dynsym'); rel=f.get_section_by_name('.rel.plt')
slot={}
for r in rel.iter_relocations():
    slot[r['r_offset']]=dynsym.get_symbol(r['r_info_sym']).name
plt=f.get_section_by_name('.plt'); data=plt.data(); base=plt['sh_addr']
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
for t in sys.argv[2:]:
    a=int(t,16); off=a-base
    ins=list(md.disasm(data[off:off+16],a))
    hi=None;lo=None
    for i in ins:
        if i.mnemonic=='lui': hi=int(i.op_str.split(', ')[1],0)<<16
        if i.mnemonic=='lw' and hi is not None:
            imm=int(i.op_str.split(', ')[1].split('(')[0],0); 
            print(t,hex(hi+imm),slot.get(hi+imm)); break
    else: print(t,[ (i.mnemonic,i.op_str) for i in ins])
