"""Apply research/work/<ID>/patch.json to a stock player and show every edited region before/after.
Usage: python -E -P apply_check.py <stock player> <output path> [--with-optional]
Reads ../patch.json (next to this script's folder), checks the stock MD5 and every orig, refuses edits that
touch the B11 bytes, writes the patched copy, prints capstone MIPS32 LE disassembly of each edited region
(two instructions of context on each side) and the resulting MD5.
--with-optional also applies "optional_edits" (if the patch has any) and compares with "patched_md5_with_optional"."""
import sys, os, json, hashlib
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

args = [a for a in sys.argv[1:] if not a.startswith('--')]
with_opt = '--with-optional' in sys.argv
src, dst = args[0], args[1]
here = os.path.dirname(os.path.abspath(__file__))
patch = json.load(open(os.path.join(here, '..', 'patch.json')))
data = bytearray(open(src, 'rb').read())
h0 = hashlib.md5(data).hexdigest()
print('stock md5  ', h0, '(expected %s)' % patch['stock_md5'])
if h0 != patch['stock_md5']:
    sys.exit('stock MD5 mismatch')

# B11 bytes on the owner's device (file offsets): 4-byte code patch at VA 0x53a21c, 504-byte charsets table at VA 0xade538
B11 = [(0x13a21c, 0x13a220), (0x6ce538, 0x6ce538 + 504)]


def va2off(va):
    if 0x400000 <= va < 0x400000 + 0x6c8640:
        return va - 0x400000
    if 0xad9000 <= va < 0xad9000 + 0x17f0c:
        return va - 0xad9000 + 0x6c9000
    raise ValueError(hex(va))


md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)


def show(buf, va, off, n):
    for i in md.disasm(bytes(buf[off - 8: off + n + 8]), va - 8):
        mark = '>' if va <= i.address < va + n else ' '
        print('   %s %08x: %s  %-8s %s' % (mark, i.address, i.bytes.hex(), i.mnemonic, i.op_str))


edits = list(patch['edits'])
if with_opt:
    edits += patch.get('optional_edits', [])
for e in edits:
    va, off = int(e['va'], 16), int(e['file_offset'], 16)
    orig, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
    assert len(orig) == len(new), e
    assert va2off(va) == off, ('va/offset mismatch', e)
    for lo, hi in B11:
        assert off + len(orig) <= lo or off >= hi, ('overlaps B11 bytes', e)
    if bytes(data[off:off + len(orig)]) != orig:
        sys.exit('orig mismatch at %s: %s' % (e['va'], data[off:off + len(orig)].hex()))
    print('\n== %s (file %s, %d bytes): %s' % (e['va'], e['file_offset'], len(orig), e['note']))
    print('  before:')
    show(data, va, off, len(orig))
    data[off:off + len(new)] = new
    print('  after:')
    show(data, va, off, len(new))

open(dst, 'wb').write(data)
h = hashlib.md5(data).hexdigest()
want = patch.get('patched_md5_with_optional') if with_opt else patch['patched_md5']
print('\npatched md5', h, '(patch.json says %s)' % want)
print('differing bytes:', sum(a != b for a, b in zip(open(src, 'rb').read(), data)))
print('written to', dst)
