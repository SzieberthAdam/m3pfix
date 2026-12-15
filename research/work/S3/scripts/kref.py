# find lui/addiu references to a string in a raw MIPS LE kernel image for several bases
import sys,struct,re
d=open(sys.argv[1],'rb').read()
s=d.find(sys.argv[2].encode())
print('str off',hex(s))
words=struct.unpack('<%dI'%(len(d)//4),d[:len(d)//4*4])
for base in [0x80010000,0x80000000,0x80001000,0x80100000]:
    tgt=base+s
    hi=(tgt+0x8000)>>16; lo=tgt&0xffff
    hits=[]
    for i,w in enumerate(words):
        if (w>>26)==0xf and (w&0xffff)==hi:
            rt=(w>>16)&31
            for j in range(i+1,min(i+12,len(words))):
                w2=words[j]
                if (w2>>26)==9 and ((w2>>21)&31)==rt and (w2&0xffff)==lo:
                    hits.append(hex(i*4)); break
    print(hex(base),hits[:10])
