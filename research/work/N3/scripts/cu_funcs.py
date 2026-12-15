# List (low_pc, name, CU file) for subprograms whose name matches a regex.
import sys, re
from elftools.elf.elffile import ELFFile
path, rx = sys.argv[1], re.compile(sys.argv[2])
with open(path, 'rb') as f:
    e = ELFFile(f); d = e.get_dwarf_info()
    out = []
    for cu in d.iter_CUs():
        top = cu.get_top_DIE()
        cuname = top.attributes['DW_AT_name'].value.decode(errors='replace')
        for die in top.iter_children():
            if die.tag != 'DW_TAG_subprogram': continue
            n = die.attributes.get('DW_AT_name')
            lp = die.attributes.get('DW_AT_low_pc')
            if n and lp and rx.search(n.value.decode(errors='replace')):
                out.append((lp.value, n.value.decode(), cuname))
    for lp, n, c in sorted(out): print(hex(lp), n, c)
