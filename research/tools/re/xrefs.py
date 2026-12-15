import sys, bisect, pickle, os
from capstone import *
from elftools.elf.elffile import ELFFile
# usage: xrefs.py <elf> <cache.pkl> name|0xaddr ...
path, cache = sys.argv[1], sys.argv[2]
f = ELFFile(open(path, 'rb'))
syms = {}; byname = {}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT'):
        syms.setdefault(s['st_value'], s.name); byname[s.name] = s['st_value']
addrs = sorted(syms)
def name(a):
    i = bisect.bisect_right(addrs, a) - 1
    return '%s+%#x' % (syms[addrs[i]], a - addrs[i]) if i >= 0 else hex(a)
if os.path.exists(cache):
    refs = pickle.load(open(cache, 'rb'))
else:
    t = f.get_section_by_name('.text')
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
    refs = {}
    regs = {}
    for addr, size, mn, op in md.disasm_lite(t.data(), t['sh_addr']):
        ops = op.split(', ')
        if mn in ('jal', 'j'):
            refs.setdefault(int(ops[0], 0), []).append((addr, mn))
        elif mn == 'lui':
            regs[ops[0]] = int(ops[1], 0) << 16
        elif mn == 'addiu' and len(ops) == 3 and ops[1] in regs:
            v = (regs[ops[1]] + int(ops[2], 0)) & 0xffffffff
            refs.setdefault(v, []).append((addr, 'ref'))
        elif mn in ('lw', 'lb', 'lbu', 'lh', 'lhu', 'sw', 'sb', 'sh') and '(' in ops[-1]:
            r = ops[-1].split('(')[1][:-1]
            if r in regs:
                v = (regs[r] + int(ops[-1].split('(')[0] or '0', 0)) & 0xffffffff
                refs.setdefault(v, []).append((addr, mn))
    pickle.dump(refs, open(cache, 'wb'))
for q in sys.argv[3:]:
    a = int(q, 16) if q.startswith('0x') else byname[q]
    print('== %s (%#x)' % (q, a))
    for at, kind in refs.get(a, []):
        print('   %x %-4s in %s' % (at, kind, name(at)))
