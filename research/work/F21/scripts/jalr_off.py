"""jalr sites whose target was loaded from <offset>(reg) within the previous few instructions, by function.
Usage: python -E -P jalr_off.py <player> <offset hex> [function regex]"""
import sys, re, bisect
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
e = ELFFile(open(sys.argv[1], 'rb'))
off = int(sys.argv[2], 16); rx = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_size'])
starts = [f[0] for f in funcs]
def owner(a):
    k = bisect.bisect_right(starts, a) - 1
    return funcs[k][2] if k >= 0 and a < funcs[k][0] + funcs[k][1] else '?'
t = e.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
win = []
for x in md.disasm(t.data(), t['sh_addr']):
    win = (win + [x])[-int(__import__("os").environ.get("W","6")):]
    if x.mnemonic == 'jalr':
        for y in win[:-1]:
            ops = [o.strip() for o in y.op_str.split(',')]
            if y.mnemonic == 'lw' and re.fullmatch(rf'({off:#x}|{off})\(\$\w+\)', ops[1]):
                n = owner(x.address)
                if rx is None or rx.search(n): print(f'{x.address:#x} {n}')
                break
