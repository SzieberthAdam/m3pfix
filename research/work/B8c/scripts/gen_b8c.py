"""Build B8c, the whole resume fix for the FW1.1.1 player: the saved song is read once and its table recreated.

Usage: python -E -P gen_b8c.py <stock player> <work dir>
Writes <work dir>/patch.json.

The hook (research/investigations/B8.md): init_memory_play calls restore_mem_play after load_memory_play
(0x4338f8, `b 0x433904` -> `jal restore_mem_play`).
restore_mem_play = drop_mem_play_table (get_db, DROP TABLE, release_db) then create_memory_play_tab (ExecSql
without a get_db of its own).  With the hook alone, the release_db closes the database when it brings the reference
count DB+0x30 to 0 (and clears DB+0xc), ExecSql refuses the CREATE TABLE ("SONG DB is not opened") and MEMORY_PLAY
stays missing.  So two calls are swapped, and the database is held from the DROP to the CREATE:
    0x4339b0 drop_mem_play_table: jal release_db            -> jal create_memory_play_tab
    0x433950 restore_mem_play:    jal create_memory_play_tab -> jal release_db
Sequence: get_db, DROP TABLE MEMORY_PLAY, CREATE TABLE MEMORY_PLAY, release_db (balanced).
Both functions are reached only from the hook (drop_mem_play_table's only caller is restore_mem_play,
which has no caller in the stock player).

The script emulates restore_mem_play instruction by instruction with the four callees stubbed
(get_db, release_db, ExecSql, create_memory_play_tab) with the hook alone and with B8c, starting from a closed
database (reference count 0, as at the start of the player), and checks the result.
"""
import hashlib, json, os, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
HOOK = 0x4338f8             # init_memory_play: b 0x433904 (stock) / jal restore_mem_play (the hook)
RESTORE = 0x433938          # restore_mem_play
DROP = 0x433974             # drop_mem_play_table
CREATE = 0x483110           # create_memory_play_tab
GET_DB, RELEASE_DB, EXECSQL = 0x475018, 0x476130, 0x47647c
CALL_CREATE_IN_RESTORE = 0x433950
CALL_RELEASE_IN_DROP = 0x4339b0
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def le(w): return w.to_bytes(4, 'little')
def jal(t): return 0x0c000000 | (t >> 2) & 0x03ffffff
def word(img, va): return int.from_bytes(img[va - BASE:va - BASE + 4], 'little')


def emulate_restore(img):
    """Run restore_mem_play with stubbed callees; return the list of (event, db_open) and the final refcount."""
    reg = [0] * 32
    mem = {}
    reg[29] = reg[30] = 0x7fff0000
    reg[31] = 0xdead0000
    db = {'ref': 0, 'open': 0}
    events = []
    pc, npc = RESTORE, RESTORE + 4
    s = lambda x: x - (1 << 32) if x & 0x80000000 else x
    for _ in range(1000):
        if pc == 0xdead0000:
            return events, db
        stub = None
        if pc == GET_DB:
            db['ref'] += 1; db['open'] = 1; stub = 'get_db'; reg[2] = 0
        elif pc == RELEASE_DB:
            if db['open']:
                db['ref'] -= 1
                if db['ref'] <= 0:
                    db['open'] = 0
            stub = 'release_db'; reg[2] = 0
        elif pc == EXECSQL:
            sql = img[reg[4] - BASE:reg[4] - BASE + 40].split(b'\0')[0].decode()
            stub = 'ExecSql(%s)' % sql; reg[2] = 0 if db['open'] else 0xffffffff
        elif pc == CREATE:
            stub = 'create_memory_play_tab'; reg[2] = 0 if db['open'] else 0xffffffff
        if stub:
            events.append((stub, db['open'] if stub != 'release_db' else None, reg[2] == 0))
            pc, npc = reg[31], reg[31] + 4
            continue
        w = word(img, pc)
        op, rs, rt, rd = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
        imm = s(w & 0xffff if not w & 0x8000 else (w & 0xffff) | 0xffff0000)
        nxt, dst, val = npc + 4, None, None
        if w == 0:
            pass
        elif op == 0 and (w & 0x3f) in (0x21, 0x25):      # addu / or (move)
            dst, val = rd, (reg[rs] + reg[rt] if (w & 0x3f) == 0x21 else reg[rs] | reg[rt]) & 0xffffffff
        elif op == 0 and (w & 0x3f) == 0x08:               # jr
            nxt = reg[rs]
        elif op == 0x09:                                   # addiu
            dst, val = rt, (reg[rs] + imm) & 0xffffffff
        elif op == 0x0f:                                   # lui
            dst, val = rt, (w & 0xffff) << 16
        elif op == 0x23:                                   # lw
            dst, val = rt, mem.get((reg[rs] + imm) & 0xffffffff, 0)
        elif op == 0x2b:                                   # sw
            mem[(reg[rs] + imm) & 0xffffffff] = reg[rt]
        elif op == 0x03:                                   # jal
            dst, val, nxt = 31, pc + 8, (pc & 0xf0000000) | (w & 0x03ffffff) << 2
        else:
            raise ValueError('%x: %08x' % (pc, w))
        if dst:
            reg[dst] = val
        pc, npc = npc, nxt
    raise RuntimeError('no return')


def main():
    player, work = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    stock_md5 = hashlib.md5(img).hexdigest()
    assert word(img, HOOK) == 0x10000002, 'hook is not b 0x433904'
    assert word(img, CALL_CREATE_IN_RESTORE) == jal(CREATE), 'restore_mem_play: not jal create_memory_play_tab'
    assert word(img, CALL_RELEASE_IN_DROP) == jal(RELEASE_DB), 'drop_mem_play_table: not jal release_db'
    assert word(img, CALL_RELEASE_IN_DROP + 4) == 0 and word(img, CALL_CREATE_IN_RESTORE + 4) == 0, 'delay slots'

    def edit(va, new_word, note):
        off = va - BASE
        return {'va': hex(va), 'file_offset': hex(off), 'orig': img[off:off + 4].hex(), 'new': le(new_word).hex(),
                'note': note}

    edits = [
        edit(HOOK, jal(RESTORE), 'init_memory_play: jal restore_mem_play (was b 0x433904)'),
        edit(CALL_CREATE_IN_RESTORE, jal(RELEASE_DB),
             'restore_mem_play: jal release_db (was jal create_memory_play_tab)'),
        edit(CALL_RELEASE_IN_DROP, jal(CREATE),
             'drop_mem_play_table: jal create_memory_play_tab (was jal release_db), the database is still held'),
    ]

    def apply(es):
        new = bytearray(img)
        for e in es:
            off = int(e['file_offset'], 16); n = bytes.fromhex(e['new'])
            new[off:off + len(n)] = n
        return bytes(new)

    hook_only = apply(edits[:1])
    b8c = apply(edits)
    assert hashlib.md5(hook_only).hexdigest() == 'f55a15f445cbb5d12e05cd9e8056eef9', 'the hook differs from B8/patch.json'

    for name, image in (('hook alone', hook_only), ('B8c', b8c)):
        ev, db = emulate_restore(image)
        print(f'== {name}: restore_mem_play from a closed database')
        for e in ev:
            print(f'   {e[0]:40} ' + ('' if e[1] is None else f'db open {e[1]}, ok {e[2]}'))
        print(f'   final refcount {db["ref"]}, open {db["open"]}')
        created = [e for e in ev if e[0] == 'create_memory_play_tab']
        if name == 'hook alone':
            assert created and not created[0][2], 'expected the CREATE to fail with the hook alone'
        else:
            names = [e[0] for e in ev]
            assert names == ['get_db', 'ExecSql(DROP TABLE MEMORY_PLAY)', 'create_memory_play_tab', 'release_db'], names
            assert all(e[2] for e in ev if e[1] is not None), 'a step ran on a closed database'
            assert db['ref'] == 0 and db['open'] == 0, 'unbalanced reference count'
    print('emulation OK: the hook alone creates on a closed database, B8c drops and creates while holding it')

    for e in edits:
        print(f"== {e['va']}: {e['note']}")
        for tag, hx in (('-', e['orig']), ('+', e['new'])):
            for ins in md.disasm(bytes.fromhex(hx), int(e['va'], 16)):
                print(f'  {tag} {ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')

    spec = {
        'target': 'usr/project/bin/player', 'id': 'B8c',
        'description': 'Resume: read the saved song once (the table is recreated)',
        'stock_md5': stock_md5, 'patched_md5': hashlib.md5(b8c).hexdigest(), 'edits': edits,
    }
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, 'patch.json'), 'w') as f:
        json.dump(spec, f, indent=2)
    print(f"wrote {work}/patch.json, B8c alone {spec['patched_md5']}")


if __name__ == '__main__':
    main()
