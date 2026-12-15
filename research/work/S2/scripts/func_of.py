# usage: func_of.py <elf> 0xaddr... -> containing function, and whether its prologue saves $ra
import sys, bisect
from capstone import *
from elftools.elf.elffile import ELFFile
f = ELFFile(open(sys.argv[1], 'rb')); data = open(sys.argv[1], 'rb').read()
fs = sorted((s['st_value'], s['st_size'], s.name) for s in f.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type'] == 'STT_FUNC' and s['st_value'])
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
for q in sys.argv[2:]:
    a = int(q, 16); i = bisect.bisect_right([x[0] for x in fs], a) - 1; st, sz, nm = fs[i]
    code = data[st - 0x400000: st - 0x400000 + 32]
    saves = any(mn == 'sw' and op.startswith('$ra') for _, _, mn, op in md.disasm_lite(code, st))
    print(q, nm, hex(st), sz, 'saves $ra' if saves else 'LEAF (no $ra save)')
