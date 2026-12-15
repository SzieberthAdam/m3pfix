"""Apply research/work/B8c/patch.json to a stock player and show each edited function before and after.

Usage: python -E -P apply_check.py <stock player> <output file> [patch.json]
Checks every orig, writes the patched copy, checks its MD5 against patched_md5, and disassembles
init_memory_play's tail, restore_mem_play and drop_mem_play_table before and after.
"""
import hashlib, json, os, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
REGIONS = [(0x4338e8, 0x433908, 'init_memory_play tail'), (0x433938, 0x433974, 'restore_mem_play'),
           (0x433974, 0x4339d4, 'drop_mem_play_table')]
NAMES = {0x433938: 'restore_mem_play', 0x433974: 'drop_mem_play_table', 0x483110: 'create_memory_play_tab',
         0x475018: 'get_db', 0x476130: 'release_db', 0x47647c: 'ExecSql', 0x43365c: 'load_memory_play'}
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def listing(img, lo, hi):
    for ins in md.disasm(img[lo - BASE:hi - BASE], lo):
        note = ''
        if ins.mnemonic == 'jal':
            note = '  ; ' + NAMES.get(int(ins.op_str, 16), '?')
        print(f'    {ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}{note}')


def main():
    stock, out = sys.argv[1], sys.argv[2]
    spec_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(__file__), '..', 'patch.json')
    spec = json.load(open(spec_path))
    img = open(stock, 'rb').read()
    assert hashlib.md5(img).hexdigest() == spec['stock_md5'], 'not the stock player'
    new = bytearray(img)
    for e in spec['edits']:
        off = int(e['file_offset'], 16)
        o, n = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
        assert int(e['va'], 16) - BASE == off and len(o) == len(n)
        assert img[off:off + len(o)] == o, ('orig mismatch', e['va'])
        new[off:off + len(n)] = n
    md5 = hashlib.md5(new).hexdigest()
    assert md5 == spec['patched_md5'], (md5, spec['patched_md5'])
    open(out, 'wb').write(new)
    for lo, hi, name in REGIONS:
        print(f'== {name} before')
        listing(img, lo, hi)
        print(f'== {name} after')
        listing(new, lo, hi)
    print(f'wrote {out}, md5 {md5} (matches patched_md5)')


if __name__ == '__main__':
    main()
