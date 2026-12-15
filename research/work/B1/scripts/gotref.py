import sys,struct,re
from elftools.elf.elffile import ELFFile as ElfFile
from capstone import *
f=open(sys.argv[1],'rb'); elf=ElfFile(f)
targets={int(x,0):x for x in sys.argv[2:]}
text=elf.get_section_by_name('.text'); tb=text.data(); ta=text['sh_addr']
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32+CS_MODE_LITTLE_ENDIAN); md.detail=False
syms=[]
for s in elf.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type']=='STT_FUNC' and s['st_size']>0: syms.append((s['st_value'],s['st_size'],s.name))
syms.sort()
lo=int(0x860000); hi=0x8b0000
for a,sz,nm in syms:
    if not(lo<=a<hi): continue
    ins=list(md.disasm(tb[a-ta:a-ta+sz],a))
    gp=None
    if len(ins)>=3 and ins[0].mnemonic=='lui' and 'gp' in ins[0].op_str:
        h=int(ins[0].op_str.split(',')[1],0); l=int(ins[1].op_str.split(',')[2],0)
        gp=((h<<16)+l+a)&0xffffffff
    if gp is None: continue
    for i in ins:
        if i.mnemonic=='lw' and '($gp)' in i.op_str.replace(' ',''):
            m=re.match(r'\$\w+, *(-?0x[0-9a-f]+|-?\d+)\(\$gp\)',i.op_str)
            if m:
                slot=(gp+int(m.group(1),0))&0xffffffff
                if slot in targets: print(hex(i.address),nm,'+',hex(i.address-a),targets[slot])
