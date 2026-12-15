"""winids.py <elf> : find 'addiu $v1,$zero,ID' followed within 3 insns by 'sw $v1, 0x40($v0)' (window id set), print id -> functions."""
import sys, bisect
from capstone import *
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb')); t = e.get_section_by_name('.text')
syms = sorted((s['st_value'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type'] == 'STT_FUNC' and s['st_value'])
addrs = [a for a, _ in syms]
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
ins = list(md.disasm_lite(t.data(), t['sh_addr'])); out = {}
for i, (a, sz, mn, op) in enumerate(ins):
    if mn == 'addiu' and op.startswith('$v1, $zero, '):
        for b in ins[i+1:i+4]:
            if b[2] == 'sw' and b[3] == '$v1, 0x40($v0)':
                fn = syms[bisect.bisect_right(addrs, a) - 1][1]
                if fn.startswith('show_') or 'win' in fn: out.setdefault(int(op.split(', ')[2], 0), []).append(fn)
                break
for k in sorted(out): print(hex(k), ' '.join(sorted(set(out[k]))))
