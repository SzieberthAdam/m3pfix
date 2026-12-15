"""Call tree (jal targets, and function addresses loaded with lui/addiu) of player functions, to a depth.
Usage: python -E -P callees.py <player> <depth> <regex of names to show> func...
Shows every path from the given functions to a function whose name matches the regex."""
import sys, re, struct
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
e = ELFFile(open(sys.argv[1], 'rb')); img = open(sys.argv[1], 'rb').read()
syms = {}
for s in e.get_section_by_name('.symtab').iter_symbols():
    if s['st_info']['type'] == 'STT_FUNC' and s['st_size']: syms[s['st_value']] = (s['st_size'], s.name)
byname = {}
for a, (n, nm) in syms.items(): byname.setdefault(nm, []).append(a)
plt = e.get_section_by_name('.plt'); rel = e.get_section_by_name('.rel.plt'); dsym = e.get_section(rel['sh_link'])
slot2name = {r['r_offset']: dsym.get_symbol(r['r_info_sym']).name for r in rel.iter_relocations()}
d = plt.data(); base = plt['sh_addr']
for o in range(0, len(d) - 8, 4):
    w0, w1 = struct.unpack_from('<II', d, o)
    if w0 >> 16 == 0x3c0f and w1 >> 16 == 0x8df9:
        hi = w0 & 0xffff; lo = w1 & 0xffff
        slot = ((hi << 16) + (lo - 0x10000 if lo & 0x8000 else lo)) & 0xffffffff
        if slot in slot2name: syms[base + o] = (16, '@' + slot2name[slot])
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
cache = {}
def callees(a):
    if a in cache: return cache[a]
    n, nm = syms[a]; out = []
    if nm.startswith('@'): cache[a] = out; return out
    lui = {}
    for x in md.disasm(img[a - 0x400000:a - 0x400000 + n], a):
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic == 'jal':
            t = int(ops[0], 16)
            if t in syms: out.append((x.address, t, 'jal'))
        elif x.mnemonic == 'lui': lui[ops[0]] = int(ops[1], 0) << 16
        elif x.mnemonic == 'addiu' and len(ops) == 3 and ops[1] in lui:
            t = (lui[ops[1]] + int(ops[2], 0)) & 0xffffffff
            if t in syms and t != a: out.append((x.address, t, 'ptr'))
    cache[a] = out; return out
depth = int(sys.argv[2]); rx = re.compile(sys.argv[3])
def walk(a, path, k):
    for at, t, kind in callees(a):
        nm = syms[t][1]
        if rx.search(nm): print('  ' + ' -> '.join(path + [f'{nm}({kind}@{at:#x})']))
        elif k < depth and t not in [p for p in path]: walk(t, path + [f'{nm}@{at:#x}'], k + 1)
for f in sys.argv[4:]:
    for a in ([int(f, 16)] if f.startswith('0x') else byname.get(f, [])):
        print(f'== {syms[a][1]} {a:#x}'); walk(a, [], 1)
