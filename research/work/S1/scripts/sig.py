"""sig.py <symbol-elf> name... : print DWARF params (name:type) of functions."""
import sys
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb')); d = e.get_dwarf_info(); want = set(sys.argv[2:])
def tname(die, depth=0):
    if die is None or depth > 6: return 'void'
    t = die.tag; n = die.attributes.get('DW_AT_name')
    if n: return n.value.decode()
    if 'DW_AT_type' not in die.attributes: return 'void'
    sub = die.get_DIE_from_attribute('DW_AT_type')
    if t == 'DW_TAG_pointer_type': return tname(sub, depth+1) + '*'
    if t == 'DW_TAG_const_type': return 'const ' + tname(sub, depth+1)
    return tname(sub, depth+1)
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag == 'DW_TAG_subprogram':
            n = die.attributes.get('DW_AT_name')
            if n and n.value.decode() in want and 'DW_AT_low_pc' in die.attributes:
                ps = [ (c.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in c.attributes else '?') + ':' + tname(c.get_DIE_from_attribute('DW_AT_type') if 'DW_AT_type' in c.attributes else None)
                       for c in die.iter_children() if c.tag == 'DW_TAG_formal_parameter']
                print(hex(die.attributes['DW_AT_low_pc'].value), n.value.decode(), '(', ', '.join(ps), ')', cu.get_top_DIE().attributes['DW_AT_name'].value.decode().split('/')[-1])
