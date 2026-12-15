"""For every create_*_data_set: the function pointers it stores and at which offsets (lui/addiu v1; sw v1,off(v0)).
Usage: python -E -P vtables.py <player>"""
import sys, re, bisect
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
e = ELFFile(open(sys.argv[1], 'rb'))
syms = [(s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
        if s['st_info']['type'] == 'STT_FUNC' and s['st_size']]
byaddr = {a: n for a, _, n in syms}
img = open(sys.argv[1], 'rb').read()
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
rx = re.compile(sys.argv[2] if len(sys.argv) > 2 else r'^create_.*data_set$')
for a, n, name in sorted(syms):
    if not rx.search(name): continue
    print(f'== {name} {a:#x}')
    lui = {}; val = {}; base = None
    for x in md.disasm(img[a - 0x400000:a - 0x400000 + n], a):
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic == 'lui': lui[ops[0]] = int(ops[1], 0) << 16
        elif x.mnemonic == 'addiu' and ops[1] in lui:
            val[ops[0]] = (lui[ops[1]] + int(ops[2], 0)) & 0xffffffff
        elif x.mnemonic == 'lw' and ops[1].endswith('($fp)'):
            base = ops[1]; val.pop(ops[0], None)
            cur_base = ops[1]
            lui.pop(ops[0], None)
            val[ops[0] + '@'] = ops[1]
        elif x.mnemonic == 'sw':
            m = re.fullmatch(r'(-?0x[0-9a-f]+|\d+)\((\$\w+)\)', ops[1])
            if m and ops[0] in val and val[ops[0]] in byaddr:
                print(f'   {x.address:#x}  {val[m.group(2)+"@"] if m.group(2)+"@" in val else m.group(2)}+{m.group(1):6} = {byaddr[val[ops[0]]]}')
