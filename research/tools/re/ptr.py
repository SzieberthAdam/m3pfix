import sys,struct,bisect
from elftools.elf.elffile import ELFFile
p=sys.argv[1]; f=ELFFile(open(p,'rb')); raw=open(p,'rb').read()
segs=[(s['p_vaddr'],s['p_offset'],s['p_filesz']) for s in f.iter_segments() if s['p_type']=='PT_LOAD']
syms={}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type'] in('STT_FUNC','STT_OBJECT'): syms.setdefault(s['st_value'],s.name)
A=sorted(syms)
def name(a):
    i=bisect.bisect_right(A,a)-1; return '%s+%#x'%(syms[A[i]],a-A[i])
for q in sys.argv[2:]:
    v=int(q,16); b=struct.pack('<I',v); i=raw.find(b)
    while i>=0:
        for va,off,sz in segs:
            if off<=i<off+sz: print(q,'at',hex(va+i-off),name(va+i-off))
        i=raw.find(b,i+1)
