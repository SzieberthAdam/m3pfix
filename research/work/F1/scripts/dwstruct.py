import sys
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'));d=f.get_dwarf_info()
want=sys.argv[2]
seen=set()
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag in('DW_TAG_structure_type','DW_TAG_union_type'):
            nm=die.attributes.get('DW_AT_name')
            if nm and nm.value.decode()==want and 'DW_AT_byte_size' in die.attributes:
                key=die.attributes['DW_AT_byte_size'].value
                if key in seen: continue
                seen.add(key); print(want,key)
                for c in die.iter_children():
                    if c.tag=='DW_TAG_member':
                        t=c.attributes.get('DW_AT_type'); tn=''
                        if t:
                            td=cu.get_DIE_from_attribute('DW_AT_type') if False else cu.get_DIE_at_offset(t.value+cu.cu_offset)
                            tn=td.attributes.get('DW_AT_name').value.decode() if 'DW_AT_name' in td.attributes else td.tag
                        print('  ',c.attributes.get('DW_AT_data_member_location').value if 'DW_AT_data_member_location' in c.attributes else '?', c.attributes['DW_AT_name'].value.decode(), tn)
