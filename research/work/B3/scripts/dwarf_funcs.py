"""Print DWARF params/locals (name, type, frame offset) of the given functions."""
import sys
from elftools.elf.elffile import ELFFile

def tname(die):
    parts = []
    d = die
    while d is not None:
        if d.tag == 'DW_TAG_pointer_type':
            parts.append('*')
        elif d.tag == 'DW_TAG_array_type':
            parts.append('[]')
        if 'DW_AT_name' in d.attributes:
            return d.attributes['DW_AT_name'].value.decode() + ''.join(parts)
        if 'DW_AT_type' not in d.attributes:
            return 'void' + ''.join(parts)
        d = d.get_DIE_from_attribute('DW_AT_type')
    return '?'

def main():
    path, names = sys.argv[1], set(sys.argv[2:])
    with open(path, 'rb') as f:
        elf = ELFFile(f)
        dw = elf.get_dwarf_info()
        for cu in dw.iter_CUs():
            top = cu.get_top_DIE()
            cuname = top.attributes.get('DW_AT_name').value.decode() if 'DW_AT_name' in top.attributes else '?'
            for die in top.iter_children():
                if die.tag == 'DW_TAG_subprogram' and 'DW_AT_name' in die.attributes:
                    n = die.attributes['DW_AT_name'].value.decode()
                    if n in names or '*' in names:
                        print('==', n, 'in', cuname, 'ret', tname(die) if 'DW_AT_type' in die.attributes else 'void')
                        def walk(d, ind=1):
                            for c in d.iter_children():
                                if c.tag in ('DW_TAG_formal_parameter', 'DW_TAG_variable'):
                                    nm = c.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in c.attributes else '?'
                                    loc = c.attributes.get('DW_AT_location')
                                    lv = list(loc.value) if loc is not None and isinstance(loc.value, (list, bytes)) else loc.value if loc else None
                                    print('  ' * ind, c.tag[7:], nm, tname(c) if 'DW_AT_type' in c.attributes else '', lv)
                                elif c.tag == 'DW_TAG_lexical_block':
                                    walk(c, ind + 1)
                        walk(die)
main()
