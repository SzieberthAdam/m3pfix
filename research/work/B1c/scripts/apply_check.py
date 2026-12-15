"""Apply B1 then B1c to the stock player, checking every `orig`, and print the edited regions.

Usage: python -E -P apply_check.py <stock player> <out patched player> [<B1 patch.json> <B1c patch.json>]
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN


def main():
    stock, out = sys.argv[1], sys.argv[2]
    b1 = sys.argv[3] if len(sys.argv) > 3 else 'research/work/B1/patch.json'
    b1c = sys.argv[4] if len(sys.argv) > 4 else 'research/work/B1c/patch.json'
    img = bytearray(open(stock, 'rb').read())
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for path in (b1, b1c):
        spec = json.load(open(path))
        for e in spec['edits']:
            o = int(e['file_offset'], 16); old, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
            assert img[o:o + len(old)] == old, (path, e['va'])
            img[o:o + len(new)] = new
            if path == b1c:
                va = int(e['va'], 16)
                print(f'== {e["va"]} ({e["note"]})')
                b = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(old, va)]
                a = [f'{x.mnemonic} {x.op_str}' for x in md.disasm(new, va)]
                for k in range(max(len(a), len(b))):
                    print(f'  {va + 4 * k:x}: {b[k] if k < len(b) else "":32} -> {a[k] if k < len(a) else ""}')
        print(path, 'applied, md5', hashlib.md5(img).hexdigest())
    want = json.load(open(b1c))['patched_md5_stock_plus_b1_plus_b1c']
    assert hashlib.md5(img).hexdigest() == want
    open(out, 'wb').write(img)
    print('wrote', out, 'md5', want)


if __name__ == '__main__':
    main()
