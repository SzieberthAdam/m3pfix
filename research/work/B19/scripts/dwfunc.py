# Print a function's DWARF params/locals and the structs they point to.
# usage: python -E -P dwfunc.py <elf> <lowpc hex> [...]
import sys
from elftools.elf.elffile import ELFFile
f=ELFFile(open(sys.argv[1],'rb'));d=f.get_dwarf_info()
want={int(a,16) for a in sys.argv[2:]}
def tname(die,depth=0):
    if die is None: return 'void'
    t=die.tag
    if 'DW_AT_name' in die.attributes and t!='DW_TAG_pointer_type':
        return die.attributes['DW_AT_name'].value.decode()
    if 'DW_AT_type' in die.attributes:
        sub=die.get_DIE_from_attribute('DW_AT_type')
        if t=='DW_TAG_pointer_type': return tname(sub)+'*'
        return t[7:]+' '+tname(sub)
    return t
def struct_of(die):
    while die is not None and die.tag in('DW_TAG_pointer_type','DW_TAG_typedef','DW_TAG_const_type','DW_TAG_volatile_type'):
        if 'DW_AT_type' not in die.attributes: return None
        die=die.get_DIE_from_attribute('DW_AT_type')
    return die if die is not None and die.tag=='DW_TAG_structure_type' else None
shown=set()
def dump_struct(s):
    if s is None or s.offset in shown: return
    shown.add(s.offset)
    print(' STRUCT',s.attributes.get('DW_AT_name').value.decode() if 'DW_AT_name' in s.attributes else '?', s.attributes.get('DW_AT_byte_size').value if 'DW_AT_byte_size' in s.attributes else '')
    for c in s.iter_children():
        if c.tag=='DW_TAG_member':
            loc=c.attributes.get('DW_AT_data_member_location')
            ty=c.get_DIE_from_attribute('DW_AT_type') if 'DW_AT_type' in c.attributes else None
            print('   0x%x'%loc.value if loc and isinstance(loc.value,int) else '   ?', c.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in c.attributes else '?', tname(ty))
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag=='DW_TAG_subprogram' and 'DW_AT_low_pc' in die.attributes and die.attributes['DW_AT_low_pc'].value in want:
            print('FUNC',die.attributes['DW_AT_name'].value.decode(),cu.get_top_DIE().attributes['DW_AT_name'].value.decode())
            for c in die.iter_children():
                if c.tag in('DW_TAG_formal_parameter','DW_TAG_variable'):
                    ty=c.get_DIE_from_attribute('DW_AT_type') if 'DW_AT_type' in c.attributes else None
                    print(' ',c.tag[7:],c.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in c.attributes else '?',tname(ty))
            for c in die.iter_children():
                if c.tag=='DW_TAG_formal_parameter' and 'DW_AT_type' in c.attributes:
                    s=struct_of(c.get_DIE_from_attribute('DW_AT_type'))
                    dump_struct(s)
