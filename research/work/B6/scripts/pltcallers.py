import struct,bisect,pickle,sys
from elftools.elf.elffile import ELFFile
P='firmware/rootfs/out/usr/project/bin/player'
e=ELFFile(open(P,'rb')); d=open(P,'rb').read()
syms=sorted((s['st_value'],s['st_size'],s.name) for s in e.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type']=='STT_FUNC' and s['st_value'])
ad=[s[0] for s in syms]
def fn(a):
    i=bisect.bisect_right(ad,a)-1
    return syms[i][2]+'+%#x'%(a-syms[i][0])
plt=pickle.load(open('research/work/B6/plt.pkl','rb'))
want={a:n for a,n in plt.items() if n in sys.argv[1:]}
lim=0x8700b0  # app code region ends before AV engine? scan all text
txt=e.get_section_by_name('.text')
s0=txt['sh_addr']; o0=txt['sh_offset']
for i in range(0,txt['sh_size'],4):
    w=struct.unpack_from('<I',d,o0+i)[0]
    if (w>>26)==3:
        t=((w&0x3ffffff)<<2)|((s0+i)&0xf0000000)
        if t in want: print(want[t],hex(s0+i),fn(s0+i))
