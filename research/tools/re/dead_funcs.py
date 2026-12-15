"""List functions of the player that nothing refers to: candidates for code caves.

Usage: python -E -P dead_funcs.py <elf> [min_size] [lo hi]

A function counts as unreferenced when its start address is not the target of any jal/j/branch in .text, not built by
a lui + addiu/ori pair, and not stored as a 32-bit word anywhere in the loaded segments (callback tables, vtables).
Check a candidate with xrefs.py and ptr.py, and against the code cave table in research/HANDOFF.md, before using it:
a function reached only through a computed pointer would not show up here.
"""
import re
import sys

from capstone import Cs, CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32
from elftools.elf.elffile import ELFFile

path = sys.argv[1]
min_size = int(sys.argv[2], 0) if len(sys.argv) > 2 else 64
lo_lim, hi_lim = (int(sys.argv[3], 0), int(sys.argv[4], 0)) if len(sys.argv) > 4 else (0, 1 << 32)
elf = ELFFile(open(path, 'rb'))
data = open(path, 'rb').read()
funcs = [(s.entry['st_value'], s.entry['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
         if s['st_info']['type'] == 'STT_FUNC' and s.entry['st_value'] and s.entry['st_size'] >= min_size
         and lo_lim <= s.entry['st_value'] < hi_lim]
starts = {a for a, _, _ in funcs}
refs = set()
text = elf.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
md.skipdata = True
last = {}
for ins in md.disasm(text.data(), text['sh_addr']):
    ops = [o.strip() for o in ins.op_str.split(',')]
    if ins.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
        refs.add(int(ops[-1], 16))
    elif ins.mnemonic == 'lui':
        last[ops[0]] = int(ops[1], 0) << 16
    elif ins.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last:
        v = int(ops[2], 0)
        refs.add((last[ops[1]] | v) if ins.mnemonic == 'ori' else (last[ops[1]] + v) & 0xffffffff)
for seg in elf.iter_segments():
    if seg['p_type'] != 'PT_LOAD':
        continue
    off, size = seg['p_offset'], seg['p_filesz']
    for k in range(off, off + size - 3, 4):
        v = int.from_bytes(data[k:k + 4], 'little')
        if v in starts:
            refs.add(v)
dead = sorted((a, n, s) for a, n, s in funcs if a not in refs)
for a, n, s in dead:
    print(f'{a:#x} {n:5d} {s}')
print(f'{len(dead)} unreferenced functions of at least {min_size} bytes')
