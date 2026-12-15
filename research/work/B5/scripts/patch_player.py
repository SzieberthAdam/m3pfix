# Builds research/work/B5/player_B5 from the stock player. Never touches rootfs/.
import struct,sys
src='firmware/rootfs/out/usr/project/bin/player'; dst='research/work/B5/player_B5'
d=bytearray(open(src,'rb').read())
def put(vaddr,old,new):
    o=vaddr-0x400000
    ob=bytes.fromhex(old); nb=bytes.fromhex(new)
    assert d[o:o+len(ob)]==ob,(hex(vaddr),d[o:o+len(ob)].hex())
    d[o:o+len(nb)]=nb
CLICK=int(sys.argv[1]) if len(sys.argv)>1 else 8
# P1: tap slop (sum of |dx|, |dy| since down) 2 -> CLICK
put(0x6101fc,'02004228','%02x004228'%CLICK)
put(0x610210,'02004228','%02x004228'%CLICK)
# P2 (optional): fling velocity gain 6.0 -> 18.0
if '--gain' in sys.argv: put(0xa1efac,'0000c040','00009041')
# P3 (optional): list fling clamp +-12 -> +-18
if '--clamp' in sys.argv:
    put(0x694e7c,'0d004228','13004228'); put(0x694e88,'0c000224','12000224')
    put(0x694e9c,'f4ff4228','eeff4228'); put(0x694ea8,'f4ff0224','eeff0224')
open(dst,'wb').write(d); print('wrote',dst)
