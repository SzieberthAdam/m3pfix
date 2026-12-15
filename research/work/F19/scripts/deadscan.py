"""List functions at or above a VA that nothing calls, branches to, addresses (lui/addiu) or stores a pointer to.
Usage: deadscan.py <elf> <lo> <hi> [regex]"""
import sys, re, bisect
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
f = open(sys.argv[1], 'rb'); e = ELFFile(f); img = open(sys.argv[1], 'rb').read()
lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
rx = re.compile(sys.argv[4]) if len(sys.argv) > 4 else None
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_size'])
starts = [x[0] for x in funcs]
def owner(a):
    k = bisect.bisect_right(starts, a) - 1
    return funcs[k] if k >= 0 and a < funcs[k][0] + funcs[k][1] else None
t = e.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
refs = {}
last = {}
for x in md.disasm(t.data(), t['sh_addr']):
    ops = [o.strip() for o in x.op_str.split(',')]
    tgt = None
    if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
        tgt = int(ops[-1], 16)
    elif x.mnemonic == 'lui':
        last[ops[0]] = (int(ops[1], 0) << 16, x.address)
    elif x.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last and x.address - last[ops[1]][1] < 64:
        b = last[ops[1]][0]; v = int(ops[2], 0)
        tgt = (b | v) if x.mnemonic == 'ori' else (b + v) & 0xffffffff
    if tgt is not None:
        o = owner(tgt)
        if o and o[0] >= lo and o[0] < hi and owner(x.address) != o:
            refs.setdefault(o[0], []).append(hex(x.address))
for p in e.iter_segments():
    if p['p_type'] != 'PT_LOAD': continue
    for k in range(p['p_offset'], p['p_offset'] + p['p_filesz'] - 3, 4):
        v = int.from_bytes(img[k:k + 4], 'little')
        if lo <= v < hi:
            o = owner(v)
            if o and o[0] == v and not (o[0] - 0x400000 <= k < o[0] + o[1] - 0x400000):
                refs.setdefault(o[0], []).append('ptr@' + hex(k + 0x400000 if k < 0x6c8640 else k))
for a, n, name in funcs:
    if lo <= a < hi and (rx is None or rx.search(name)):
        print(f'{a:#x} {n:5d} {name:40s} {"DEAD" if a not in refs else " ".join(refs[a][:4])}')
