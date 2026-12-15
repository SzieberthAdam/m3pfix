"""Find PIC-style `bal`/`jal` calls to the given addresses in every function of the player.
usage: balrefs.py <elf> <0xaddr> ..."""
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

elf = ELFFile(open(sys.argv[1], 'rb'))
text = elf.get_section_by_name('.text'); tb = text.data(); ta = text['sh_addr']
want = {int(a, 0) for a in sys.argv[2:]}
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
syms = sorted((s['st_value'], s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
              if s['st_info']['type'] == 'STT_FUNC' and s['st_size'] > 0)
for a, sz, nm in syms:
    if not (ta <= a < ta + len(tb)):
        continue
    for i in md.disasm(tb[a - ta:a - ta + sz], a):
        if i.mnemonic in ('bal', 'jal') and int(i.op_str, 0) in want:
            print(f'{i.address:#x} {nm}+{i.address - a:#x} {i.mnemonic} {i.op_str}')
