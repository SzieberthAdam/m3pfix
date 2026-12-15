import sys,re,subprocess
from elftools.elf.elffile import ELFFile
p=sys.argv[1]; f=ELFFile(open(p,'rb')); d=open(p,'rb').read()
segs=[(s['p_offset'],s['p_filesz'],s['p_vaddr']) for s in f.iter_segments() if s['p_type']=='PT_LOAD']
for pat in sys.argv[2:]:
    for m in re.finditer(re.escape(pat.encode()),d):
        o=m.start()
        for po,pz,pv in segs:
            if po<=o<po+pz:
                e=d.index(b'\0',o); print(hex(pv+o-po), d[o:e][:80]); break
