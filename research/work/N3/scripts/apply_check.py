"""N3: make Settings -> Update media library -> Auto update save at once.

Usage (run with python -E -P):

    apply_check.py STOCK OUT                     # apply research/work/N3/patch.json
    apply_check.py STOCK OUT --emit-patch research/work/N3/patch.json

The patch rewrites three instructions inside on_item_click (scan_setting_win.c,
VA 0x69fe68): the argument load for set_uml_mode moves into the jal delay slot,
and the freed word becomes `jal save_sys_config` (the old trailing nop is its
delay slot). No code cave, no other bytes change.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

HERE = os.path.dirname(os.path.abspath(__file__))
DEF_PATCH = os.path.join(HERE, '..', 'patch.json')
BASE = 0x400000          # text segment: file offset = VA - 0x400000
FUNC = 0x69fe68          # on_item_click in ui/win/scan/scan_setting_win.c
FUNC_SIZE = 208
SET_UML_MODE = 0x4664ec
SAVE_SYS_CONFIG = 0x499928
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'

md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def die(msg):
    print('ERROR:', msg)
    sys.exit(1)


def jal(target):
    return struct.pack('<I', 0x0c000000 | ((target >> 2) & 0x03ffffff))


def lw(rt, off, base):
    return struct.pack('<I', (0x23 << 26) | (base << 21) | (rt << 16) | (off & 0xffff))


V0, A0 = 2, 4


def built_in_edits(data):
    new = {
        0x69fef0: (jal(SET_UML_MODE), 'jal set_uml_mode (was: lw $v0, 0($v0))'),
        0x69fef4: (lw(A0, 0, V0), 'delay slot: lw $a0, 0($v0) = new switch value (was: move $a0, $v0)'),
        0x69fef8: (jal(SAVE_SYS_CONFIG), 'jal save_sys_config (was: jal set_uml_mode); the stock nop at 0x69fefc is its delay slot'),
    }
    edits = []
    for va, (nb, note) in sorted(new.items()):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': data[off:off + 4].hex(),
                      'new': nb.hex(), 'note': note})
    return edits


def load_syms(path):
    syms = {}
    with open(path, 'rb') as f:
        st = ELFFile(f).get_section_by_name('.symtab')
        for s in st.iter_symbols():
            if s['st_info']['type'] == 'STT_FUNC' and s['st_value']:
                syms.setdefault(s['st_value'], s.name)
    return syms


def listing(data, va, size, syms, marks):
    off = va - BASE
    for i in md.disasm(data[off:off + size], va):
        ann = ''
        if i.mnemonic in ('jal', 'j'):
            ann = '; ' + syms.get(int(i.op_str, 16), '?')
        m = '*' if i.address in marks else ' '
        print(f'  {m} {i.address:06x}: {i.bytes.hex()}  {i.mnemonic:<6} {i.op_str:<22} {ann}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stock')
    ap.add_argument('out')
    ap.add_argument('--patch', default=DEF_PATCH)
    ap.add_argument('--emit-patch')
    a = ap.parse_args()

    data = open(a.stock, 'rb').read()
    md5 = hashlib.md5(data).hexdigest()
    print('stock md5', md5)
    if md5 != STOCK_MD5:
        print('WARNING: not the stock FW1.1.1 player; continuing on the orig checks')

    syms = load_syms(a.stock)
    for va, name in ((FUNC, 'on_item_click'), (SET_UML_MODE, 'set_uml_mode'), (SAVE_SYS_CONFIG, 'save_sys_config')):
        if syms.get(va) != name:
            die(f'{hex(va)} is {syms.get(va)!r}, expected {name}')

    if a.emit_patch:
        edits = built_in_edits(data)
    else:
        edits = json.load(open(a.patch))['edits']

    buf = bytearray(data)
    marks = set()
    for e in edits:
        va, off = int(e['va'], 16), int(e['file_offset'], 16)
        if off != va - BASE or not (FUNC <= va < FUNC + FUNC_SIZE):
            die(f'bad address in {e}')
        orig, new = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
        if bytes(buf[off:off + len(orig)]) != orig:
            die(f"orig mismatch at {e['va']}: have {buf[off:off + len(orig)].hex()}, want {e['orig']}")
        buf[off:off + len(new)] = new
        marks.add(va)

    # The delay slot of the new jal save_sys_config must still be a nop.
    if buf[0x69fefc - BASE:0x69fefc - BASE + 4] != b'\0\0\0\0':
        die('0x69fefc is not a nop')

    diff = [i for i in range(len(data)) if data[i] != buf[i]]
    for i in diff:
        if not (0x69fef0 - BASE <= i < 0x69fefc - BASE):
            die(f'byte outside 0x69fef0..0x69fefb changed at file offset {hex(i)}')

    lo, hi = 0x69fed8, 0x69ff20
    print(f'\n== before: on_item_click (scan_setting_win.c) {hex(lo)}..{hex(hi)} (* = edited) ==')
    listing(data, lo, hi - lo, syms, marks)
    print(f'\n== after ==')
    listing(bytes(buf), lo, hi - lo, syms, marks)

    with open(a.out, 'wb') as f:
        f.write(buf)
    pmd5 = hashlib.md5(buf).hexdigest()
    print(f'\n{len(edits)} words changed, {len(diff)} bytes differ; patched md5 {pmd5}; written to {a.out}')

    if a.emit_patch:
        out = {
            'target': 'usr/project/bin/player',
            'id': 'N3',
            'description': 'Settings -> Update media library -> Auto update: call save_sys_config right after set_uml_mode',
            'stock_md5': md5,
            'patched_md5': pmd5,
            'edits': edits,
        }
        with open(a.emit_patch, 'w', newline='\n') as f:
            json.dump(out, f, indent=2)
            f.write('\n')
        print('patch written to', a.emit_patch)


if __name__ == '__main__':
    main()
