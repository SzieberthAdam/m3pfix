from fontTools.ttLib import TTFont
f=TTFont('firmware/rootfs/out/usr/share/minigui/res/font/msyh.ttf',lazy=True)
print(f['name'].getDebugName(4), f['head'].unitsPerEm)
cm=f.getBestCmap()
print([ (t.platformID,t.platEncID,t.format) for t in f['cmap'].tables])
for r,(a,b) in {'Latin1':(0xC0,0xFF),'LatExtA':(0x100,0x17F)}.items():
    miss=[hex(c) for c in range(a,b+1) if c not in cm]
    print(r,'missing',miss)
for c in 'áéóæęšöőű':print(c,hex(ord(c)),ord(c) in cm)
