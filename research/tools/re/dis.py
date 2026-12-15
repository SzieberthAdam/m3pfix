import sys, re, struct, bisect
from capstone import *
from elftools.elf.elffile import ELFFile

path = sys.argv[1]
f = ELFFile(open(path, 'rb'))
raw = open(path, 'rb').read()
segs = [(s['p_vaddr'], s['p_offset'], s['p_filesz']) for s in f.iter_segments() if s['p_type'] == 'PT_LOAD']
def v2o(v):
    for va, off, sz in segs:
        if va <= v < va + sz: return off + v - va
    return None
syms = {}
byname = {}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT'):
        syms.setdefault(s['st_value'], s.name); byname[s.name] = (s['st_value'], s['st_size'])
addrs = sorted(syms)
def name(a):
    if a in syms: return syms[a]
    i = bisect.bisect_right(addrs, a) - 1
    return '%s+%#x' % (syms[addrs[i]], a - addrs[i]) if i >= 0 else hex(a)
def cstr(v):
    o = v2o(v)
    if o is None: return None
    e = raw.find(b'\0', o, o + 200)
    s = raw[o:e]
    if e > o and all(32 <= c < 127 or c in (9, 10) for c in s): return s.decode()
    return None
# GP for PIC code
gp = None
ri = f.get_section_by_name('.reginfo')
if ri: gp = struct.unpack_from('<I', ri.data(), 20)[0]
got = f.get_section_by_name('.got')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
for fn in sys.argv[2:]:
    if fn.startswith('0x'):  # 0xADDR:SIZE
        a, sz = (int(x, 0) for x in fn.split(':'))
    else:
        a, sz = byname[fn]
    o = v2o(a)
    print('==== %s @ %#x (%d bytes)' % (fn, a, sz))
    regs = {}
    for i in md.disasm(raw[o:o + sz], a):
        ops = i.op_str.split(', ')
        note = ''
        if i.mnemonic == 'lui': regs[ops[0]] = int(ops[1], 0) << 16
        elif i.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in regs:
            v = (regs[ops[1]] + int(ops[2], 0)) & 0xffffffff if i.mnemonic == 'addiu' else regs[ops[1]] | int(ops[2], 0)
            s = cstr(v); note = repr(s) if s else name(v)
            regs[ops[0]] = v
        elif i.mnemonic == 'lw' and '($gp)' in i.op_str and gp:
            off = int(ops[1].split('(')[0], 0); ga = gp + off
            go = v2o(ga)
            if go is not None:
                t = struct.unpack_from('<I', raw, go)[0]; s = cstr(t)
                note = repr(s) if s else name(t)
                regs[ops[0]] = t
        elif i.mnemonic in ('jal', 'j', 'b', 'bal'):
            try: note = name(int(ops[-1], 0))
            except: pass
        elif i.mnemonic in ('lw', 'sw', 'lbu', 'sb', 'lb', 'lh', 'lhu', 'sh') and '(' in ops[-1]:
            r = ops[-1].split('(')[1][:-1]
            if r in regs:
                v = (regs[r] + int(ops[-1].split('(')[0] or '0', 0)) & 0xffffffff; note = name(v)
            if not i.mnemonic.startswith('s'): regs.pop(ops[0], None)
        elif ops and ops[0].startswith('$') and not i.mnemonic.startswith(('b', 'j', 's', 'mt')) or i.mnemonic in ('slt', 'sltu', 'slti', 'sltiu', 'sll', 'srl', 'sra', 'sllv', 'srlv', 'subu', 'sub'):
            regs.pop(ops[0], None)
        print('%x: %-8s %-30s %s' % (i.address, i.mnemonic, i.op_str, ('; ' + note) if note else ''))
