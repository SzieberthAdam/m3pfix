import zlib,sys
d=open('firmware/reassembled/xImage','rb').read()
o=d.find(b'\x1f\x8b\x08',0x4000)
print(hex(o))
k=zlib.decompressobj(31).decompress(d[o:])
open('research/work/F2/kernel.bin','wb').write(k);print(len(k))
