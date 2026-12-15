"""F3: apply and verify a home-screen icon permutation on the FiiO M3 Pro `player`.

Usage (run with python -E -P):

    apply_check.py STOCK OUT                      # apply research/work/F3/patch.json
    apply_check.py STOCK OUT --order 3,1,2,4,5,6,7,8
    apply_check.py STOCK OUT --order files,library,playing,recorder,settings,ebook,calculator,gallery
    apply_check.py STOCK OUT --order ... --emit-patch research/work/F3/patch.json

--order lists, for grid slots 1..8 (row-major: 1 = top left, 2 = top right, ...),
which stock item goes there, by stock id (1..8, see layout.json) or by key.
A 9-value form with a leading 0 (the switch default entry) is also accepted.
The same permutation is applied to the icon, click and title jump tables.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

HERE = os.path.dirname(os.path.abspath(__file__))
DEF_LAYOUT = os.path.join(HERE, '..', 'layout.json')
DEF_PATCH = os.path.join(HERE, '..', 'patch.json')
BASE = 0x400000

md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def die(msg):
    print('ERROR:', msg)
    sys.exit(1)


def load_syms(path):
    syms = {}
    strs = {}
    with open(path, 'rb') as f:
        e = ELFFile(f)
        st = e.get_section_by_name('.symtab')
        if st:
            for s in st.iter_symbols():
                if s['st_info']['type'] == 'STT_FUNC' and s['st_value']:
                    syms[s['st_value']] = s.name
        relocs = []
        for sec in e.iter_sections():
            if isinstance(sec, RelocationSection):
                for r in sec.iter_relocations():
                    relocs.append(r['r_offset'])
    return syms, relocs


def parse_order(text, layout):
    keys = {it['key']: it['id'] for it in layout['items'] if it['id']}
    vals = []
    for tok in text.split(','):
        tok = tok.strip().lower()
        if tok.isdigit():
            vals.append(int(tok))
        elif tok in keys:
            vals.append(keys[tok])
        else:
            die(f'unknown item {tok!r}; use 1..8 or one of {sorted(keys)}')
    if len(vals) == 9:
        if vals[0] != 0:
            die('a 9-value order must start with 0 (the switch default entry); '
                'slots are 1..8, give 8 values, e.g. 3,1,2,4,5,6,7,8')
        vals = vals[1:]
    if len(vals) != 8 or sorted(vals) != list(range(1, 9)):
        die(f'order must be a permutation of the 8 stock ids 1..8, got {vals}')
    return vals


def edits_for_order(order, layout):
    edits = []
    for t in layout['tables']:
        stock = [int(x, 16) for x in t['entries']]
        va0 = int(t['va'], 16)
        off0 = int(t['file_offset'], 16)
        for slot in range(1, 9):
            src = order[slot - 1]
            if src == slot:
                continue
            names = {it['id']: it['key'] for it in layout['items']}
            edits.append({
                'va': hex(va0 + 4 * slot),
                'file_offset': hex(off0 + 4 * slot),
                'orig': struct.pack('<I', stock[slot]).hex(),
                'new': struct.pack('<I', stock[src]).hex(),
                'note': f"{t['name']} table, slot {slot}: {names[slot]} -> {names[src]}",
            })
    return edits


def describe_target(data, va, syms):
    """Return the first call (and string key) in the jump-target block."""
    off = va - BASE
    calls = []
    hi = {}
    for i in md.disasm(data[off:off + 0x30], va):
        ops = [o.strip() for o in i.op_str.split(',')]
        if i.mnemonic == 'lui':
            hi[ops[0]] = int(ops[1], 0) << 16
        elif i.mnemonic == 'addiu' and ops[1] in hi and ops[0] in ('$a1',):
            s = hi[ops[1]] + int(ops[2], 0) - BASE
            end = data.index(b'\0', s)
            calls.append(repr(data[s:end].decode('latin-1')))
        if i.mnemonic == 'jal':
            tgt = int(i.op_str, 16)
            calls.append(syms.get(tgt, hex(tgt)))
        if i.mnemonic in ('b', 'jr') or len(calls) >= 3:
            break
    return ', '.join(calls) if calls else '(default: no call)'


def dis_word(data, off, va):
    ins = list(md.disasm(data[off:off + 4], va))
    if ins:
        return f'{ins[0].mnemonic} {ins[0].op_str}'
    return '(not an instruction)'


def decode_tables(data, layout):
    """Map every slot of every table back to a stock item id."""
    res = {}
    for t in layout['tables']:
        stock = [int(x, 16) for x in t['entries']]
        off0 = int(t['file_offset'], 16)
        row = []
        for i in range(t['count']):
            w = struct.unpack_from('<I', data, off0 + 4 * i)[0]
            row.append(stock.index(w) if w in stock else None)
        res[t['name']] = row
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stock')
    ap.add_argument('out')
    ap.add_argument('--order')
    ap.add_argument('--layout', default=DEF_LAYOUT)
    ap.add_argument('--patch', default=DEF_PATCH)
    ap.add_argument('--emit-patch')
    a = ap.parse_args()

    layout = json.load(open(a.layout))
    data = open(a.stock, 'rb').read()
    md5 = hashlib.md5(data).hexdigest()
    print('stock md5', md5)
    if md5 != layout['stock_md5']:
        print('WARNING: stock md5 differs from layout.json; continuing on the orig checks')

    if a.order:
        order = parse_order(a.order, layout)
        edits = edits_for_order(order, layout)
    else:
        p = json.load(open(a.patch))
        edits = p['edits']
        order = p.get('order')
    print('order (slot 1..8 <- stock id):', order)

    syms, relocs = load_syms(a.stock)
    names = {it['id']: it['key'] for it in layout['items']}

    # Safety: no relocation touches the tables; every table word is a known block.
    ranges = [(int(t['va'], 16), int(t['va'], 16) + 4 * t['count']) for t in layout['tables']]
    for r in relocs:
        for lo, hi in ranges:
            if lo <= r < hi:
                die(f'relocation at {hex(r)} inside a table')
    stock_dec = decode_tables(data, layout)
    for name, row in stock_dec.items():
        if row != list(range(9)):
            die(f'{name} table does not match the stock layout: {row}')

    buf = bytearray(data)
    for e in edits:
        off = int(e['file_offset'], 16)
        va = int(e['va'], 16)
        if off != va - BASE:
            die(f'va/file_offset mismatch in {e}')
        orig = bytes.fromhex(e['orig'])
        new = bytes.fromhex(e['new'])
        if bytes(buf[off:off + len(orig)]) != orig:
            die(f"orig mismatch at {e['file_offset']}: have {buf[off:off+len(orig)].hex()}, want {e['orig']}")
        buf[off:off + len(new)] = new

    print()
    print('== edited words: before / after (raw word as MIPS32 LE, then the jump-target block) ==')
    for e in edits:
        off = int(e['file_offset'], 16)
        va = int(e['va'], 16)
        ow = struct.unpack_from('<I', data, off)[0]
        nw = struct.unpack_from('<I', buf, off)[0]
        print(f"{e['va']} (file {e['file_offset']})  {e['note']}")
        print(f"  before: {e['orig']}  {dis_word(data, off, va):<28} -> {hex(ow)}: {describe_target(data, ow, syms)}")
        print(f"  after:  {e['new']}  {dis_word(buf, off, va):<28} -> {hex(nw)}: {describe_target(buf, nw, syms)}")

    # Only table bytes may change.
    diff = [i for i in range(len(data)) if data[i] != buf[i]]
    for i in diff:
        if not any(lo - BASE <= i < hi - BASE for lo, hi in ranges):
            die(f'byte outside the tables changed at file offset {hex(i)}')

    # Decode after patching: all three tables must agree and match the order.
    dec = decode_tables(bytes(buf), layout)
    print()
    print('== decoded grid after patching ==')
    ok = True
    for slot in range(0, 9):
        ids = {n: dec[n][slot] for n in dec}
        want = 0 if slot == 0 else (order[slot - 1] if order else None)
        agree = len(set(ids.values())) == 1 and (want is None or ids['icon'] == want)
        ok &= agree
        pos = 'default' if slot == 0 else f"row {(slot + 1) // 2}, {'left' if slot % 2 else 'right'}"
        print(f"  slot {slot} ({pos:<13}): icon={names.get(ids['icon'])}, click={names.get(ids['click'])}, "
              f"title={names.get(ids['title'])}  {'OK' if agree else 'MISMATCH'}")
    if not ok:
        die('tables disagree after patching')

    with open(a.out, 'wb') as f:
        f.write(buf)
    pmd5 = hashlib.md5(buf).hexdigest()
    print()
    print(f'{len(edits)} words changed, {len(diff)} bytes differ; patched md5 {pmd5}; written to {a.out}')

    if a.emit_patch:
        out = {
            'target': layout['target'],
            'id': 'F3',
            'description': 'Home grid order: slot s shows stock item order[s-1] (icon, click and title jump tables permuted identically)',
            'order': order,
            'order_names': [names[i] for i in order],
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
