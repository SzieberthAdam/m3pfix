"""Build B18 for the FW1.1.1 player (research/investigations/B18.md): shuffle no longer skips a song at a gapless switch.

Usage: python -E -P gen_b18.py <stock player> <out dir> [<B1 patch.json>]
Writes <out dir>/patch.json and checks the fix by running the real random-list code of the player (stock and
patched) in the instruction-level emulator of research/work/B12/scripts/gen_b12.py.

The random list (random_list.c, file-system source) keeps the songs of a folder in rarray in a shuffled order;
cur_idx is the playing song, next_idx the one after it, start_idx the first song of the round (the one it was
built from) and last_idx the song before (for Previous).  get_random_next moves cur to next and advances next; when
cur comes back to start the round is over and a new random round is built.

Stock: the gapless pre-open asks get_gapless_next -> get_gpl_rn for the next song, and get_gpl_rn advances next_idx
and returns rarray[next_idx]; at the switch get_list_next_song -> get_random_next advances it again, so every
gapless switch skips the song in between.

B18:
  1. get_gpl_rn (0x463fec, rewritten in place) only looks: it returns rarray[next_idx], the song get_random_next
     will return, and changes nothing.  When next_idx == start_idx the round is over: get_random_next will draw the
     first song of a new round (and with "through folders" the end path goes on in the next folder), which cannot
     be known before, so nothing is pre-opened (0) and that one switch takes the normal start path.  One exception
     copies the stock choice: a round of one song without "through folders" returns that song (the new round is the
     same song).  rarray == 0 or next_idx out of range also returns 0 (stock divided by file_count).
  2. get_random_pre (0x462fb0): `sw zero,0x38(fp)` -> nop.  Previous on the first song of a new list (last_idx ==
     -1) plays the next song of the order but did not advance next_idx, so the end of that song played it again;
     with the flag kept the stock code advances next_idx as after any other Previous.
"""
import glob
import hashlib
import json
import os
import random
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'B12', 'scripts'))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
import gen_b12 as b12                                        # Asm (gen_cue_folder.Asm + extras), Interp
import gen_cue_folder as g                                   # Mem, dead-code helpers, mods_ranges
from elftools.elf.elffile import ELFFile

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
REPO = os.path.join(here, '..', '..', '..', '..')

GPL_RN, GPL_SIZE = 0x463fec, 156
PRE_FLAG = 0x462fb0                    # get_random_pre: sw $zero,0x38($fp) (the flag that advances next_idx)
GET_RANDOM_NEXT, GET_RANDOM_PRE, GET_RANDOM_CUR = 0x462684, 0x462d8c, 0x4642fc
INIT_RANDOM_LIST, IS_NEXT_DIR, GET_GAPLESS_NEXT = 0x4615a0, 0x464088, 0x44d848
GET_PLAY_MODE, GET_CUR_DATE, GET_LOG_FILE, COPY_STR = 0x4356bc, 0x531c04, 0x520b80, 0x53bb84
JAL_GPL = 0x44d97c                     # get_gapless_next, play mode 4: the only call of get_gpl_rn
# random_list.c globals (.bss)
RARRAY, LAST, START, NEXT, COUNT, CUR, START_ITEM = 0xaf1150, 0xaf1158, 0xaf115c, 0xaf1160, 0xaf1164, 0xaf1168, 0xaf1174
P_CONFIG, LIST_SERVICE = 0xaf1130, 0xaf1140
# PLT entries (names from .rel.plt, checked in main)
PLT = {'malloc': 0xac7c70, 'calloc': 0xac6fb0, 'realloc': 0xac6ed0, 'free': 0xac7450, 'memcpy': 0xac77b0,
       'rand': 0xac80f0, 'srand': 0xac6c50, 'time': 0xac7c00}
NODE = 0x2c                            # list node: +0 name, +8 is_cue, +0x1c next, +0x24 id (init_random_list)


def gen_gpl_rn():
    a = b12.Asm(GPL_RN)
    a.lui('t0', 0xaf)
    a.lw('v0', 0x1160, 't0')           # next_idx
    a.lw('a0', 0x115c, 't0')           # start_idx
    a.lw('a1', 0x1164, 't0')           # file_count
    a.bne('v0', 'a0', 'peek')
    a.lw('a2', 0x1150, 't0')           # (delay) rarray
    a.addiu('a3', 'a1', -1)            # round end
    a.bnez('a3', 'none')               # more than one song: get_random_next draws the new round's first song
    a.lw('t1', 0x1130, 't0')           # (delay) p_config
    a.beqz('t1', 'peek')
    a.nop()
    a.lbu('t1', 0xc, 't1')             # through folders (is_through_dir)
    a.bnez('t1', 'none')               # the end path goes on in the next folder
    a.nop()
    a.L('peek')
    a.beqz('a2', 'none')
    a.sltu('a3', 'v0', 'a1')           # (delay) 0 <= next_idx < file_count
    a.beqz('a3', 'none')
    a.sll('v0', 'v0', 2)               # (delay)
    a.addu('v0', 'a2', 'v0')
    a.jr('ra')
    a.lw('v0', 0, 'v0')                # (delay) rarray[next_idx]
    a.L('none')
    a.jr('ra')
    a.move('v0', 'zero')
    return a.code()


def edits_of():
    code = gen_gpl_rn()
    assert len(code) <= GPL_SIZE
    return [(GPL_RN, code, f'get_gpl_rn rewritten in place ({len(code)} of {GPL_SIZE} bytes; the rest is unreachable): '
                           'return rarray[next_idx] without advancing it (the song get_random_next returns next); '
                           '0 when next_idx == start_idx (a new round is drawn there; a one-song round without '
                           'through folders keeps the stock pre-open of that song), when rarray is 0 or next_idx '
                           'is out of range'),
            (PRE_FLAG, b'\0' * 4, 'get_random_pre: sw $zero,0x38($fp) -> nop: Previous on the first song of a new '
                                  'list advances next_idx like any other Previous (it was played again at the end)')]


# ---- emulation -------------------------------------------------------------------------------------------------

class Emu(b12.Interp):
    def __init__(self, img):
        super().__init__(img)
        self.hits, self.watch, self.sizes = [], set(), {}

    def run(self, pc, limit=2_000_000):
        r, m = self.r, self.m
        u = lambda x: x & 0xffffffff
        s32 = lambda x: x - (1 << 32) if x & 0x80000000 else x
        npc = pc + 4
        for _ in range(limit):
            r[0] = 0
            if pc == g.RET:
                return
            if pc in self.watch:
                self.hits.append(pc)
            if pc in self.stubs or b12.PLT[0] <= pc < b12.PLT[1]:
                ra = r[31]
                f = self.stubs.get(pc)
                v = f(self) if f else 0
                if v is not None: r[2] = u(v)
                pc, npc = ra, ra + 4
                continue
            assert self.text[0] <= pc < self.text[1], hex(pc)
            w = int.from_bytes(self.img[pc - BASE:pc - BASE + 4], 'little')
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if op == 0:
                if f == 0x21: r[rd] = u(r[rs] + r[rt])
                elif f == 0x23: r[rd] = u(r[rs] - r[rt])
                elif f == 0x25: r[rd] = r[rs] | r[rt]
                elif f == 0x24: r[rd] = r[rs] & r[rt]
                elif f == 0x26: r[rd] = r[rs] ^ r[rt]
                elif f == 0x2a: r[rd] = int(s32(r[rs]) < s32(r[rt]))
                elif f == 0x2b: r[rd] = int(r[rs] < r[rt])
                elif f == 0x00: r[rd] = u(r[rt] << sa)
                elif f == 0x02: r[rd] = r[rt] >> sa
                elif f == 0x03: r[rd] = u(s32(r[rt]) >> sa)
                elif f == 0x08: nxt = r[rs]
                elif f == 0x09: r[rd] = pc + 8; nxt = r[rs]
                elif f == 0x1a:
                    assert r[rt], f'div by zero at {pc:#x}'
                    a_, b_ = s32(r[rs]), s32(r[rt])
                    q = abs(a_) // abs(b_) * (1 if (a_ < 0) == (b_ < 0) else -1)
                    self.lo_, self.hi_ = u(q), u(a_ - q * b_)
                elif f == 0x1b:
                    assert r[rt], f'divu by zero at {pc:#x}'
                    self.lo_, self.hi_ = r[rs] // r[rt], r[rs] % r[rt]
                elif f == 0x34: assert r[rs] != r[rt], f'trap at {pc:#x}'
                elif f == 0x10: r[rd] = self.hi_
                elif f == 0x12: r[rd] = self.lo_
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 1:
                if rt == 1 and s32(r[rs]) >= 0: nxt = u(npc + (simm << 2))
                elif rt == 0 and s32(r[rs]) < 0: nxt = u(npc + (simm << 2))
                elif rt not in (0, 1): raise ValueError(hex(pc))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 4:
                if r[rs] == r[rt]: nxt = u(npc + (simm << 2))
            elif op == 5:
                if r[rs] != r[rt]: nxt = u(npc + (simm << 2))
            elif op == 6:
                if s32(r[rs]) <= 0: nxt = u(npc + (simm << 2))
            elif op == 7:
                if s32(r[rs]) > 0: nxt = u(npc + (simm << 2))
            elif op == 9: r[rt] = u(r[rs] + simm)
            elif op == 0xa: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0xb: r[rt] = int(r[rs] < u(simm))
            elif op == 0xc: r[rt] = r[rs] & imm
            elif op == 0xd: r[rt] = r[rs] | imm
            elif op == 0xf: r[rt] = imm << 16
            elif op == 0x23: r[rt] = m.r32(u(r[rs] + simm))
            elif op == 0x24: r[rt] = m.rb(u(r[rs] + simm))
            elif op == 0x20: v = m.rb(u(r[rs] + simm)); r[rt] = u(v - 0x100 if v & 0x80 else v)
            elif op in (0x21, 0x25):
                a_ = u(r[rs] + simm); v = m.rb(a_) | m.rb(a_ + 1) << 8
                r[rt] = u(v - 0x10000 if op == 0x21 and v & 0x8000 else v)
            elif op == 0x28: m.wb(u(r[rs] + simm), r[rt])
            elif op == 0x2b: m.w32(u(r[rs] + simm), r[rt])
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


class Player:
    """The random list of one folder of n songs, driven through the player's real functions.  Song k is the list
    node with id k + 1 (field +0x24, the key init_random_list matches); rarray holds copies of the nodes."""

    def __init__(self, img, n, seed, through_dir=False):
        c = self.c = Emu(img)
        self.n, self.rng = n, random.Random(seed)
        c.stubs[GET_CUR_DATE] = lambda c: self.date
        c.stubs[GET_LOG_FILE] = lambda c: 0
        c.stubs[COPY_STR] = lambda c: 0
        c.stubs[PLT['malloc']] = lambda c: self.malloc(c.r[4])
        c.stubs[PLT['calloc']] = lambda c: self.malloc(c.r[4] * c.r[5])
        c.stubs[PLT['realloc']] = lambda c: self.realloc(c.r[4], c.r[5])
        c.stubs[PLT['free']] = lambda c: 0
        c.stubs[PLT['memcpy']] = lambda c: self.memcpy(c.r[4], c.r[5], c.r[6])
        c.stubs[PLT['rand']] = lambda c: self.rng.randrange(0x7fffffff)
        self.date = c.alloc(0x40)
        cfg = c.alloc(0x20)
        c.m.wb(cfg + 0xc, 1 if through_dir else 0)
        c.m.w32(P_CONFIG, cfg)
        self.nodes = []
        for k in range(n):
            nd = c.alloc(NODE)
            name = c.alloc(16)
            c.m.wstr(name, f'..S{k}')
            c.m.w32(nd, name)
            c.m.w32(nd + 0x24, k + 1)
            self.nodes.append(nd)
        for a_, b_ in zip(self.nodes, self.nodes[1:]):
            c.m.w32(a_ + 0x1c, b_)
        c.watch = {INIT_RANDOM_LIST, GPL_RN}

    def malloc(self, n):
        a = self.c.alloc(max(n, 4)); self.c.sizes[a] = n
        return a

    def realloc(self, p, n):
        a = self.malloc(n)
        if p:
            for k in range(0, min(n, self.c.sizes.get(p, 0)), 4):
                self.c.m.w32(a + k, self.c.m.r32(p + k))
        return a

    def memcpy(self, d, s, n):
        for k in range(n): self.c.m.wb(d + k, self.c.m.rb(s + k))
        return d

    def song(self, p):
        return None if p == 0 else self.c.m.r32(p + 0x24) - 1

    def g(self, a): return self.c.m.r32(a)

    def state(self):
        s32 = lambda x: x - (1 << 32) if x & 0x80000000 else x
        return {k: s32(self.g(a)) for k, a in (('cur', CUR), ('next', NEXT), ('start', START), ('last', LAST))}

    def order(self):
        """The round as song numbers, from start_idx on."""
        ra, st = self.g(RARRAY), self.g(START)
        return [self.song(self.g(ra + 4 * ((st + i) % self.n))) for i in range(self.n)]

    def rebuilds(self): return self.c.hits.count(INIT_RANDOM_LIST)

    # player actions
    def pick(self, k):
        """The user plays song k of the folder (add_file and others build the list from the playing song)."""
        self.c.call(INIT_RANDOM_LIST, self.nodes[0], self.n, self.nodes[k])
        return self.song(self.c.call(GET_RANDOM_CUR))

    def gpl(self):
        return self.song(self.c.call(GPL_RN))

    def auto_next(self):
        """get_list_next_song_fs, play mode 4: next folder when is_next_dir, else get_random_next."""
        if self.c.call(IS_NEXT_DIR):
            return 'DIR'
        return self.song(self.c.call(GET_RANDOM_NEXT))

    def cmd_next(self):
        if self.c.call(IS_NEXT_DIR):
            return 'DIR'
        return self.song(self.c.call(GET_RANDOM_NEXT))

    def prev(self):
        return self.song(self.c.call(GET_RANDOM_PRE))


def run(img, n, seed, ops, gapless=True, through_dir=False, first=0):
    """Play a scenario.  ops:
         end      the song plays to its end (Gapless on: pre-open, then the swap to the pre-opened file)
         release  pre-open, then B1's format check releases the next file; the end takes the normal path
         next_w   pre-open, then the user presses Next (the pre-opened file is released)
         prev_w   pre-open, then the user presses Previous
         next     Next before the pre-open; prev: Previous before the pre-open
       Returns the played songs, the swaps whose list song differed from the pre-opened file, and the rebuilds."""
    p = Player(img, n, seed, through_dir)
    played = [p.pick(first)]
    rounds = [list(p.order())]
    mismatch, events = [], []
    for op in ops:
        pre = None
        if op in ('end', 'release', 'next_w', 'prev_w') and gapless:
            pre = p.gpl()                                     # get_gapless_next, play mode 4
        before = p.rebuilds()
        if op == 'end':
            s = p.auto_next()
            if pre is not None and op == 'end':
                if s != pre: mismatch.append((len(played), pre, s))
                s_played = pre                                # the swap plays the pre-opened file
            else:
                s_played = s
        elif op == 'release':
            s_played = s = p.auto_next()
        elif op in ('next_w', 'next'):
            s_played = s = p.cmd_next()
        elif op in ('prev_w', 'prev'):
            s_played = s = p.prev()
        else:
            raise ValueError(op)
        if p.rebuilds() != before:
            rounds.append(list(p.order()))
        events.append((op, pre, s_played))
        played.append(s_played)
        if s_played == 'DIR':
            break
    return {'played': played, 'mismatch': mismatch, 'rounds': rounds, 'events': events, 'state': p.state()}


def emulate(stock, fixed, b1img=None):
    out = []
    say = out.append

    # 1. a round of N songs with gapless switches only; the round must be played in its order, every song once,
    #    and the swap must play the song the list moves to; the switch into the next round has no pre-open
    for n in (2, 3, 5, 8, 12):
        for seed in range(6):
            ops = ['end'] * (2 * n + 1)
            fx = run(fixed, n, seed, ops)
            st = run(stock, n, seed, ops)
            ref = run(fixed, n, seed, ops, gapless=False)
            stock_ref = run(stock, n, seed, ops, gapless=False)
            assert ref['played'] == stock_ref['played'], 'B18 changes nothing without gapless and Previous'
            assert fx['played'] == ref['played'], (n, seed, fx['played'], ref['played'])
            assert not fx['mismatch'], fx['mismatch']
            r0, r1 = fx['rounds'][0], fx['rounds'][1]
            assert fx['played'][:n] == r0, (fx['played'][:n], r0)
            assert sorted(r0) == list(range(n))
            assert fx['played'][n:2 * n] == r1 and fx['played'][n] != fx['played'][n - 1]
            # the switch into the new round had no pre-open; every other switch had one
            pres = [e[1] for e in fx['events']]
            assert pres[n - 1] is None and all(x is not None for k, x in enumerate(pres[:2 * n - 1]) if k != n - 1)
            if seed == 0:
                say(f'gapless only, {n} songs: round {r0}; stock played {st["played"][:n]}'
                    f' (swap != list song at {[(i, a, b) for i, a, b in st["mismatch"]][:3]}); B18 played'
                    f' {fx["played"][:n]}, next round starts with {fx["played"][n]}')
            if n >= 3:
                assert st['played'][:n] != r0, 'stock skips'

    # 2. one song in shuffle: the stock pre-open of the same song is kept (no gap), and with through folders the
    #    end goes on in the next folder without a pre-open
    fx = run(fixed, 1, 1, ['end'] * 3)
    st = run(stock, 1, 1, ['end'] * 3)
    assert fx['played'] == st['played'] == [0, 0, 0, 0] and [e[1] for e in fx['events']] == [0, 0, 0]
    fx = run(fixed, 1, 1, ['end'], through_dir=True)
    st = run(stock, 1, 1, ['end'], through_dir=True)
    assert fx['events'] == st['events'] == [('end', None, 'DIR')]
    say('one song: B18 pre-opens the same song as stock; through folders: no pre-open, next folder (as stock)')

    # 3. through folders: the round plays out, then the next folder (no pre-open at the round end)
    for n in (3, 6):
        fx = run(fixed, n, 3, ['end'] * (n + 2), through_dir=True)
        assert fx['played'][-1] == 'DIR' and len(fx['played']) == n + 1 and sorted(fx['played'][:n]) == list(range(n))
        assert fx['events'][-1][1] is None and not fx['mismatch']
        st = run(stock, n, 3, ['end'] * (n + 2), through_dir=True)
        say(f'through folders, {n} songs: B18 {fx["played"]}, stock {st["played"]}')

    # 4. the B1 format check releases the pre-opened file: the normal path must play that same song
    for n in (4, 7):
        for seed in range(4):
            rng = random.Random(100 + seed)
            ops = [rng.choice(['end', 'release']) for _ in range(2 * n)]
            fx = run(fixed, n, seed, ops)
            for (op, pre, s) in fx['events']:
                if op == 'release' and pre is not None:
                    assert pre == s, (pre, s)
            ref = run(fixed, n, seed, ops, gapless=False)
            assert fx['played'] == ref['played'] and not fx['mismatch']
            assert fx['played'][:n] == fx['rounds'][0]
            st = run(stock, n, seed, ops)
            if seed == 0:
                say(f'B1 release mixed in ({n} songs, {ops[:n]}): B18 {fx["played"][:n]} = round '
                    f'{fx["rounds"][0]}; stock {st["played"][:n]}')

    # 5. Next inside and outside the pre-open window, the B1 release and gapless switches: every round is played in
    #    its order, each song once; then Previous mixed in: Gapless must not change what is played, and a forward
    #    move never gives the song just played
    for n in (3, 5, 9):
        for seed in range(25):
            rng = random.Random(1000 * n + seed)
            ops = [rng.choice(['end', 'end', 'next', 'next_w', 'release']) for _ in range(3 * n)]
            fx = run(fixed, n, seed, ops, first=rng.randrange(n))
            assert not fx['mismatch']
            for k, order in enumerate(fx['rounds']):
                part = fx['played'][k * n:(k + 1) * n]
                assert part == order[:len(part)], (k, part, order)
            assert fx['played'] == run(fixed, n, seed, ops, gapless=False, first=fx['played'][0])['played']
    kinds = ['end', 'end', 'next', 'next_w', 'prev', 'prev_w', 'release']
    for n in (3, 5, 9):
        for seed in range(25):
            rng = random.Random(2000 * n + seed)
            ops = [rng.choice(kinds) for _ in range(3 * n)]
            first = rng.randrange(n)
            fx = run(fixed, n, seed, ops, first=first)
            ref = run(fixed, n, seed, ops, gapless=False, first=first)
            assert fx['played'] == ref['played'], (ops, fx['played'], ref['played'])
            assert not fx['mismatch']
            check_forward(fx)
    say('Next inside and outside the pre-open window, B1 releases and gapless switches (75 random scenarios of 3, '
        '5 and 9 songs): every round in its order, each song once; with Previous mixed in (75 more): the same '
        'songs with Gapless on and off, the swap always plays the song the list moves to, no forward move repeats '
        'the song just played')

    # 6. Previous right after the list was built, then the end of that song
    for n in (4, 6):
        ops = ['prev', 'end', 'end']
        fx = run(fixed, n, 7, ops); st = run(stock, n, 7, ops)
        st_ng = run(stock, n, 7, ops, gapless=False)
        o = fx['rounds'][0]
        assert fx['played'] == [o[0], o[1], o[2], o[3]], (fx['played'], o)
        say(f'Previous on the first song, {n} songs: order {o}; stock (Gapless off) {st_ng["played"]}, '
            f'stock (Gapless on) {st["played"]}, B18 {fx["played"]}')
        assert st_ng['played'][1] == st_ng['played'][2], 'stock replays the song after an early Previous'

    # 7. play modes: get_gapless_next asks get_gpl_rn only in mode 4, and the random list is not changed in 0-3
    for img, name in ((stock, 'stock'), (fixed, 'B18')):
        for mode in range(5):
            p = Player(img, 5, 9)
            p.pick(2)
            ls = p.c.alloc(0x100)
            p.c.m.w32(LIST_SERVICE, ls)
            p.c.m.w32(ls + 0x18, p.nodes[2])
            p.c.m.w32(ls + 0x60, p.nodes[0])
            p.c.stubs[GET_PLAY_MODE] = lambda c, mode=mode: mode
            arg = p.c.alloc(0x100)
            s0 = p.state(); h0 = len(p.c.hits)
            p.c.call(GET_GAPLESS_NEXT, arg)
            asked = GPL_RN in p.c.hits[h0:]
            assert asked == (mode == 4), (name, mode)
            if mode != 4 or name == 'B18':
                assert p.state() == s0, (name, mode, s0, p.state())
            else:
                assert p.state()['next'] == (s0['next'] + 1) % 5
    say('play modes 0-3: get_gpl_rn is not called and the random list is unchanged (stock and B18); mode 4: '
        'stock advances next_idx, B18 leaves the list unchanged')

    # 8. with B1 applied as well (the functions emulated here are not touched by B1)
    if b1img is not None:
        for n in (4, 9):
            ops = ['end', 'release', 'end', 'next_w', 'end', 'prev_w', 'end'] * 2
            a = run(b1img, n, 5, ops); b = run(fixed, n, 5, ops)
            assert a == b
        say('B1 + B18: the same results as B18 alone')
    return out


def check_forward(res):
    """A forward move (end, release, next) never gives the song just played."""
    last = res['played'][0]
    for (op, pre, s) in res['events']:
        if s == 'DIR':
            break
        if op in ('end', 'release', 'next', 'next_w'):
            assert s != last, ('repeat', op, s, res['events'])
        last = s


def other_patch_ranges():
    out = []
    for p in sorted(glob.glob(os.path.join(REPO, 'research', 'work', '*', 'patch.json'))):
        if os.path.basename(os.path.dirname(p)) == 'B18':
            continue
        j = json.load(open(p, encoding='utf-8'))
        for e in j.get('edits', []):
            if 'file_offset' in e:
                off = int(e['file_offset'], 16)
            elif 'va' in e and int(e['va'], 16) < 0xa00000:
                off = int(e['va'], 16) - BASE
            else:
                continue
            n = len(bytes.fromhex(e.get('new', e.get('orig', ''))))
            out.append((off, off + n, f'{j.get("id")} {e.get("va")}'))
    return out


def main():
    player, out_dir = sys.argv[1], sys.argv[2]
    b1_spec = sys.argv[3] if len(sys.argv) > 3 else os.path.join(REPO, 'research', 'work', 'B1', 'patch.json')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))

    # PLT names
    rel = elf.get_section_by_name('.rel.plt'); dyn = elf.get_section(rel['sh_link'])
    plt = elf.get_section_by_name('.plt')['sh_addr']
    names = {plt + 32 + 16 * i: dyn.get_symbol(r['r_info_sym']).name for i, r in enumerate(rel.iter_relocations())}
    for nm, a in PLT.items():
        assert names[a] == nm, (nm, hex(a), names.get(a))

    # stock bytes at the sites
    gpl = stock[GPL_RN - BASE:GPL_RN - BASE + GPL_SIZE]
    assert gpl[:4] == bytes.fromhex('e0ffbd27') and gpl[0x10:0x14] == bytes.fromhex('2290110c'), 'get_gpl_rn prologue'
    assert gpl[0x30:0x34] == bytes.fromhex('6011428c') and gpl[0x94:0x98] == bytes.fromhex('0800e003'), 'get_gpl_rn body'
    assert hashlib.md5(gpl).hexdigest() == GPL_MD5, hashlib.md5(gpl).hexdigest()
    assert stock[PRE_FLAG - BASE:PRE_FLAG - BASE + 4] == bytes.fromhex('3800c0af'), 'get_random_pre flag store'
    assert stock[PRE_FLAG - BASE - 8:PRE_FLAG - BASE] == bytes.fromhex('06006214' '00000000'), 'bne last_idx,-1'
    assert stock[JAL_GPL - BASE:JAL_GPL - BASE + 4] == bytes.fromhex('fb8f110c'), 'jal get_gpl_rn'

    # get_gpl_rn is entered only by the jal in get_gapless_next: no branch or jump into its body, no pointer to it
    ins = g.text_instrs(elf)
    bt = g.branch_targets(ins, GPL_RN, GPL_RN + GPL_SIZE)
    assert bt == [(hex(JAL_GPL), 'jal', hex(GPL_RN))], bt
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    ptrs = [hex(k) for a, b in segs for k in range(a, b - 3, 4)
            if int.from_bytes(stock[k:k + 4], "little") == GPL_RN]
    assert not ptrs, ptrs
    # the flag word in get_random_pre is not a branch target (the branch over it lands after it)
    assert not g.branch_targets(ins, PRE_FLAG, PRE_FLAG + 4), 'flag store is a branch target'

    edits = edits_of()
    # overlap with src/mods.c and every other research/work/*/patch.json
    rng = [(a, b, 'mods.c') for a, b in g.mods_ranges(os.path.join(REPO, 'src', 'mods.c'))] + other_patch_ranges()
    for va, code, _ in edits:
        o = va - BASE
        for a, b, who in rng:
            assert not (a < o + len(code) and o < b), f'overlap {va:#x} with {who} [{a:#x},{b:#x})'
    print(f'overlap: none ({len(rng)} edit ranges of src/mods.c and the other patch.json files)')

    img = bytearray(stock)
    for va, code, _ in edits:
        img[va - BASE:va - BASE + len(code)] = code
    img = bytes(img)

    b1img = None
    if os.path.exists(b1_spec):
        j = json.load(open(b1_spec, encoding='utf-8'))
        b = bytearray(img)
        ok = True
        for e in j['edits']:
            off = int(e['file_offset'], 16); o = bytes.fromhex(e['orig']); n = bytes.fromhex(e['new'])
            ok &= b[off:off + len(o)] == o
            b[off:off + len(n)] = n
        if ok:
            b1img = bytes(b)
        else:
            print('B1 patch.json does not apply on stock + B18: B1 combination skipped')

    for line in emulate(stock, img, b1img):
        print(line)

    spec = {'target': 'usr/project/bin/player', 'id': 'B18',
            'description': 'Shuffle no longer skips a song at a gapless switch',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE),
                       'orig': stock[va - BASE:va - BASE + len(c)].hex(), 'new': c.hex(), 'note': n}
                      for va, c, n in edits]}
    os.makedirs(out_dir, exist_ok=True)
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w', newline='\n'), indent=2)
    print('B18', spec['patched_md5'])


GPL_MD5 = 'a0f7f28b3ef0f9215583d13121c6c837'

if __name__ == '__main__':
    main()
