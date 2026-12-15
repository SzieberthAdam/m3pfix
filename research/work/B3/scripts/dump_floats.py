"""Dump float32/int32/double values at virtual addresses of an ELF: dump_floats.py <elf> <f|i|d> <0xaddr> <count> [cols]"""
import sys, struct
from elftools.elf.elffile import ELFFile

def read(elf, addr, n):
    for seg in elf.iter_segments():
        if seg['p_type'] == 'PT_LOAD' and seg['p_vaddr'] <= addr < seg['p_vaddr'] + seg['p_filesz']:
            off = addr - seg['p_vaddr'] + seg['p_offset']
            elf.stream.seek(off)
            return elf.stream.read(n)
    raise SystemExit('address not in file: %x' % addr)

path, kind, addr, cnt = sys.argv[1], sys.argv[2], int(sys.argv[3], 16), int(sys.argv[4])
cols = int(sys.argv[5]) if len(sys.argv) > 5 else 10
with open(path, 'rb') as f:
    elf = ELFFile(f)
    sz = 8 if kind == 'd' else 4
    data = read(elf, addr, cnt * sz)
    vals = struct.unpack('<%d%s' % (cnt, kind), data)
    for r in range(0, cnt, cols):
        print('%08x: ' % (addr + r * sz) + ' '.join(('%10.4f' % v if kind != 'i' else '%10d' % v) for v in vals[r:r + cols]))
