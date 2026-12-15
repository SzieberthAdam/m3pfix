import sys,struct
from elftools.elf.elffile import ELFFile
p=sys.argv[1];f=ELFFile(open(p,'rb'))
s=f.get_section_by_name('.pdr').data()
a=sorted(struct.unpack_from('<I',s,i)[0] for i in range(0,len(s),32))
for i,x in enumerate(a): print(hex(x),(a[i+1]-x) if i+1<len(a) else 0)
