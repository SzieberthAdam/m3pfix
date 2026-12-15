"""List code that reads list_service+0xc (the play list directory) shortly after loading list_service (0xaf1140)."""
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
elf = ELFFile(open(sys.argv[1], 'rb'))
text = elf.get_section_by_name('.text')
code = text.data(); base = text['sh_addr']
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
syms = sorted((s['st_value'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type'] == 'STT_FUNC' and s['st_value'])
import bisect
def fn(a):
    i = bisect.bisect_right([x[0] for x in syms], a) - 1
    return '%s+0x%x' % (syms[i][1], a - syms[i][0])
ins = list(md.disasm(code, base))
off = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0xc
for i, x in enumerate(ins):
    if x.mnemonic == 'lw' and x.op_str.endswith('0x1140($v0)') or (x.mnemonic == 'lw' and '0x1140(' in x.op_str):
        reg = x.op_str.split(',')[0]
        for y in ins[i+1:i+4]:
            if y.mnemonic in ('lw', 'addiu') and y.op_str.endswith('0x%x(%s)' % (off, reg)) or (y.mnemonic == 'addiu' and y.op_str.endswith(', %s, 0x%x' % (reg, off))):
                print('%x %s  %s %s' % (y.address, fn(y.address), y.mnemonic, y.op_str))
