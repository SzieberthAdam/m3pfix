"""Build the F10 patch: folders get their real first letter in the file browser's letter bar.

Usage: python -E -P gen_folder_letters.py <stock player> <out patch.json>

sds_load_data counts directories and links (d_type 4 or 10) into data+0x134; they come first in the
list. sds_song_get_sort_code (0x5ee240) returns '#' for every index below that count, so in a folder
list the start letter, the big letter and the quick search all stay on '#'. The folder nodes do have a
real sort code: sort_by_name (0x548c48) sets node+0x28 = get_sort_code(name) for d_type 4, 8 and 10.

- 0x5ee270: `beqz $v0, 0x5ee284` (skip the folder shortcut when idx >= count) -> `b 0x5ee284`
  (always use node+0x28; the delay slot is a nop).
- 0x5ee0f0: in sds_song_quick_search, the '#' search started at data+0x134 (after the folders)
  -> `move $v0, $zero` (start at the first entry, so a folder starting with a digit is found too).
The letter searches already scan from index 0, folders included.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
EDITS = [
    (0x5ee270, '04004010', '04000010', 'sds_song_get_sort_code: b 0x5ee284 (was: beqz $v0 = idx < folder count -> "#")'),
    (0x5ee0f0, '3401428c', '21100000', 'sds_song_quick_search "#": move $v0,$zero (was: lw $v0,0x134($v0) = folder count)'),
]


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    new, edits = bytearray(img), []
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    assert img[0x5ee274 - BASE:0x5ee278 - BASE] == b'\0\0\0\0', 'delay slot not a nop'
    for va, o, n, note in EDITS:
        off = va - BASE
        assert img[off:off + 4].hex() == o, (hex(va), img[off:off + 4].hex())
        new[off:off + 4] = bytes.fromhex(n)
        for a, b in ((o, 'was'), (n, 'now')):
            ins = next(md.disasm(bytes.fromhex(a), va))
            print(f'{va:x} {b}: {ins.mnemonic} {ins.op_str}')
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': o, 'new': n, 'note': note})
    json.dump({'target': 'usr/project/bin/player', 'id': 'F10',
               'description': 'File browser letter bar: folders use their real first letter, not "#"',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
