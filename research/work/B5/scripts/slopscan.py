# Scan touch handlers for small-immediate comparisons (tap slop candidates).
# usage: python -E -P slopscan.py <player-elf> [regex]
import sys, re, bisect
from elftools.elf.elffile import ELFFile
import capstone
fn = sys.argv[1]
rx = re.compile(sys.argv[2] if len(sys.argv) > 2 else r'touch|deal|click|scroll|fling|swipe|drag')
d = open(fn, 'rb').read()
f = ELFFile(open(fn, 'rb'))
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in f.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_value'] and s['st_size'])
md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
for a, sz, name in funcs:
    if not rx.search(name):
        continue
    ins = list(md.disasm(d[a - 0x400000:a - 0x400000 + sz], a))
    hits = []
    for i, x in enumerate(ins):
        if x.mnemonic in ('slti', 'sltiu'):
            imm = int(x.op_str.split(',')[-1], 0)
            if -40 <= imm <= 40:
                ctx = ' | '.join(f'{y.mnemonic} {y.op_str}' for y in ins[max(0, i - 3):i])
                hits.append(f'  {x.address:#x}: {x.mnemonic} {x.op_str}    <- {ctx}')
    if hits:
        print(f'== {name} @ {a:#x}')
        print('\n'.join(hits))
