"""Build F28 (after a restart the resumed song stays paused) for the FW1.1.1 player
(research/investigations/F28.md).

Usage (repository root): python -E -P research/work/F28/scripts/gen_f28.py
Writes research/work/F28/patch.json and gen_output.txt.  Checks: the stock word at the hook, the cave (the rest of
query_all_table) is dead (no call, branch, address pair, GOT entry, GOT + addiu pair, stored pointer or dynamic
symbol), no overlap with src/mods.c, any other research/work/*/patch.json, B1's lossy sites and the HANDOFF caves;
then an emulation of f28_start alone, and of the player's own play-thread code around it: the end of `loop` from the
hook to the call of `decoding`, then `decoding` from its entry through its pause case, the wait, and the resume
(with headphones, and without them, where the decoder is released and reopened at ps+0x18).
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import f28_asm as A                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402
import gen_b19 as b19                                        # noqa: E402
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
B1_LOSSY = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4)]
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
PLAYER = os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
# words B8 (resume read once) and B8b (seek wait) change: F28 must not touch them
B8_WORDS = [0x4338f8, 0x433950, 0x4339b0, 0x875770, 0x530b6c]


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def overlaps(ed):
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F28' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            out += [(p, e['va']) for lo_, hi_ in rs if lo_ < b and a < hi_]
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_RESUMEPAUSE\w*\[\] = \{.*?\n\};', '', t, flags=re.S)
    for a, n in [(int(m.group(1), 16), int(m.group(2))) for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)]:
        out += [('src/mods.c', hex(a + BASE)) for lo_, hi_ in rs if lo_ - BASE < a + n and a < hi_ - BASE]
    for a, n in B1_LOSSY:
        out += [('B1 lossy', hex(a)) for lo_, hi_ in rs if lo_ < a + n and a < hi_]
    for a in B8_WORDS:
        out += [('B8/B8b', hex(a)) for lo_, hi_ in rs if lo_ < a + 4 and a < hi_]
    sec = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read().split('## Code caves in use', 1)[1]
    for line in sec.split('\n## ', 1)[0].split('\n'):
        if not line.startswith('|') or 'F28' in line: continue
        for m in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            a, b = int(m.group(1), 16), int(m.group(2), 16) + 1
            out += [('HANDOFF', hex(a)) for lo_, hi_ in rs if lo_ < b and a < hi_]
    return out


# ------------------------------------------------------------------ emulation

HANDLE = 0x5000


class Env:
    """A Machine with the play service, one song and stubs for everything around the play thread."""

    def __init__(self, patched, flag=1, pos=61234, kind='file', off=0, cmd=0, headset=1):
        import mipsemu
        self.mipsemu = mipsemu
        m = self.m = mipsemu.Machine(PLAYER)
        if patched: A.apply(m)
        self.ev = []
        ps = self.ps = m.malloc(0x1000)
        song = self.song = m.malloc(0x100)
        m.sw(A.PS, ps)
        m.sw(ps + 0, HANDLE)
        m.sw(ps + 0x750, song)
        m.sb(ps + 0x7a5, flag); m.sw(ps + 0x7a8, pos)
        m.sw(ps + 0x6c8, cmd)
        m.sw(ps + 0x18, 777)                              # stale time from nowhere
        m.sw(ps + 0x810, self.cstr('default'))
        if kind == 'cue': m.sw(song + 4, 1); m.sw(song + 0x30, off)
        if kind == 'iso': m.sw(song + 8, 1); m.sw(song + 0x38, off)
        self.headset = headset
        self.tm = m.malloc(0x40)
        self.libc = set()
        for va, name in m.plt.items():                    # logging, locks, conditions, time: no effect here
            if name not in m.lib:
                m.stubs[va] = self.quiet(name)
        S = m.stubs
        S[0x531c04] = self.ret(self.tm)                   # get_cur_date
        S[0x520b80] = self.ret(0)                         # get_log_file: no log file
        S[0x418d20] = self.av_ioctl                       # .pic.av_ioctl
        S[0x418d60] = self.ret(0)                         # .pic.av_delay
        S[0x418d80] = self.ret(0)                         # .pic.av_get_info
        S[0x418dc0] = self.ret(0)                         # .pic.change_decode_alsa_name
        S[0x53d838] = self.ret(0)                         # lg_os_ticks_64bit
        S[0x4c7e2c] = self.notify                         # notify_status
        S[0x4cb634] = self.log('player_win_handler')
        S[0x4bab54] = self.end('decoding')                # where the loop slice stops
        S[0x4b8e74] = self.log('notify_client_start')
        S[0x5409cc] = lambda: self.set(self.headset)      # get_headset_status
        S[0x6860ac] = self.ret(0)                         # ar_manager_get_current_strategy
        S[0x51be70] = self.log('set_dac_mute')
        S[0x51bf6c] = self.log('set_dac_unmute')
        S[0x4c7d70] = self.signal_cmd_done
        S[0x4c24ac] = self.pause_wait                     # pause_play_thread
        S[0x424760] = self.ret(0)                         # refresh_screen
        S[0x4ab7f0] = self.log('release_decoder_handler')
        S[0x4abc50] = self.log('request_close_pcm_device')
        S[0x4cb5a0] = self.ret(0)                         # get_dac_status
        S[0x51b780] = self.log('close_dac_device')
        S[0x684d74] = self.ret(m.lw(ps + 0x810))          # ar_manager_output_device: unchanged
        S[0x4ab394] = self.reopen                         # request_decoder_handler
        S[0x542b98] = self.ret(0)                         # drop_caches
        S[0x466530] = self.ret(0)                         # get_output_mode
        S[0x51b888] = self.ret(0)                         # open_dac_device
        S[0x4baad4] = self.ret(0)                         # playing_song_is_dsd
        S[0x68f4cc] = self.ret(0)                         # hardware_set_pcm_format
        S[0x467584] = self.ret(0)                         # sys_config_get_spdif_mode
        S[0x4bfca0] = self.log('notify_time_cb')
        S[0x436270] = self.ret(0)                         # get_play_gap
        S[0x4356bc] = self.ret(0)                         # get_play_mode
        S[0x4ccb04] = self.ret(0)                         # get_ps_ab_repeat_enable_status
        S[0x4be5c4] = self.end('decoding: after the command (0x4be5c4)')

    def cstr(self, s):
        a = self.m.malloc(len(s) + 1); self.m.write(a, s.encode() + b'\0'); return a

    def quiet(self, name):
        def f(): self.libc.add(name); self.m.r[2] = 0
        return f

    def set(self, v): self.m.r[2] = v
    def ret(self, v): return lambda: self.set(v)

    def log(self, name):
        def f(): self.ev.append(name); self.m.r[2] = 0
        return f

    def end(self, name):
        def f(): self.ev.append('-> ' + name); self.m.r[31] = self.mipsemu.RETMAGIC
        return f

    def av_ioctl(self):
        r = self.m.r
        names = {0x201: 'notify proc', 0x202: 'arg', 0x203: 'PLAY', 0x205: 'PAUSE', 0x207: 'SEEK', 0x110: 'dsd'}
        s = f'av_ioctl({r[4]:#x}, {r[5]:#x} {names.get(r[5], "?")}'
        if r[5] == 0x207: s += f', {r[6]}'
        self.ev.append(s + ')'); r[2] = 0

    def notify(self):
        self.ev.append(f'notify_status: status {self.m.lb(self.ps + 0x6c4)}'); self.m.r[2] = 0

    def signal_cmd_done(self):
        self.m.sw(self.ps + 0x6d0, 0); self.ev.append('signal_cmd_done'); self.m.r[2] = 0

    def pause_wait(self):
        # the play key: player_play_pause_wrap sees status 2 and resume_play signals the condition; no new command
        self.ev.append(f'pause_play_thread (waits; status {self.m.lb(self.ps + 0x6c4)}, time {self.m.lw(self.ps + 0x18)})'
                       ' ... play key -> resume_play')
        self.m.r[2] = 0

    def reopen(self):
        self.ev.append('request_decoder_handler (reopen)'); self.m.r[2] = HANDLE

    def run(self, pc, frame=0x900):
        m = self.m
        fp = self.mipsemu.STK_HI - 0x4000
        m.r[29] = m.r[30] = fp - frame
        m.r[31] = self.mipsemu.RETMAGIC
        m.run(pc, 10 ** 7)


def run_loop_slice(env):
    """The end of loop from the hook's argument set-up (0x4b8ab0) to its call of decoding."""
    env.run(0x4b8ab0, frame=0x800)


def run_decoding(env):
    """decoding from its entry to the end of its first command (stops at 0x4be5c4)."""
    m = env.m
    m.stubs.pop(0x4bab54)                     # now run decoding itself
    env.run(0x4bab54, frame=0x278)


def emulate(log):
    import mipsemu
    ok = True
    lab = A.labels()
    # 1. f28_start alone
    cases = [
        # name, kwargs, want 0x203 call, want time, want cmd
        ('not a resume start (flag 0)', dict(flag=0), True, 777, 0),
        ('resume, command already pending (3)', dict(cmd=3), True, 777, 3),
        ('resume "position", plain file', dict(pos=61234), False, 61234, 2),
        ('resume "song", plain file', dict(pos=0), False, 0, 2),
        ('resume "position", cue track', dict(pos=61234, kind='cue', off=1200000), False, 1261234, 2),
        ('resume "position", iso track', dict(pos=61234, kind='iso', off=900000), False, 961234, 2),
    ]
    for name, kw, want_play, want_t, want_cmd in cases:
        e = Env(True, **kw)
        m = e.m
        e.m.call(lab['f28_start'], HANDLE, 0x203, 0, 0)
        played = any('PLAY' in x for x in e.ev)
        t, c, f = m.lw(e.ps + 0x18), m.lw(e.ps + 0x6c8), m.lw(e.ps + 0x6d0)
        good = played == want_play and t == want_t and c == want_cmd and f == (0 if want_play else 1)
        ok &= good
        log(('ok   ' if good else 'FAIL ') + f'f28_start, {name}: started {played}, time {t}, command {c}, flag {f}')
    # 2. the play thread around it, stock and F28
    for patched in (False, True):
        for headset in (1, 0):
            e = Env(patched, pos=61234, kind='cue', off=1200000, headset=headset)
            run_loop_slice(e)
            after_loop = list(e.ev)
            e.ev.clear()
            run_decoding(e)
            log(f'== {"F28" if patched else "stock"}, headphones {"in" if headset else "out"}, '
                f'resume "position" 61234 ms into a cue track at 1200000 ms')
            for x in after_loop: log('   loop:     ' + x)
            log(f'   (memory flag {e.m.lb(e.ps + 0x7a5)}, ps+0x748 {e.m.lw(e.ps + 0x748)})')
            for x in e.ev: log('   decoding: ' + x)
            ev = after_loop + e.ev
            if not patched:
                good = after_loop[0].startswith('av_ioctl(0x5000, 0x203')
            else:
                first_play = next(i for i, x in enumerate(ev) if 'PLAY' in x)
                wait = next(i for i, x in enumerate(ev) if x.startswith('pause_play_thread'))
                seek = [x for x in e.ev if 'SEEK' in x]
                good = (wait < first_play and 'time 1261234' in ev[wait] and
                        any('status 2' in x for x in ev[:wait]) and
                        e.m.lb(e.ps + 0x6c4) == 1 and e.m.lw(e.ps + 0x6d0) == 0 and e.m.lw(e.ps + 0x6c8) == 0 and
                        e.m.lw(e.ps + 0x748) == 61234 and
                        (headset or seek == ['av_ioctl(0x5000, 0x207 SEEK, 1261234)']))
            ok &= good
            log(('ok   ' if good else 'FAIL ') + ('stock starts at once' if not patched else
                'no PLAY before the wait, status 2 shown, PLAY after the play key' +
                ('' if headset else ', reopened and seeked to the resume point')))
            libc = e.libc
    # 3. F28, an ordinary start (no resume record): the loop starts the song as stock
    e = Env(True, flag=0, pos=0)
    run_loop_slice(e)
    good = e.ev[:2] == ['av_ioctl(0x5000, 0x203 PLAY)', 'notify_status: status 1'] and e.m.lw(e.ps + 0x6c8) == 0
    ok &= good
    log(('ok   ' if good else 'FAIL ') + 'F28, an ordinary start (memory flag 0): loop: ' + '; '.join(e.ev))
    log('libc calls reached (stubbed, no effect): ' + ', '.join(sorted(libc)))
    return ok


def main():
    stock = open(PLAYER, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    ed = A.edits()
    for va, new, want, _ in ed:
        if want is not None:
            assert dis(stock[va - BASE:va - BASE + 4 * len(want)], va) == want, hex(va)
    assert dis(stock[A.SITE + 4 - BASE:A.SITE + 8 - BASE], A.SITE + 4) == ['nop']
    log('stock word at the hook: jal 0x418d20 (.pic.av_ioctl), delay slot nop')
    elf = ELFFile(open(PLAYER, 'rb'))
    ins = b19.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['query_all_table']
    assert (z['st_value'], z['st_value'] + z['st_size']) == A.FUNC, (hex(z['st_value']), z['st_size'])
    g.check_dead(stock, ins, segs, A.FUNC[0], A.FUNC[1], {A.FUNC[0]})
    assert not b19.check_got(ins, b19.got_words(PLAYER), *A.FUNC)
    assert not [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if A.FUNC[0] <= s['st_value'] < A.FUNC[1]]
    code = ed[-1][1]
    assert A.CAVE[0] + len(code) <= A.CAVE[1]
    log(f'cave: query_all_table {A.FUNC[0]:#x}-{A.FUNC[1]:#x} dead; F28 at {A.CAVE[0]:#x}-{A.CAVE[0] + len(code) - 1:#x} '
        f'({len(code)} bytes; F27 keeps 0x476afc-0x476b63; free after it: {A.CAVE[0] + len(code):#x}-{A.CAVE[1] - 1:#x})')
    ov = overlaps(ed)
    assert not ov, ov
    log("overlap: none with src/mods.c, research/work/*/patch.json, B1's lossy sites, the B8/B8b words, HANDOFF caves")
    log(f'{A.SITE:#x}: ' + '; '.join(dis(ed[0][1], A.SITE)) + f'  ({ed[0][3]})')
    log('f28_start:')
    for x in md.disasm(code, A.CAVE[0]):
        log(f'   {x.address:#x}: {x.bytes.hex()}  {x.mnemonic} {x.op_str}')
    assert emulate(log), 'emulation failed'
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    spec = {'target': 'usr/project/bin/player', 'id': 'F28',
            'description': 'Resume paused: after a restart the resumed song is loaded at its place but does not start '
                           '(the play key starts it); with resume mode off nothing changes',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(bytes(fixed)).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    json.dump(spec, open(os.path.join(REPO, 'research', 'work', 'F28', 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F28 -> {spec["patched_md5"]}')
    open(os.path.join(REPO, 'research', 'work', 'F28', 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
