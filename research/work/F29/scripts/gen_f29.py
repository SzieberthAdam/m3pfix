"""Build F29 (wake to Now Playing) for the FW1.1.1 player (research/investigations/F29.md).

Usage (repository root): python -E -P research/work/F29/scripts/gen_f29.py
Writes research/work/F29/patch.json and gen_output.txt.  Checks: the stock words at both hooks (no branch lands on
them or on their delay slots), the player functions f29_asm uses (symbol table), the cave (the rest of
query_all_table) is dead (no call, branch, address pair, GOT entry, GOT + addiu pair, stored pointer or dynamic
symbol), the .bss flag word lies in the zero-filled page tail, unreferenced by the player and by the other mods' .bss
words, no overlap with src/mods.c, src/datetime.c, any other research/work/*/patch.json, B1's lossy sites and the
HANDOFF caves; then an emulation: the decision (f29_go) on window stacks built in memory with the player's own
find_win_by_id, get_cur_window, get_play_status, get_app_status, get_lock_screen_status, check_scanning and
get_cur_dialog; the stock and patched wake slice of power_key_screen_action and unlock slice of content_view_destroy,
with the posted actions run afterwards as the UI thread would.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import f29_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402
import gen_b19 as b19                                        # noqa: E402
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]
# .bss words other mods use (HANDOFF; F25 claims 0xb29c00-0xb29dff, F19 0xb29e00-0xb29e17, F2 0xb29ffc)
OTHER_BSS = [(0xb29a10, 0xb29c00), (0xb29c00, 0xb29e00), (0xb29e00, 0xb29e18), (0xb29ffc, 0xb2a000)]
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
PLAYER = os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
APP_DATA, PS, D_MANAGER, IS_SCANNING = 0xaf10a0, 0xaf1424, 0xaf10c0, 0xaf1495


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F29' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va']) for lo_, hi_ in rs if lo_ < b and a < hi_]
    for src in ('mods.c', 'datetime.c'):
        path = os.path.join(REPO, 'src', src)
        if not os.path.exists(path): continue
        t = open(path, encoding='utf-8', errors='replace').read()
        t = re.sub(r'E_WAKENP\w*\[\] = \{.*?\n\};', '', t, flags=re.S)   # F29's own rows
        for a, n in [(int(m.group(1), 16), int(m.group(2))) for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
            out += [('src/' + src, hex(a + BASE)) for lo_, hi_ in rs if lo_ - BASE < a + n and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    sec = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read().split('## Code caves in use', 1)[1]
    for line in sec.split('\n## ', 1)[0].split('\n'):
        if not line.startswith('|') or 'F29' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            a, b = int(m.group(1), 16), int(m.group(2), 16) + 1
            out += [('HANDOFF', hex(a)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


# ------------------------------------------------------------------ emulation

class Env:
    """The player with (or without) F29, an app_data with a window stack (TAILQ as window_stack.c keeps it: head
    {first, last}, links at window +0x10 next / +0x14 prev, id at +0x40), the play service and the dialog manager."""

    def __init__(self, patched, stack=(2,), play=1, app=0, lock=0, scanning=0, dialog=False, flag=0, refuse=()):
        import mipsemu
        self.mipsemu = mipsemu
        m = self.m = mipsemu.Machine(PLAYER)
        if patched: A.apply(m)
        self.ev, self.queue, self.libc = [], [], set()
        self.refuse = set(refuse)
        ad = self.ad = m.malloc(0x100)
        m.sw(APP_DATA, ad)
        self.head = m.malloc(8)
        m.sw(ad + 4, self.head)
        m.sw(self.head, 0); m.sw(self.head + 4, self.head)        # empty: last = &first
        for i in stack: self.push(i)
        m.sw(ad + 0x44, app)
        m.sw(ad + 0x80, lock)
        if play is None:
            m.sw(PS, 0)                                            # no play service: get_play_status -1
        else:
            ps = m.malloc(0x1000); m.sw(PS, ps); m.sb(ps + 0x6c4, play)
        m.sb(IS_SCANNING, scanning)
        if dialog:
            dm, dl, node, d = m.malloc(0x40), m.malloc(8), m.malloc(8), m.malloc(0x40)
            m.sw(D_MANAGER, dm); m.sw(dm + 0x20, dl)              # get_cur_dialog: *(*(dm+0x20)+4) = last node,
            m.sw(dl, node); m.sw(dl + 4, node)                    # its word 0 the dialog
            m.sw(node, d); m.sw(node + 4, 0)
        else:
            m.sw(D_MANAGER, 0)
        m.sw(A.FLAG, flag)
        for va, name in m.plt.items():
            if name not in m.lib: m.stubs[va] = self.quiet(name)
        S = m.stubs
        S[0x424ce0] = self.ret(1)                                  # is_ui_thread
        S[0x531c04] = self.end('get_cur_date (end of the slice)')
        S[0x520b80] = self.ret(0)                                  # get_log_file
        S[0x53d838] = self.ret(0)                                  # lg_os_ticks_64bit
        S[A.F['send_msg']] = self.send_msg
        S[A.F['set_backlight_normal']] = self.log('set_backlight_normal')
        S[0x424e5c] = lambda: self.logv('set_screen_status', self.m.r[4])
        S[A.F['show_playing_win_action']] = self.show_playing
        S[A.F['dismiss_window_wrap']] = self.dismiss
        S[0x5abc20] = self.show_home                               # show_m5_home_win
        S[0x47c710] = self.ret(1)                                  # is_language_table_exist
        S[0x6622bc] = self.log('show_init_language_win')

    # window stack in emulated memory
    def push(self, wid):
        m, h = self.m, self.head
        w = m.malloc(0x80); m.sw(w + 0x40, wid)
        last = m.lw(h + 4)
        m.sw(w + 0x10, 0); m.sw(w + 0x14, last); m.sw(last, w); m.sw(h + 4, w + 0x10)
        return w

    def unlink(self, w):
        m, h = self.m, self.head
        nxt, prv = m.lw(w + 0x10), m.lw(w + 0x14)
        if nxt: m.sw(nxt + 0x14, prv)
        else: m.sw(h + 4, prv)
        m.sw(prv, nxt)

    def ids(self):
        out, w = [], self.m.lw(self.head)
        while w:
            out.append(self.m.lw(w + 0x40)); w = self.m.lw(w + 0x10)
        return out

    # stubs
    def quiet(self, name):
        def f(): self.libc.add(name); self.m.r[2] = 0
        return f

    def ret(self, v): return lambda: self.m.r.__setitem__(2, v)

    def log(self, name):
        def f(): self.ev.append(name); self.m.r[2] = 0
        return f

    def logv(self, name, v): self.ev.append(f'{name}({v:#x})'); self.m.r[2] = 0

    def end(self, name):
        def f(): self.m.r[31] = self.mipsemu.RETMAGIC; self.m.r[2] = 0
        return f

    def send_msg(self):
        r = self.m.r
        self.queue.append((r[4], r[5], r[6]))
        name = {A.labels()['f29_go']: 'f29_go'}.get(r[5], f'{r[5]:#x}')
        self.ev.append(f'send_msg({r[4]:#x}, {name}, {r[6]})'); r[2] = 0

    def show_playing(self):
        self.ev.append('show_playing_win_action'); self.push(1); self.m.r[2] = 0

    def show_home(self):
        self.ev.append('show_m5_home_win'); self.push(2); self.m.r[2] = 0

    def dismiss(self):
        r = self.m.r
        w, wid = r[4], self.m.lw(r[4] + 0x40)
        assert r[5] == 0
        assert self.m.lw(self.m.lw(self.m.lw(self.head + 4) + 4)) == w, 'dismissed a window that is not on top'
        self.ev.append(f'dismiss_window_wrap(win {wid:#x})')
        if wid not in self.refuse: self.unlink(w)
        r[2] = 0

    def run_posted(self):
        """The UI thread later: run the posted 0x186a7 actions in order."""
        while self.queue:
            msg, fn, arg = self.queue.pop(0)
            if msg == A.MSG_ACTION:
                self.m.call(fn, arg)

    def run_slice(self, pc, frame, ra_off):
        m = self.m
        fp = self.mipsemu.STK_HI - 0x4000
        m.r[29] = m.r[30] = fp
        m.sw(fp + ra_off, self.mipsemu.RETMAGIC)
        m.r[31] = self.mipsemu.RETMAGIC
        m.run(pc, 10 ** 7)


def show(ids): return '[' + ', '.join(f'{i:#x}' for i in ids) + ']'


def emulate(log):
    ok = True
    go = A.labels()['f29_go']
    # 1. the decision alone
    cases = [
        # name, kwargs, wanted stack, wanted events
        ('playing, Home only', dict(stack=(2,)), (2, 1), ['show_playing_win_action']),
        ('playing, Settings over Home', dict(stack=(2, 0x27)), (2, 0x27, 1), ['show_playing_win_action']),
        ('playing, Now Playing on top', dict(stack=(2, 1)), (2, 1), []),
        ('playing, EQ and a list over Now Playing', dict(stack=(2, 1, 0x30, 0x31)), (2, 1),
         ['dismiss_window_wrap(win 0x31)', 'dismiss_window_wrap(win 0x30)']),
        ('playing, a window over Now Playing refuses', dict(stack=(2, 1, 0x30), refuse={0x30}), (2, 1, 0x30),
         ['dismiss_window_wrap(win 0x30)']),
        ('playing, 20 windows over Now Playing (16 rounds)', dict(stack=(2, 1) + tuple(range(0x40, 0x54))),
         (2, 1, 0x40, 0x41, 0x42, 0x43), [f'dismiss_window_wrap(win {i:#x})' for i in range(0x53, 0x43, -1)]),
        ('playing, the lock window 0x14 on top (status 0)', dict(stack=(2, 0x14)), (2, 0x14), []),
        ('playing, Now Playing under the lock window', dict(stack=(2, 1, 0x14)), (2, 1, 0x14), []),
        ('playing, Home above Now Playing (not stock)', dict(stack=(1, 2)), (1, 2), []),
        ('playing, empty stack', dict(stack=()), (), []),
        ('paused (2)', dict(play=2), (2,), []),
        ('paused (7)', dict(play=7), (2,), []),
        ('stopped (3)', dict(play=3), (2,), []),
        ('end of list (8)', dict(play=8), (2,), []),
        ('idle (0)', dict(play=0), (2,), []),
        ('no play service (-1)', dict(play=None), (2,), []),
        ('playing, app status 2', dict(app=2), (2,), []),
        ('playing, app status 4 (USB)', dict(app=4), (2,), []),
        ('playing, lock status 1', dict(lock=1, stack=(2, 1, 0x14)), (2, 1, 0x14), []),
        ('playing, scanning', dict(scanning=1, stack=(2, 1, 0x30)), (2, 1, 0x30), []),
        ('playing, a dialog is up', dict(dialog=True, stack=(2, 1, 0x30)), (2, 1, 0x30), []),
    ]
    for name, kw, want_stack, want_ev in cases:
        e = Env(True, **kw)
        e.m.call(go, 0)
        good = tuple(e.ids()) == want_stack and e.ev == want_ev
        ok &= good
        log(('ok   ' if good else 'FAIL ') + f'f29_go, {name}: {show(e.ids())}; ' + ('; '.join(e.ev) or 'nothing'))
    # 2. the wake slice of power_key_screen_action (0x4a0fc0 .. the log at 0x4a1014), stock and patched
    for patched in (False, True):
        for lock, stack in ((0, (2, 0x27)), (0, (2, 1, 0x30)), (1, (2, 0x27, 0x14))):
            e = Env(patched, stack=stack, lock=lock)
            e.run_slice(0x4a0fc0, 0x80, 0x7c)
            sync = list(e.ev); flag = e.m.lw(A.FLAG)
            e.ev.clear(); e.run_posted()
            name = f'{"F29" if patched else "stock"} wake, lock status {lock}, stack {show(stack)}'
            if not patched:
                good = sync == ['set_backlight_normal', 'set_screen_status(0x1)', 'send_msg(0x186b2, 0x0, 0)'] \
                    and tuple(e.ids()) == stack
            elif lock:
                good = sync == ['set_backlight_normal', 'set_screen_status(0x1)', 'send_msg(0x186b2, 0x0, 0)'] \
                    and flag == 1 and tuple(e.ids()) == stack
            else:
                good = sync == ['send_msg(0x186a7, f29_go, 0)', 'set_backlight_normal', 'set_screen_status(0x1)',
                                'send_msg(0x186b2, 0x0, 0)'] and flag == 0 and e.ids()[-1] == 1 \
                    and e.ids().count(1) == 1
            ok &= good
            log(('ok   ' if good else 'FAIL ') + f'{name}: ' + '; '.join(sync) + f'; flag {flag}; posted: '
                + ('; '.join(e.ev) or 'nothing') + f'; now {show(e.ids())}')
    # 3. the unlock slice of content_view_destroy (0x668850 .. its return), stock and patched
    for patched in (False, True):
        for flag, play, stack in ((1, 1, ()), (1, 1, (2, 0x27)), (1, 1, (2, 1, 0x30)), (0, 1, (2, 0x27)),
                                  (1, 2, (2, 0x27))):
            e = Env(patched, stack=stack, lock=1, play=play, flag=flag)
            e.run_slice(0x668850, 0x78, 0x74)
            sync = list(e.ev); lock_after = e.m.lw(e.ad + 0x80); flag_after = e.m.lw(A.FLAG)
            e.ev.clear(); e.run_posted()
            name = (f'{"F29" if patched else "stock"} unlock, pending {flag}, play status {play}, '
                    f'below {show(stack)}')
            home = ['show_m5_home_win'] if 2 not in stack else []
            if not patched or not flag:
                good = sync == home and not e.ev and lock_after == 0
                want = list(stack) + ([2] if home else [])
                good &= e.ids() == want
            else:
                good = sync == ['send_msg(0x186a7, f29_go, 0)'] + home and lock_after == 0 and flag_after == 0
                if play == 1: good &= e.ids()[-1] == 1 and e.ids().count(1) == 1
                else: good &= not e.ev
            ok &= good
            log(('ok   ' if good else 'FAIL ') + f'{name}: ' + ('; '.join(sync) or 'nothing') +
                f'; lock status {lock_after}, flag {flag_after}; posted: ' + ('; '.join(e.ev) or 'nothing') +
                f'; now {show(e.ids())}')
    # 4. the whole sequence: playing on Settings, lock screen on; wake (lock up) -> unlock -> Now Playing
    e = Env(True, stack=(2, 0x27, 0x14), lock=1)
    e.run_slice(0x4a0fc0, 0x80, 0x7c); e.run_posted()
    e.unlink(e.m.lw(e.m.lw(e.m.lw(e.head + 4) + 4)))      # the swipe: dismiss_window unlinks the lock window ...
    e.ev.clear()
    e.run_slice(0x668850, 0x78, 0x74); e.run_posted()      # ... and destroys it
    good = e.ids() == [2, 0x27, 1] and e.m.lw(A.FLAG) == 0
    ok &= good
    log(('ok   ' if good else 'FAIL ') + 'F29 sequence, playing on Settings, lock on: wake (pending), unlock: '
        + '; '.join(e.ev) + f'; now {show(e.ids())}')
    # 5. F26: the lock screen shown and unlocked with the screen on (no wake in between): stock unlock
    e = Env(True, stack=(2,), lock=1)
    e.run_slice(0x668850, 0x78, 0x74); e.run_posted()
    good = e.ids() == [2] and not e.queue
    ok &= good
    log(('ok   ' if good else 'FAIL ') + 'F29, F26 lock tapped and unlocked without a wake: unlock as stock, '
        + f'now {show(e.ids())}')
    log('libc calls reached (stubbed, no effect): ' + (', '.join(sorted(e.libc)) or 'none'))
    return ok


def main():
    stock = open(PLAYER, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    elf = ELFFile(open(PLAYER, 'rb'))
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    for n, a in A.F.items():
        assert sym[n]['st_value'] == a and sym[n]['st_info']['type'] == 'STT_FUNC', n
    log('player functions: ' + ', '.join(f'{n} {a:#x}' for n, a in A.F.items()))
    ins = b19.text_instrs(elf)
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            assert dis(stock[va - BASE:va - BASE + 4 * len(want)], va) == want, hex(va)
            assert not g.branch_targets(ins, va, va + 8, exclude=(0, 0)), hex(va)
    assert dis(stock[0x668850 - BASE:0x668854 - BASE], 0x668850) == ['move $a0, $zero']
    log('stock words: 0x4a0fd4 jal set_backlight_normal; nop (screen-on branch, entered at 0x4a0dfc/0x4a0fc0); '
        '0x668854 jal set_lock_screen_status; nop (a0 = 0 set at 0x668850); no branch lands on either or its slot')
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    z = sym['query_all_table']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.FUNC
    g.check_dead(stock, ins, segs, A.FUNC[0], A.FUNC[1], {A.FUNC[0]})
    assert not b19.check_got(ins, b19.got_words(PLAYER), *A.FUNC)
    assert not [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.FUNC[0] <= s['st_value'] < A.FUNC[1]]
    code = ed[-1][1]
    assert A.CAVE[0] + len(code) <= A.CAVE[1]
    log(f'cave: query_all_table {A.FUNC[0]:#x}-{A.FUNC[1]:#x} dead; F29 at {A.CAVE[0]:#x}-{A.CAVE[0] + len(code) - 1:#x} '
        f'({len(code)} bytes; F27 0x476afc-0x476b63, F28 0x476b68-0x476bcb; free after it: '
        f'{A.CAVE[0] + len(code):#x}-{A.CAVE[1] - 1:#x}, {A.CAVE[1] - A.CAVE[0] - len(code)} bytes)')
    bss_end = max(p['p_vaddr'] + p['p_memsz'] for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD')
    assert bss_end <= A.FLAG and A.FLAG + 4 <= (bss_end + 0xfff) & ~0xfff
    assert not g.check_bss_unused(ins, A.FLAG, A.FLAG + 4)
    assert not [s for s in sym.values() if s['st_value'] <= A.FLAG < s['st_value'] + max(s['st_size'], 1)]
    assert not [r for r in OTHER_BSS if r[0] < A.FLAG + 4 and A.FLAG < r[1]]
    log(f'.bss flag {A.FLAG:#x}: beyond the last segment end {bss_end:#x}, in its zero-filled page, no symbol, '
        'unreferenced by the player, outside the words of F2, F19, F24, F25, B12, B15, B22, F1, N3b')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, src/datetime.c, research/work/*/patch.json, B1's lossy sites, HANDOFF caves")
    lab = A.labels()
    for va, new, want, note in ed[:2]:
        log(f'{va:#x}: {stock[va - BASE:va - BASE + 4].hex()} -> {new.hex()}  ' + '; '.join(dis(new, va)) + f'  ({note})')
    log('code (' + ', '.join(f'{k} {v:#x}' for k, v in lab.items() if not k.startswith('f29_w') and
                                not k.startswith('f29_u') or k in ('f29_wake', 'f29_unlock')) + '):')
    for x in md.disasm(code, A.CAVE[0]):
        name = [k for k, v in lab.items() if v == x.address]
        log(f'   {x.address:#x}: {x.bytes.hex()}  {x.mnemonic} {x.op_str}' + (f'   <{", ".join(name)}>' if name else ''))
    assert emulate(log), 'emulation failed'
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    spec = {'target': 'usr/project/bin/player', 'id': 'F29',
            'description': 'Wake to Now Playing: when the screen comes back on (power key, or a touch with F2) while '
                           'music is playing, Now Playing is shown (the windows above an existing Now Playing are '
                           'closed, otherwise it is opened as from Home); with the lock screen up, this happens at '
                           'the unlock; when nothing is playing everything stays stock',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(bytes(fixed)).hexdigest(),
            'bss': f'{A.FLAG:#x}-{A.FLAG + 3:#x} (pending flag: 1 = woken with the lock screen up)',
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(REPO, 'research', 'work', 'F29', 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F29 -> {spec["patched_md5"]}')
    open(os.path.join(REPO, 'research', 'work', 'F29', 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
