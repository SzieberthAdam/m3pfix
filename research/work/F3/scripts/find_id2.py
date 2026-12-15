import sys,re,struct
from capstone import *
P=sys.argv[1]; data=open(P,'rb').read()
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN)
for line in open(sys.argv[2]):
    m=re.match(r'\s+([0-9a-f]+) jal\s+in (\S+)',line)
    if not m: continue
    va=int(m.group(1),16); off=va-0x400000
    ins=list(md.disasm(data[off-24:off+8],va-24))
    a0=[i for i in ins if i.op_str.startswith('$a0,') and i.address<=va+4]
    s=' | '.join(f'{i.mnemonic} {i.op_str}' for i in a0[-1:])
    if re.search(r'\$a0, \$zero, 2$',s): print(hex(va),m.group(2),s)
