"""Build the F7 patch: one empty row of room below the last item of scrolling lists (FW1.1.1 player).

Usage: python -E -P gen_list_pad.py <stock player> <out patch.json>

slv_layout (0x693700) clamps the end of a scroll list view by asking the adapter for the item count
(`jalr $t9` on ctx->adapter->get_count) at 0x693d14 (is the window past the end?) and at 0x693e44
(first index = count - slots + pad). Rows whose index is >= the count are already drawn empty
(child+0x84 = 0x80000000, child+0x9c = 0) and search_focus_child_view skips them, so counting one
item more lets the list scroll one empty, untappable row past the last item.
The +1 is skipped in anchor mode (ctx+0x64 != 0, the snapping picker lists), where an extra
position could be selected. The short-list test at 0x693d44 keeps the real count, so lists that
fit on one screen do not change.

The helper lives in the dead test_enter_usb_disk_mode (0x530b28, 248 bytes, no callers, no stored
pointers), after the 20 bytes the F3 empty-slot stub uses.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
CAVE = 0x530b40
CAVE_FUNC, CAVE_FUNC_END = 0x530b28, 0x530b28 + 248
F3_STUB_END = 0x530b28 + 20
SITES = [0x693d14, 0x693e44]
JALR_T9 = 0x0320f809

CAVE_WORDS = [
    (0x27bdffe8, 'addiu $sp,$sp,-24   (16-byte argument area for the callee, ra)'),
    (0xafbf0014, 'sw    $ra,20($sp)'),
    (JALR_T9,    'jalr  $t9           (adapter get_count, $a0 already set by slv_layout)'),
    (0x00000000, 'nop'),
    (0x8fbf0014, 'lw    $ra,20($sp)'),
    (0x27bd0018, 'addiu $sp,$sp,24'),
    (0x8fc80034, 'lw    $t0,0x34($fp) (slv_layout local: ctx)'),
    (0x8d080064, 'lw    $t0,0x64($t0) (anchor mode flag)'),
    (0x2d080001, 'sltiu $t0,$t0,1     (1 if not anchor mode)'),
    (0x03e00008, 'jr    $ra'),
    (0x00481021, 'addu  $v0,$v0,$t0   (count + 1, or count in anchor mode)'),
]


def le(w):
    return w.to_bytes(4, 'little')


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = bytearray(open(player, 'rb').read())
    assert CAVE >= F3_STUB_END and CAVE + 4 * len(CAVE_WORDS) <= CAVE_FUNC_END
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    edits, new = [], bytearray(img)

    cave = b''.join(le(w) for w, _ in CAVE_WORDS)
    off = CAVE - BASE
    edits.append({'va': hex(CAVE), 'file_offset': hex(off), 'orig': img[off:off + len(cave)].hex(), 'new': cave.hex(),
                  'note': 'helper in dead test_enter_usb_disk_mode: get_count, +1 unless anchor mode'})
    new[off:off + len(cave)] = cave

    jal = 0x0c000000 | (CAVE >> 2) & 0x03ffffff
    for va in SITES:
        off = va - BASE
        assert int.from_bytes(img[off:off + 4], 'little') == JALR_T9, hex(va)
        assert img[off + 4:off + 8] == b'\0\0\0\0', 'delay slot not a nop'
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': img[off:off + 4].hex(), 'new': le(jal).hex(),
                      'note': f'jal {CAVE:#x} (was: jalr $t9 = get_count)'})
        new[off:off + 4] = le(jal)

    for e in edits:
        va = int(e['va'], 16)
        print(f"== {e['va']} ({e['note']})")
        for ins in md.disasm(bytes.fromhex(e['new']), va):
            print(f'  {ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F7',
               'description': 'Scroll lists: one empty row of room below the last item (not in anchor/picker lists)',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
