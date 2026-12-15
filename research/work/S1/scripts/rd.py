"""rd.py <elf> <0xaddr> <nwords> [s]  - dump 32-bit words at VA; with 's', deref each as C string."""
import sys
from elftools.elf.elffile import ELFFile
f = open(sys.argv[1], 'rb'); e = ELFFile(f)
def rd(va, n):
    for s in e.iter_segments():
        if s['p_type'] == 'PT_LOAD' and s['p_vaddr'] <= va < s['p_vaddr'] + s['p_filesz']:
            f.seek(s['p_offset'] + va - s['p_vaddr']); return f.read(n)
    return None
def cstr(va):
    b = rd(va, 128)
    return None if b is None else b.split(b'\0')[0].decode('latin1')
va = int(sys.argv[2], 16); n = int(sys.argv[3]); mode = sys.argv[4] if len(sys.argv) > 4 else ''
for i in range(n):
    b = rd(va + 4*i, 4)
    w = int.from_bytes(b, 'little') if b else None
    extra = ''
    if mode == 's' and w: extra = repr(cstr(w))
    print(hex(va+4*i), hex(w) if w is not None else 'bss', extra)
