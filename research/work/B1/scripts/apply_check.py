"""Apply research/work/B1/patch.json to a stock player and list every edited region before and after.

Usage: python -E -P apply_check.py <stock player> <out file> [patch.json]
"""
import hashlib, json, os, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

stock, out = sys.argv[1], sys.argv[2]
spec = json.load(open(sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(__file__), '..', 'patch.json')))
img = bytearray(open(stock, 'rb').read())
assert hashlib.md5(img).hexdigest() == spec['stock_md5'], 'not the stock FW1.1.1 player'
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
for e in spec['edits']:
    off, va = int(e['file_offset'], 16), int(e['va'], 16)
    orig, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
    assert img[off:off + len(orig)] == orig, f'orig mismatch at {e["va"]}'
    img[off:off + len(new)] = new
    print(f'== {e["va"]}: {e["note"]}')
    b = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(orig, va)]
    a = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(new, va)]
    for k in range(max(len(a), len(b))):
        print(f'  {va + 4 * k:x}: {b[k] if k < len(b) else "":34} -> {a[k] if k < len(a) else ""}')
md5 = hashlib.md5(img).hexdigest()
assert md5 == spec['patched_md5'], md5
open(out, 'wb').write(img)
print('patched md5', md5, '->', out)
