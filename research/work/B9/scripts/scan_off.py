import sys,bisect
from elftools.elf.elffile import ELFFile
from capstone import *
f=ELFFile(open('firmware/rootfs/out/usr/project/bin/player','rb'))
text=f.get_section_by_name('.text')
base=text['sh_addr'];data=text.data()
st=f.get_section_by_name('.symtab')
fn=sorted((s['st_value'],s['st_size'],s.name) for s in st.iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
addrs=[x[0] for x in fn]
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN)
offs=[int(x,16) for x in sys.argv[1:]]
for i in md.disasm(data,base):
    if i.mnemonic in('sw','sb','sh','lw','lb','lbu','lh') :
        for o in offs:
            if i.op_str.endswith('%s(%s)'%(hex(o),i.op_str.split('(')[-1][:-1])) :
                k=bisect.bisect_right(addrs,i.address)-1
                print(hex(i.address),i.mnemonic,i.op_str,fn[k][2])
