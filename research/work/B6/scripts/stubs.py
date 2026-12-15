import struct,sys
from elftools.elf.elffile import ELFFile
P='firmware/rootfs/out/usr/project/bin/player'
e=ELFFile(open(P,'rb')); d=open(P,'rb').read()
dyn=list(e.get_section_by_name('.dynsym').iter_symbols())
st=e.get_section_by_name('.MIPS.stubs')
print(st['sh_addr'],st['sh_size'])
base=st['sh_addr']; off=st['sh_offset']
res={}
for i in range(0,st['sh_size'],16):
    w=struct.unpack_from('<4I',d,off+i)
    idx=w[3]&0xffff  # li t8, symidx
    if idx<len(dyn): res[base+i]=dyn[idx].name
import pickle; pickle.dump(res,open('research/work/B6/stubs.pkl','wb'))
for a,n in res.items():
    if n in sys.argv[1:]: print(hex(a),n)
