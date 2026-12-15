"""Apply F18 to the stock player, checking every `orig`, and print every edited region before and after.

Usage: python -E -P apply_check.py <stock player> <out patched player> [<F18 patch.json>]
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN


def main():
    stock, out = sys.argv[1], sys.argv[2]
    spec = json.load(open(sys.argv[3] if len(sys.argv) > 3 else 'research/work/F18/patch.json'))
    img = bytearray(open(stock, 'rb').read())
    assert hashlib.md5(img).hexdigest() == spec['stock_md5']
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for e in spec['edits']:
        o = int(e['file_offset'], 16); old, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
        assert img[o:o + len(old)] == old, e['va']
        img[o:o + len(new)] = new
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        b = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(old, va)]
        a = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(new, va)]
        for k in range(max(len(a), len(b))):
            print(f'  {va + 4 * k:x}: {b[k] if k < len(b) else "":32} -> {a[k] if k < len(a) else ""}')
    md5 = hashlib.md5(img).hexdigest()
    assert md5 == spec['patched_md5'], md5
    open(out, 'wb').write(img)
    print('wrote', out, 'md5', md5)


if __name__ == '__main__':
    main()
