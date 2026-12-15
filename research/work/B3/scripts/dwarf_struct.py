"""Print members of DWARF structs/typedefs whose name matches, and global variables' types."""
import sys, re
from elftools.elf.elffile import ELFFile

def tname(d):
    suf = ''
    while d is not None:
        if d.tag == 'DW_TAG_pointer_type': suf += '*'
        if d.tag == 'DW_TAG_array_type':
            for s in d.iter_children():
                if 'DW_AT_upper_bound' in s.attributes:
                    suf += '[%d]' % (s.attributes['DW_AT_upper_bound'].value + 1)
        if 'DW_AT_name' in d.attributes:
            return d.attributes['DW_AT_name'].value.decode() + suf
        if 'DW_AT_type' not in d.attributes: return 'void' + suf
        d = d.get_DIE_from_attribute('DW_AT_type')

def main():
    path, pat = sys.argv[1], re.compile(sys.argv[2])
    seen = set()
    with open(path, 'rb') as f:
        dw = ELFFile(f).get_dwarf_info()
        for cu in dw.iter_CUs():
            top = cu.get_top_DIE()
            if 'dynamic_eq' not in top.attributes['DW_AT_name'].value.decode() and len(sys.argv) < 4:
                continue
            for die in top.iter_children():
                n = die.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in die.attributes else ''
                if not pat.search(n) or (die.tag, n) in seen: continue
                seen.add((die.tag, n))
                if die.tag == 'DW_TAG_typedef' and 'DW_AT_type' in die.attributes:
                    die2 = die.get_DIE_from_attribute('DW_AT_type')
                    print('typedef', n, '->', die2.tag)
                    die = die2
                if die.tag == 'DW_TAG_structure_type':
                    print('struct', n, die.attributes.get('DW_AT_byte_size').value if 'DW_AT_byte_size' in die.attributes else '')
                    for m in die.iter_children():
                        off = m.attributes.get('DW_AT_data_member_location')
                        if off is None: continue
                        print('   +0x%x' % (off.value if isinstance(off.value, int) else off.value[-1]), (m.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in m.attributes else '?'), tname(m.get_DIE_from_attribute('DW_AT_type')))
                elif die.tag == 'DW_TAG_variable':
                    print('var', n, tname(die.get_DIE_from_attribute('DW_AT_type')) if 'DW_AT_type' in die.attributes else '')
main()
