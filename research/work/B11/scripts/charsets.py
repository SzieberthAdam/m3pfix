from elftools.elf.elffile import ELFFile
import struct
f=open('firmware/rootfs/out/usr/project/bin/player','rb');e=ELFFile(f)
def rd(a,n):
    for s in e.iter_sections():
        if s['sh_addr'] and s['sh_addr']<=a<s['sh_addr']+s['sh_size'] and s['sh_type']!='SHT_NOBITS':
            f.seek(s['sh_offset']+a-s['sh_addr']);return f.read(n)
d=rd(0xade538,504)
for i in range(21):print(i,d[i*24:i*24+24].split(b'\0')[0])
