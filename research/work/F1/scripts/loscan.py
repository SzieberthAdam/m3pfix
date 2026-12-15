import sys,bisect
from capstone import *
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
syms={}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type']=='STT_FUNC': syms.setdefault(s['st_value'],s.name)
addrs=sorted(syms)
def nm(a):
    i=bisect.bisect_right(addrs,a)-1; return '%s+%#x'%(syms[addrs[i]],a-addrs[i])
targets={}
for t in sys.argv[2:]:
    v=int(t,16); lo=v&0xffff
    if lo>=0x8000: lo-=0x10000
    targets[lo]=v
t=f.get_section_by_name('.text')
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN)
def gen():
    data=t.data(); base=t['sh_addr']; pos=0
    while pos<len(data):
        n=0
        for a,sz,mn,op in md.disasm_lite(data[pos:],base+pos):
            n=a+sz-(base+pos); yield a,sz,mn,op
        pos+=n if n else 4
        if n==0: pass
        else: pos=pos  # continue after last decoded
        pos=(pos+3)&~3 if n==0 else pos
        if n and pos<len(data) and True:
            pos+=0
for a,sz,mn,op in gen():
    if mn=='addiu':
        o=op.split(', ')
        if len(o)==3:
            try: imm=int(o[2],0)
            except: continue
            if imm in targets: print(hex(a),nm(a),hex(targets[imm]))
