import sys
from capstone import *
d=open(sys.argv[1],'rb').read()
a=int(sys.argv[2],16); n=int(sys.argv[3],16)
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN)
for i in md.disasm(d[a:a+n],0x80010000+a):
    print(hex(i.address),i.mnemonic,i.op_str)
