import sys,bisect,struct
from capstone import *
k=open('research/work/F2/kernel.bin','rb').read()
syms=[]
for l in open('research/work/F2/kallsyms.txt'):
    p=l.split()
    if len(p)>=3: syms.append((int(p[0],16),p[2]))
syms.sort(); addrs=[s[0] for s in syms]
def nm(a):
    i=bisect.bisect_right(addrs,a)-1
    return '%s+%#x'%(syms[i][1],a-syms[i][0]) if i>=0 else hex(a)
BASE=0x80010000
def cstr(v):
    o=v-BASE
    if 0<=o<len(k):
        e=k.find(b'\0',o,o+120);s=k[o:e]
        if e>o and all(32<=c<127 or c in(9,10) for c in s):return s.decode()
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
name=sys.argv[1]; end=None
a=[x for x in syms if x[1]==name][0][0]
i=addrs.index(a); n=int(sys.argv[2]) if len(sys.argv)>2 else addrs[i+1]-a
lui={}
for ins in md.disasm(k[a-BASE:a-BASE+n],a):
    ann=''
    if ins.mnemonic=='lui': lui[ins.op_str.split(',')[0].strip()]=int(ins.op_str.split(',')[1],16)<<16
    if ins.mnemonic in('jal','j'): ann=nm(int(ins.op_str,16))
    if ins.mnemonic in('addiu','ori'):
        o=[x.strip() for x in ins.op_str.split(',')]
        if len(o)==3 and o[1] in lui:
            v=(lui[o[1]]+int(o[2],0))&0xffffffff; ann=(cstr(v) or nm(v))
            ann=repr(ann)
    print('%x: %-8s %s ; %s'%(ins.address,ins.mnemonic,ins.op_str,ann))
