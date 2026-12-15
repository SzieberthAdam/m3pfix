"""For every function of the CUs whose path matches a regex: list its calls (jal targets, jalr) in order.
Usage: python -E -P cu_calls.py <player> <funcs_cu.txt> <cu regex> [func regex]"""
import bisect, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
elf = ELFFile(open(sys.argv[1], 'rb'))
names = {}
for s in elf.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type'] == 'STT_FUNC' and s['st_value']:
        names.setdefault(s['st_value'], s.name)
sizes = {s['st_value']: s['st_size'] for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_info']['type'] == 'STT_FUNC'}
data = open(sys.argv[1], 'rb').read()
rows = [l.split(None, 2) for l in open(sys.argv[2])]
cur, fr = re.compile(sys.argv[3]), re.compile(sys.argv[4] if len(sys.argv) > 4 else '.')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
skip = {'get_cur_date', 'get_log_file', 'pthread_self'}
for a, n, c in rows:
    a = int(a, 16)
    if not cur.search(c) or not fr.search(n): continue
    sz = sizes.get(a, 0)
    out = []
    for x in md.disasm(data[a - 0x400000:a - 0x400000 + sz], a):
        if x.mnemonic == 'jal':
            t = int(x.op_str, 16); nm = names.get(t, hex(t))
            if t >= 0xac6b60: nm = 'libc'
            if nm not in skip and nm != 'libc': out.append(f'{x.address:x}:{nm}')
        elif x.mnemonic == 'jalr':
            out.append(f'{x.address:x}:JALR')
    print(f'{a:#x} {n} [{c.strip().split("/")[-1]}] ' + ' '.join(out))
