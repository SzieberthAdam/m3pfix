import sys,re
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'))
pat=re.compile(sys.argv[2],re.I)
st=f.get_section_by_name('.symtab')
for s in st.iter_symbols():
    if s['st_info']['type'] in('STT_FUNC','STT_OBJECT') and pat.search(s.name):
        print(hex(s['st_value']),s['st_size'],s['st_info']['type'][4:],s.name)
