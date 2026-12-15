import sys
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'));d=f.get_dwarf_info()
pat=sys.argv[2].lower()
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag=='DW_TAG_enumeration_type':
            vals=[(c.attributes['DW_AT_name'].value.decode(),c.attributes['DW_AT_const_value'].value) for c in die.iter_children() if c.tag=='DW_TAG_enumerator']
            if any(pat in n.lower() for n,_ in vals):
                nm=die.attributes.get('DW_AT_name'); print(nm.value if nm else None, vals[:40])
