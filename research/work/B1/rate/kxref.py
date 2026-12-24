"""Find jal callers of kernel functions in vmlinux.bin (base 0x80010000). Usage: kxref.py name..."""
import bisect, os, struct, sys
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'clock')
BASE = 0x80010000
v = open(os.path.join(here, 'vmlinux.bin'), 'rb').read()
syms = []
for line in open(os.path.join(here, 'kallsyms.txt'), encoding='latin-1'):
    p = line.split()
    if len(p) >= 3 and p[1].lower() in 'tdbr' and len(p) == 3:
        syms.append((int(p[0], 16), p[2]))
syms.sort(); addrs = [a for a, _ in syms]; byn = {s: a for a, s in syms}
def name(a):
    i = bisect.bisect_right(addrs, a) - 1
    return f'{syms[i][1]}+{a - syms[i][0]:#x}'
tg = {byn[n]: n for n in sys.argv[1:]}
for o in range(0, len(v) - 3, 4):
    w = struct.unpack_from('<I', v, o)[0]
    if w >> 26 == 3:
        t = ((BASE + o + 4) & 0xf0000000) | ((w & 0x3ffffff) << 2)
        if t in tg: print(tg[t], hex(BASE + o), name(BASE + o))
    if w in tg: print(tg[w], 'ptr', hex(BASE + o), name(BASE + o))
