import sys,bisect
from elftools.elf.elffile import ELFFile
import capstone
fn='firmware/rootfs/out/usr/project/bin/player'
d=open(fn,'rb').read()
f=ELFFile(open(fn,'rb'))
syms=sorted((s['st_value'],s.name) for s in f.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
addrs=[a for a,_ in syms]
md=capstone.Cs(capstone.CS_ARCH_MIPS,capstone.CS_MODE_MIPS32+capstone.CS_MODE_LITTLE_ENDIAN)
vals=[int(x,0) for x in sys.argv[1:]]
text=d[0x400000-0x400000+0x4  :0x400000+0x6c8640]
start=0x420000;end=0x6c8000
for ins in md.disasm(d[start-0x400000:end-0x400000],start):
    if ins.mnemonic in('ori','addiu','slti','sltiu','li') :
        try: v=int(ins.op_str.split(',')[-1],0)
        except: continue
        if v in vals:
            i=bisect.bisect(addrs,ins.address)-1
            print(hex(ins.address),ins.mnemonic,ins.op_str,syms[i][1])
