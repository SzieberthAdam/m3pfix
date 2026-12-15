import sys
from elftools.elf.elffile import ELFFile
f=open(sys.argv[1],'rb'); e=ELFFile(f)
for s in e.iter_segments():
    h=s.header
    print('SEG',h.p_type,hex(h.p_offset),hex(h.p_vaddr),hex(h.p_filesz),hex(h.p_memsz),h.p_flags,hex(h.p_align))
for s in e.iter_sections():
    h=s.header
    print('SEC',s.name,hex(h.sh_addr),hex(h.sh_offset),hex(h.sh_size),h.sh_flags)
