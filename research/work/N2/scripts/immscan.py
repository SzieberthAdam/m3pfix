"""Find every .text instruction whose 16-bit immediate equals the low half of a target VA
(addiu/ori/lw/sw/lb/... forms) and print it with the preceding lui in a small window.
Usage: immscan.py <elf> <va> [<va>...]"""
import sys, struct
from elftools.elf.elffile import ELFFile
p = sys.argv[1]; raw = open(p, 'rb').read(); f = ELFFile(open(p, 'rb'))
t = f.get_section_by_name('.text'); a0, o0, n = t['sh_addr'], t['sh_offset'], t['sh_size']
words = struct.unpack_from('<%dI' % (n // 4), raw, o0)
WIN = 400
for arg in sys.argv[2:]:
    va = int(arg, 16); lo = va & 0xffff; hi = ((va + 0x8000) >> 16) & 0xffff
    hits = 0
    for i, w in enumerate(words):
        if (w & 0xffff) != lo: continue
        op = w >> 26
        if op in (0x09, 0x0d, 0x23, 0x2b, 0x20, 0x24, 0x21, 0x25, 0x28, 0x29):
            # look back 12 instructions for lui with matching hi
            ok = any((words[j] >> 26) == 0x0f and (words[j] & 0xffff) in (hi, va >> 16) for j in range(max(0, i - WIN), i))
            if ok:
                hits += 1; print(arg, hex(a0 + 4 * i), hex(w))
    print(arg, 'hits', hits)
