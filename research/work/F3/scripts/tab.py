import sys,struct
from elftools.elf.elffile import ELFFile
f=open(sys.argv[1],'rb'); e=ELFFile(f)
segs=[(s['p_vaddr'],s['p_offset'],s['p_filesz'],s['p_memsz']) for s in e.iter_segments() if s['p_type']=='PT_LOAD']
if sys.argv[2]=='segs':
    for s in segs: print([hex(x) for x in s])
    sys.exit()
va=int(sys.argv[2],16); n=int(sys.argv[3])
for v,o,fs,ms in segs:
    if v<=va<v+fs:
        off=va-v+o; print('file off',hex(off))
        f.seek(off); d=f.read(n*4)
        for i in range(n):
            w=struct.unpack_from('<I',d,i*4)[0]; print(i,hex(va+i*4),hex(w))
