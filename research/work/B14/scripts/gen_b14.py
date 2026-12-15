"""Build B14 for the FW1.1.1 player: the player's log reaches the file within one timer tick, and the log
rotation keeps the previous megabyte (research/investigations/B14.md).

Usage: python -E -P gen_b14.py <stock player> <out patch.json>

Stock: init_log_file (0x520ba8) opens /data/userfs/app.log with fopen("at+"): a fully buffered stream, so log
lines reach the file only when the stdio buffer fills (4 KiB); minutes can pass after a restart before the first
line is in the file.  The system timer_cb (0x469088, every 5 s) removes app.log when it is larger than 1 MiB
(remove at 0x469f2c), then fclose (which writes the rest of the buffer into the removed file) and fopen: the
whole log is lost at each rotation.

B14:
  1. 0x4690bc  timer_cb's first call, jal get_M5_Mode -> jal b14_tick:  fflush(my_log_fd) when the log is open,
               then a tail jump to get_M5_Mode (its result is timer_cb's as before).  Every line is in the file
               within one tick (5 s).
  2. 0x469f2c  the rotation's jal remove -> jal b14_rotate:  rename("/data/userfs/app.log",
               "/data/userfs/app.log.1") (a tail jump; a0 is the stock argument).  The fclose that follows writes
               the rest of the buffer into app.log.1, and the previous megabyte stays there until the next
               rotation.
"""
import hashlib
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(here, '..', '..', 'B12', 'scripts'))
import gen_cue_folder as g
import gen_b12 as b12
from elftools.elf.elffile import ELFFile

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
le, hi, lo = g.le, g.hi, g.lo

E_TICK, E_ROTATE = 0x4690bc, 0x469f2c
GET_M5_MODE, FFLUSH, RENAME, REMOVE = 0x42621c, 0xac7540, 0xac70e0, 0xac7c30
MY_LOG_FD = 0xaf1530
APP_LOG = 0x9fb2f4                     # '/data/userfs/app.log' as timer_cb loads it (lui 0xa0; addiu -0x4d0c)
CAVES = {'b14_tick': (0x67ffc0, 0x67ffec),     # show_linear_layout_test, after B12's b12_down
         'b14_rotate': (0x6820e8, 0x682110)}   # SetRect of the show_scroll_list_view_test group, after B12's b12_track
DEAD = [(0x67fe00, 0x67ffec), (0x6820b0, 0x682cb8)]
OLD = b'/data/userfs/app.log.1\0'


def gen_tick():
    a = b12.Asm(CAVES['b14_tick'][0])
    a.addiu('sp', 'sp', -24)
    a.sw('ra', 20, 'sp')
    a.lui('a0', hi(MY_LOG_FD))
    a.lw('a0', lo(MY_LOG_FD), 'a0')
    a.beqz('a0', 'skip')
    a.nop()
    a.jal(FFLUSH)
    a.nop()
    a.L('skip')
    a.lw('ra', 20, 'sp')
    a.j(GET_M5_MODE)
    a.addiu('sp', 'sp', 24)
    return a.code()


def gen_rotate():
    a = b12.Asm(CAVES['b14_rotate'][0])
    a.la_l('a1', 'old')
    a.j(RENAME)
    a.nop()
    a.L('old')
    code = a.code()
    return code + OLD + b'\0' * (-len(OLD) % 4)


def hook(va, target):
    a = b12.Asm(va)
    a.jal(target)
    return a.code()


def emulate(img):
    """b14_tick: fflush(log) only with an open log, then get_M5_Mode's result; b14_rotate: rename(app.log, .1)."""
    for fd in (0x30000000, 0):
        c = b12.Interp(img)
        c.m.w32(MY_LOG_FD, fd)
        calls = []
        c.stubs[FFLUSH] = lambda cpu: calls.append(('fflush', cpu.r[4])) or 0
        c.stubs[GET_M5_MODE] = lambda cpu: calls.append(('get_M5_Mode',)) or 7
        v = c.call(CAVES['b14_tick'][0])
        want = ([('fflush', fd)] if fd else []) + [('get_M5_Mode',)]
        assert calls == want and v == 7, (calls, v)
    c = b12.Interp(img)
    got = []
    c.stubs[RENAME] = lambda cpu: got.append((cpu.m.cstr(cpu.r[4]), cpu.m.cstr(cpu.r[5]))) or 0
    c.call(CAVES['b14_rotate'][0], APP_LOG)
    assert got == [('/data/userfs/app.log', '/data/userfs/app.log.1')], got


def main():
    player, out = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    for lo_, hi_ in DEAD:
        starts = {s.entry['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()
                  if s['st_info']['type'] == 'STT_FUNC' and lo_ <= s.entry['st_value'] < hi_}
        g.check_dead(stock, ins, segs, lo_, hi_, starts)
    def word(va): return int.from_bytes(stock[va - BASE:va - BASE + 4], 'little')
    assert word(E_TICK) == 3 << 26 | GET_M5_MODE >> 2, 'timer_cb: jal get_M5_Mode'
    assert word(E_ROTATE) == 3 << 26 | REMOVE >> 2, 'timer_cb: jal remove'
    assert word(E_ROTATE - 4) == 0x24440000 | ((APP_LOG - 0xa00000) & 0xffff), 'timer_cb: addiu a0,v0,app.log'
    assert stock[APP_LOG - BASE:APP_LOG - BASE + 21] == b'/data/userfs/app.log\0', 'app.log string'
    edits = [(E_TICK, hook(E_TICK, CAVES['b14_tick'][0]), 'timer_cb: jal get_M5_Mode -> jal b14_tick'),
             (E_ROTATE, hook(E_ROTATE, CAVES['b14_rotate'][0]), 'timer_cb log rotation: jal remove -> jal b14_rotate')]
    for name, gen in (('b14_tick', gen_tick), ('b14_rotate', gen_rotate)):
        code = gen()
        lo_, hi_ = CAVES[name]
        assert lo_ + len(code) <= hi_, (name, len(code))
        edits.append((lo_, code, f'{name} (cave, {len(code)} bytes)'))
    rng = g.mods_ranges(os.path.join(here, '..', '..', '..', '..', 'src', 'mods.c'))
    own = {(va - BASE, va - BASE + len(c)) for va, c, _ in edits}   # this mod's own rows, once it is in src/mods.c
    for va, code, _ in edits:
        o = va - BASE
        for a_, b_ in rng:
            assert (a_, b_) in own or not (a_ < o + len(code) and o < b_), f'overlap {va:#x} with {a_ + BASE:#x}'
    img = bytearray(stock)
    for va, code, _ in edits:
        img[va - BASE:va - BASE + len(code)] = code
    img = bytes(img)
    emulate(img)
    spec = {'target': 'usr/project/bin/player', 'id': 'B14',
            'description': 'Player log: in the file within 5 s, and the previous megabyte kept at rotation',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(c)].hex(),
                       'new': c.hex(), 'note': n} for va, c, n in edits]}
    json.dump(spec, open(out, 'w', newline='\n'), indent=2)
    print('B14', spec['patched_md5'])


if __name__ == '__main__':
    main()
