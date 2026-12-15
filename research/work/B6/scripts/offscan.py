import sys,struct,bisect
from elftools.elf.elffile import ELFFile
P='firmware/rootfs/out/usr/project/bin/player'
e=ELFFile(open(P,'rb')); d=open(P,'rb').read()
syms=sorted((s['st_value'],s['st_size'],s.name) for s in e.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
ad=[s[0] for s in syms]
def fn(a):
    i=bisect.bisect_right(ad,a)-1
    return syms[i][2]+'+%#x'%(a-syms[i][0]) if i>=0 else '?'
off=int(sys.argv[1],0); lo=0x400000; hi=int(sys.argv[2],0) if len(sys.argv)>2 else 0x700000
names={0x23:'lw',0x2b:'sw',0x20:'lb',0x28:'sb',0x21:'lh',0x29:'sh',0x24:'lbu'}
for i in range(lo-0x400000,hi-0x400000,4):
    w=struct.unpack_from('<I',d,i)[0]
    if (w>>26) in names and (w&0xffff)==off:
        print('%x %s %s'%(0x400000+i,names[w>>26],fn(0x400000+i)))
