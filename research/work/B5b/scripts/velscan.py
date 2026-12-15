"""List every touch handler (type-2 aware) and how it uses the raw a1/a2 values (fling velocity).

Usage: python -E -P velscan.py <stock player>

For each function that spills a1..a3 to N($fp) and compares a3 with 2, print every load of the
a1/a2 slot that is NOT fed to unpackage_touch_xy/repackage (i.e. used as a raw number), with the
next instruction, so exact-zero tests (bnez/beqz) and thresholds (slti) are visible.
"""
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

UNPACK = 0x610c84

def main():
    f = open(sys.argv[1], 'rb'); elf = ELFFile(f)
    text = elf.get_section_by_name('.text'); base, data = text['sh_addr'], text.data()
    syms = sorted({(s['st_value'], s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
                   if s['st_info']['type'] == 'STT_FUNC' and s['st_size'] and base <= s['st_value'] < base + len(data)})
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for va, size, name in syms:
        ins = list(md.disasm(data[va - base: va - base + size], va))
        slots = {}
        for i in ins[:16]:
            if i.mnemonic == 'sw' and i.op_str.endswith('($fp)') and i.op_str.split(',')[0] in ('$a1', '$a2', '$a3'):
                slots[i.op_str.split(',')[0]] = i.op_str.split(', ')[1]
        if len(slots) < 3:
            continue
        if not any(ins[k].mnemonic == 'lw' and ins[k].op_str.endswith(slots['$a3']) and
                   any(x.mnemonic == 'addiu' and x.op_str.endswith('$zero, 2') for x in ins[k + 1:k + 3])
                   for k in range(len(ins))):
            continue
        uses = []
        for k, i in enumerate(ins[:-3]):
            if i.mnemonic == 'lw' and i.op_str.split(', ')[1] in (slots['$a1'], slots['$a2']):
                if any(x.mnemonic == 'jal' for x in ins[k + 1:k + 2]) or i.op_str.startswith('$a'):
                    continue   # argument to a call (unpackage, dispatch, ...)
                n = ins[k + 1]
                uses.append(f'{i.address:#x} {"a1" if i.op_str.endswith(slots["$a1"]) else "a2"}: {n.mnemonic} {n.op_str}')
        print(f'{name} @ {va:#x}' + ('' if uses else '  (no raw use)'))
        for u in uses:
            print('    ' + u)

main()
