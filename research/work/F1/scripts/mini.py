"""Compact pseudo-code of player functions: register expressions are folded inside a basic block.
Usage: python -E -P mini.py <elf> <func|0xADDR:SIZE>...   (logging boilerplate becomes LOG lines)"""
import bisect, re, struct, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
path = sys.argv[1]; f = ELFFile(open(path, 'rb')); raw = open(path, 'rb').read()
segs = [(s['p_vaddr'], s['p_offset'], s['p_filesz']) for s in f.iter_segments() if s['p_type'] == 'PT_LOAD']
def v2o(v):
    for va, off, sz in segs:
        if va <= v < va + sz: return off + v - va
syms, byname = {}, {}
for s in f.get_section_by_name('.symtab').iter_symbols():
    if s['st_value'] and s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT'):
        syms.setdefault(s['st_value'], s.name); byname.setdefault(s.name, (s['st_value'], s['st_size']))
plt = f.get_section_by_name('.plt'); rel = f.get_section_by_name('.rel.plt'); ds = f.get_section(rel['sh_link'])
slot = {r['r_offset']: ds.get_symbol(r['r_info_sym']).name for r in rel.iter_relocations()}
d = plt.data()
for o in range(0, len(d) - 16, 4):
    w0, w1 = struct.unpack_from('<II', d, o)
    if w0 >> 16 == 0x3c0f and w1 >> 16 == 0x8df9:
        lo = w1 & 0xffff; a = ((w0 & 0xffff) << 16) + (lo - 0x10000 if lo & 0x8000 else lo)
        if a in slot: syms[plt['sh_addr'] + o] = slot[a]
addrs = sorted(syms)
gp = struct.unpack_from('<I', f.get_section_by_name('.reginfo').data(), 20)[0]
def name(a):
    if a in syms: return syms[a]
    i = bisect.bisect_right(addrs, a) - 1
    return '%s+%#x' % (syms[addrs[i]], a - addrs[i]) if i >= 0 and a - addrs[i] < 0x4000 else hex(a)
def cstr(v):
    o = v2o(v)
    if o is None: return None
    e = raw.find(b'\0', o, o + 200); s = raw[o:e]
    return s.decode() if e > o + 1 and all(32 <= c < 127 or c in (9, 10) for c in s) else None
def val(v):
    s = cstr(v)
    if s: return repr(s)
    if 0x400000 <= v < 0xb2a000: return '&' + name(v) + ('' if 0xa00000 > v else f'[{v:x}]')
    return hex(v)
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
VOL = ['$v0', '$v1', '$a0', '$a1', '$a2', '$a3', '$t0', '$t1', '$t2', '$t3', '$t4', '$t5', '$t6', '$t7', '$t8', '$t9'] + ['$f%d' % i for i in range(20)]
LOGF = ('stderr', 'fprintf', 'fputc', 'fwrite', 'get_log_file', 'get_cur_date', 'pthread_self', 'fputs')
def run(fn):
    if fn.startswith('0x'): a, sz = (int(x, 0) for x in fn.split(':'))
    else: a, sz = byname[fn]
    o = v2o(a); code = []
    for k in range(0, sz, 4):
        i = next(md.disasm(raw[o + k:o + k + 4], a + k), None); code.append((a + k, i))
    tg = set()
    for x, i in code:
        if i and i.mnemonic[0] in 'bj' and i.mnemonic not in ('break', 'jalr', 'jr', 'jal'):
            try: tg.add(int(i.op_str.split(', ')[-1], 0))
            except ValueError: pass
    R = {}
    def g(r): return 0 if r == '$zero' else R.get(r, r)
    def s(v): return val(v & 0xffffffff) if isinstance(v, int) and v > 0xffff else str(v) if isinstance(v, int) else v
    def mem(op):
        m = re.match(r'(-?(?:0x)?[0-9a-f]*)\((\$\w+)\)', op); off = int(m[1] or '0', 0); b = g(m[2])
        if m[2] == '$gp':
            go = v2o(gp + off); return ('got', struct.unpack_from('<I', raw, go)[0]) if go else ('m', 'gp%+d' % off)
        if isinstance(b, int):
            t = (b + off) & 0xffffffff; return ('m', name(t) if 0xa00000 <= t < 0xb2a000 else hex(t)) if t not in syms else ('m', syms[t])
        if b == '$fp' or b == '$sp': return ('m', f'{b[1]}{off:x}')
        return ('m', f'{b}->{off:x}')
    print('====', fn, hex(a), sz)
    out = []
    def emit(x, t): out.append((x, t))
    def step(x, i):
        n = i.mnemonic; ops = i.op_str.split(', ')
        if n == 'nop': return
        if ops[0] == '$sp': emit(x, i.mnemonic + ' ' + i.op_str); return
        if n == 'lui': R[ops[0]] = (int(ops[1], 0) & 0xffff) << 16; return
        if n in ('sw', 'sh', 'sb', 'swc1', 'sdc1'):
            k, m = mem(ops[1]); emit(x, f'{m}{"" if n in("sw","swc1") else "."+n[1]} = {s(g(ops[0]))}'); return
        if n in ('lw', 'lh', 'lhu', 'lb', 'lbu', 'lwc1', 'ldc1', 'lwl', 'lwr'):
            k, m = mem(ops[1]); R[ops[0]] = m if k == 'got' else f'[{m}]' + ('' if n in ('lw', 'lwc1') else '.' + n[1:]); return
        if n == 'move': R[ops[0]] = '$fp' if ops[0] == '$fp' and ops[1] == '$sp' else g(ops[1]); return
        if n == 'mtc1': R[ops[1]] = g(ops[0]); return
        if n == 'mfc1': R[ops[0]] = g(ops[1]); return
        if n in ('addiu', 'ori') and len(ops) == 3:
            b = g(ops[1]); v = int(ops[2], 0)
            if isinstance(b, int): R[ops[0]] = b + v if n == 'addiu' else b | v
            else: R[ops[0]] = f'({b}{v:+#x})' if n == 'addiu' else f'({b}|{v:#x})'
            return
        if n in ('c.lt.s', 'c.le.s', 'c.eq.s', 'c.lt.d', 'c.le.d', 'c.eq.d') or n.startswith('mult') or n.startswith('div') and len(ops) == 2 or n.startswith('madd'):
            emit(x, n + ' ' + ', '.join(s(g(p)) for p in ops)); return
        if ops and ops[0].startswith('$'):
            e = f'{n}({", ".join(s(g(p)) if p.startswith("$") else p for p in ops[1:])})'
            if len(e) > 160: emit(x, f'{ops[0]} = {e}'); e = ops[0]
            R[ops[0]] = e; return
        emit(x, n + ' ' + i.op_str)
    k = 0
    while k < len(code):
        x, i = code[k]
        if x in tg: R.clear(); emit(x, f'L{x:x}:')
        if i is None: emit(x, '?'); k += 1; continue
        n = i.mnemonic; ops = i.op_str.split(', ')
        if n in ('jal', 'jalr', 'bal'):
            t = s(g(ops[-1])) if n == 'jalr' else name(int(ops[-1], 0))
            if isinstance(t, int): t = name(t)
            if k + 1 < len(code) and code[k + 1][1]: step(*code[k + 1])
            args = [g(r) for r in ('$a0', '$a1', '$a2', '$a3')]
            while args and args[-1] in ('$a0', '$a1', '$a2', '$a3'): args.pop()
            fa = ' f12=%s' % s(R['$f12']) if '$f12' in R else ''
            emit(x, f'CALL {t}({", ".join(s(q) for q in args)}){fa}')
            for r in VOL: R.pop(r, None)
            R['$v0'] = f'r_{x & 0xfffff:x}'
            k += 2; continue
        if n[0] == 'b' and n != 'break' or n in ('j', 'jr'):
            c = ' '.join(s(g(p)) if p.startswith('$') else p.replace('0x', 'L') for p in ops)
            if k + 1 < len(code) and code[k + 1][1]: step(*code[k + 1])
            emit(x, f'{n} {c}'); k += 2
            if n in ('b', 'j', 'jr'): R.clear()
            continue
        step(x, i); k += 1
    # squash logs
    log = None
    for x, t in out:
        m = re.search(r"CALL (fwrite|fputs|fprintf|puts|printf)\((.*)", t)
        if m:
            q = re.findall(r"'((?:[^'\\]|\\.)*)'", m[2])
            if q and '[D]:' not in q[0] and q[0] != log: print(f'{x:x}: LOG {m[2]}'); log = q[0]
            continue
        if 'CALL ' in t and any(l in t for l in LOGF): continue
        if re.match(r's[12][0-9a-f] = ', t) and re.search(r'->(14|10|18|8|4|0)\]|r_|new_play|fp', t): continue
        if 'get_cur' in t or '[stderr' in t: continue
        if re.match(r'f\w+ = .*(r_\w+|\[f\w+\]->(0|4|8|10|14|18)\]|\+0x76c\)|->10\]\+0x1\))$', t) and 'CALL' not in t and 0: continue
        print(f'{x:x}: {t}')
for fn in sys.argv[2:]: run(fn)
