"""Disassemble the M3 Pro kernel (research/work/clock/vmlinux.bin, base 0x80010000) with /proc/kallsyms names.

Usage: python -E -P kdis.py <func name | 0xADDR:SIZE> ...   (vmlinux.bin and kallsyms.txt are git-ignored copies:
the kernel is FiiO's; unpack it from firmware/reassembled/xImage, gzip at offset 16480)
"""
import bisect, os, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
here = os.path.dirname(os.path.abspath(__file__))
BASE = 0x80010000
v = open(os.path.join(here, 'vmlinux.bin'), 'rb').read()
syms = []
for line in open(os.path.join(here, 'kallsyms.txt'), encoding='latin-1'):
    p = line.split()
    if len(p) >= 3 and p[1].lower() in 'tdbr':
        syms.append((int(p[0], 16), p[2]))
syms.sort()
addrs = [a for a, _ in syms]
def name(a):
    i = bisect.bisect_right(addrs, a) - 1
    return f'{syms[i][1]}+{a - syms[i][0]:#x}' if i >= 0 and a - syms[i][0] < 0x10000 else ''
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
for arg in sys.argv[1:]:
    if ':' in arg:
        a, n = arg.split(':'); a, n = int(a, 16), int(n, 16)
    else:
        i = [k for k, (_, s) in enumerate(syms) if s == arg][0]
        a, n = syms[i][0], syms[i + 1][0] - syms[i][0]
    print(f'==== {arg} @ {a:#x} ({n} bytes)')
    hi = {}
    for ins in md.disasm(v[a - BASE:a - BASE + n], a):
        c = ''
        ops = [o.strip() for o in ins.op_str.split(',')]
        if ins.mnemonic in ('jal', 'j') and ops[-1].startswith('0x'):
            c = name(int(ops[-1], 16))
        if ins.mnemonic == 'lui':
            hi[ops[0]] = int(ops[1], 0) << 16
        elif ins.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in hi:
            t = (hi[ops[1]] + (int(ops[2], 0) if ins.mnemonic == 'addiu' else 0)) & 0xffffffff
            if ins.mnemonic == 'ori': t = hi[ops[1]] | int(ops[2], 0)
            o = t - BASE
            if 0 <= o < len(v):
                s = v[o:o + 60].split(b'\0')[0]
                if len(s) >= 4 and all(32 <= x < 127 or x in (9, 10) for x in s):
                    c = repr(s.decode())
                elif name(t): c = name(t)
        print(f'{ins.address:x}: {ins.mnemonic:8} {ins.op_str:30} {("; " + c) if c else ""}')
