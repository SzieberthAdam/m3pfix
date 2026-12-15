"""Print a DWARF struct by name, or the type of a global variable, from player.symbol.

Usage: python -E -P dwtype.py <player.symbol> <cu-substring> (var:<name> | struct:<name>) [depth]
Members whose type is a pointer to a struct are expanded up to <depth> levels (default 1).
"""
import sys
from elftools.elf.elffile import ELFFile


def strip(d):
    """Follow typedefs/const/volatile; return (die, textual name)."""
    suf = ''
    while d is not None:
        if d.tag == 'DW_TAG_pointer_type':
            suf += '*'
        elif d.tag == 'DW_TAG_array_type':
            for s in d.iter_children():
                if 'DW_AT_upper_bound' in s.attributes:
                    suf += '[%d]' % (s.attributes['DW_AT_upper_bound'].value + 1)
        if 'DW_AT_name' in d.attributes and d.tag != 'DW_TAG_typedef':
            return d, d.attributes['DW_AT_name'].value.decode() + suf
        if d.tag == 'DW_TAG_typedef' and not suf:
            nm = d.attributes['DW_AT_name'].value.decode()
            t = d.get_DIE_from_attribute('DW_AT_type') if 'DW_AT_type' in d.attributes else None
            r, inner = strip(t) if t is not None else (None, 'void')
            return r, nm + ' (' + inner + ')'
        if 'DW_AT_type' not in d.attributes:
            return None, 'void' + suf
        d = d.get_DIE_from_attribute('DW_AT_type')
    return None, '?'


def target_struct(d):
    while d is not None:
        if d.tag in ('DW_TAG_structure_type', 'DW_TAG_union_type'):
            return d
        if 'DW_AT_type' not in d.attributes:
            return None
        d = d.get_DIE_from_attribute('DW_AT_type')
    return None


def dump(s, depth, ind='', seen=None):
    seen = seen or set()
    if s.offset in seen:
        return
    seen = seen | {s.offset}
    nm = s.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in s.attributes else '<anon>'
    print(f'{ind}struct {nm} size {s.attributes.get("DW_AT_byte_size").value if "DW_AT_byte_size" in s.attributes else "?"}')
    for c in s.iter_children():
        if c.tag != 'DW_TAG_member':
            continue
        off = c.attributes['DW_AT_data_member_location'].value if 'DW_AT_data_member_location' in c.attributes else 0
        if isinstance(off, list):          # DW_OP_plus_uconst <uleb128>
            v, sh = 0, 0
            for b in off[1:]:
                v |= (b & 0x7f) << sh; sh += 7
                if not b & 0x80:
                    break
            off = v
        t = c.get_DIE_from_attribute('DW_AT_type')
        _, tn = strip(t)
        print(f'{ind}  +{off:#x} {c.attributes["DW_AT_name"].value.decode() if "DW_AT_name" in c.attributes else "?"}: {tn}')
        if depth > 0:
            sub = target_struct(t)
            if sub is not None and 'DW_AT_byte_size' in sub.attributes:
                dump(sub, depth - 1, ind + '      ', seen)


def main():
    path, cusub, what = sys.argv[1], sys.argv[2], sys.argv[3]
    depth = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    kind, name = what.split(':', 1)
    dw = ELFFile(open(path, 'rb')).get_dwarf_info()
    for cu in dw.iter_CUs():
        top = cu.get_top_DIE()
        if cusub not in top.attributes['DW_AT_name'].value.decode():
            continue
        for die in cu.iter_DIEs():
            n = die.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in die.attributes else ''
            if n != name:
                continue
            if kind == 'var' and die.tag == 'DW_TAG_variable':
                t = die.get_DIE_from_attribute('DW_AT_type')
                print(name, ':', strip(t)[1])
                s = target_struct(t)
                if s is not None:
                    dump(s, depth)
                return
            if kind == 'struct' and die.tag in ('DW_TAG_structure_type', 'DW_TAG_union_type') and 'DW_AT_byte_size' in die.attributes:
                dump(die, depth)
                return
            if kind == 'struct' and die.tag == 'DW_TAG_typedef':
                s = target_struct(die)
                if s is not None:
                    dump(s, depth)
                    return
    print('not found')


if __name__ == '__main__':
    main()
