"""st.py <symbol-elf> struct_or_typedef... : print members with offsets (first definition found)."""
import sys
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb')); d = e.get_dwarf_info(); want = set(sys.argv[2:]); done = set()
def resolve(die):
    while die.tag == 'DW_TAG_typedef' and 'DW_AT_type' in die.attributes: die = die.get_DIE_from_attribute('DW_AT_type')
    return die
for cu in d.iter_CUs():
    for die in cu.iter_DIEs():
        n = die.attributes.get('DW_AT_name')
        if not n: continue
        nm = n.value.decode()
        if nm in want and nm not in done and die.tag in ('DW_TAG_typedef', 'DW_TAG_structure_type'):
            s = resolve(die)
            if s.tag != 'DW_TAG_structure_type' or not s.has_children: continue
            done.add(nm); print('==', nm, 'size', s.attributes.get('DW_AT_byte_size').value)
            for m in s.iter_children():
                loc = m.attributes.get('DW_AT_data_member_location')
                mn = m.attributes.get('DW_AT_name')
                print('  +%#x %s' % (loc.value if loc and isinstance(loc.value, int) else (loc.value[-1] if loc else -1), mn.value.decode() if mn else '?'))
    if done == want: break
