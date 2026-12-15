"""Find accesses to a field of list_service (the global at 0xaf1140): lw r,0x1140(lui 0xaf) then a load/store/addiu
with the given offset on r within a few instructions.  Usage: lsfield.py <elf> <off> [<off>...]"""
import sys, bisect
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb'))
offs = {int(x, 0) for x in sys.argv[2:]}
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_size'])
starts = [f[0] for f in funcs]
def owner(a):
    k = bisect.bisect_right(starts, a) - 1
    return funcs[k][2] if k >= 0 else '?'
t = e.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
ins = list(md.disasm(t.data(), t['sh_addr']))
for k, x in enumerate(ins):
    if x.mnemonic == 'lw' and x.op_str.endswith('0x1140($v0)') or (x.mnemonic == 'lw' and '0x1140(' in x.op_str):
        if k and ins[k-1].mnemonic == 'lui' and ins[k-1].op_str.endswith('0xaf'):
            r = x.op_str.split(',')[0]
            for y in ins[k+1:k+5]:
                ops = [o.strip() for o in y.op_str.split(',')]
                hit = None
                if y.mnemonic in ('lw', 'sw', 'lbu', 'sb', 'lb') and ops[-1] in [f'{o:#x}({r})' if o else f'({r})' for o in offs]:
                    hit = y
                elif y.mnemonic == 'addiu' and len(ops) == 3 and ops[1] == r and int(ops[2], 0) in offs:
                    hit = y
                if hit:
                    print(f'{hit.address:#x} {owner(hit.address):32s} {hit.mnemonic} {hit.op_str}')
                    break
                if ops and ops[0] == r and y.mnemonic not in ('sw', 'sb'):
                    break
