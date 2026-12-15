import sys
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'));d=f.get_dwarf_info()
pat=sys.argv[2].lower(); seen=set()
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag=='DW_TAG_structure_type' and 'DW_AT_name' in die.attributes:
            mem=[c for c in die.iter_children() if c.tag=='DW_TAG_member' and 'DW_AT_name' in c.attributes]
            if any(pat in c.attributes['DW_AT_name'].value.decode().lower() for c in mem):
                nm=die.attributes['DW_AT_name'].value.decode()
                if nm in seen: continue
                seen.add(nm); print('STRUCT',nm,die.attributes.get('DW_AT_byte_size').value if 'DW_AT_byte_size' in die.attributes else '?')
                for c in mem:
                    try:
                        td=c.get_DIE_from_attribute('DW_AT_type'); tn=td.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in td.attributes else td.tag
                    except Exception: tn='?'
                    loc=c.attributes.get('DW_AT_data_member_location')
                    print('  ',loc.value if loc else '?', c.attributes['DW_AT_name'].value.decode(), tn)
