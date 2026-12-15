"""N2: apply the 'mass_storage,adb' patch to a stock player and show every edited region before/after.
Usage: python -E -P apply_check.py <stock player> <output path>
Reads ../patch.json (next to this script's folder), checks every orig, writes the patched copy, prints
capstone MIPS32 LE disassembly for code edits and a hex/ASCII view for data edits, plus both MD5s."""
import sys, os, json, hashlib
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

src, dst = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))
patch = json.load(open(os.path.join(here, '..', 'patch.json')))
data = bytearray(open(src, 'rb').read())
stock = bytes(data)
print('stock md5  ', hashlib.md5(stock).hexdigest(), '(expected %s)' % patch['stock_md5'])
if hashlib.md5(stock).hexdigest() != patch['stock_md5']:
    sys.exit('stock MD5 mismatch')

md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
TEXT_LO, TEXT_HI = 0x418c90, 0x418c90 + 0x5decf0  # .text


def show(buf, va, off, n, code):
    if code:  # two instructions of context on each side
        a = va - 8
        for i in md.disasm(bytes(buf[off - 8: off + n + 8]), a):
            mark = '>' if va <= i.address < va + n else ' '
            print('   %s %08x: %s  %-8s %s' % (mark, i.address, i.bytes.hex(), i.mnemonic, i.op_str))
    else:
        lo = off & ~15
        hi = (off + n + 15) & ~15
        for o in range(lo, hi, 16):
            row = bytes(buf[o:o + 16])
            print('     %08x: %-47s %s' % (va - off + o, row.hex(' '),
                                           ''.join(chr(c) if 32 <= c < 127 else '.' for c in row)))


for e in patch['edits']:
    va, off = int(e['va'], 16), int(e['file_offset'], 16)
    orig, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
    assert len(orig) == len(new), e
    if bytes(data[off:off + len(orig)]) != orig:
        sys.exit('orig mismatch at %s: %s' % (e['va'], data[off:off + len(orig)].hex()))
    code = TEXT_LO <= va < TEXT_HI
    print('\n== %s (file %s, %d bytes): %s' % (e['va'], e['file_offset'], len(orig), e['note']))
    print('  before:')
    show(data, va, off, len(orig), code)
    data[off:off + len(new)] = new
    print('  after:')
    show(data, va, off, len(new), code)

open(dst, 'wb').write(data)
h = hashlib.md5(data).hexdigest()
print('\npatched md5', h, '(patch.json says %s)' % patch['patched_md5'])
print('written to', dst)
