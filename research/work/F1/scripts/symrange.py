import sys
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
lo=int(sys.argv[2],16);hi=int(sys.argv[3],16)
out=[]
for s in f.get_section_by_name('.symtab').iter_symbols():
    if lo<=s['st_value']<hi and s['st_info']['type'] in('STT_FUNC','STT_OBJECT'):
        out.append((s['st_value'],s['st_size'],s.name))
for a,z,n in sorted(out): print(hex(a),z,n)
