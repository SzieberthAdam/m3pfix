"""Emulation for F25: the player's own code with the F25 edits (mipsemu), libc's strftime/snprintf/sprintf/time and
MiniGUI as Python stubs.

- dt_fmt: every slot and variant, 12/24 h by the flags and sysconfig+0x18 (and no sysconfig), hours 0/11/12/13/23,
  the weekday/month names ("%%s", "%%1$s", "%%2$s"), buffer sizes (snprintf truncation, no byte written past the size),
  an empty format (nothing written, v0 = 0), no '%' in the result (get_text not called);
- status bar: the player's toolbar_update_time_action and the init_toolbar block (create_text_view text, fixed width
  from the block), the lazy 250 ms timer (BAR_SEC only, created once), dt_tick (posts toolbar_update_time_action only
  at a new second, screen on, app status 0);
- lock screen: each draw site run from the site to the end of its stock block in a synthetic frame (factory default
  and other formats; an empty format runs the stock code and gives the stock text), draw_dial1's font switch, draw_dial3's
  12 h hour, the whole draw_dial0 and draw_dial1 with the DrawTextEx2 texts captured, the timer period and
  dt_ls_action's per-second redraw.

Usage (repository root): python -E -P research/work/F25/scripts/f25_emu.py
"""
import os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import mipsemu                     # noqa: E402
import f25_asm as A                # noqa: E402

PLAYER = os.path.join(REPO, 'firmware', 'rootfs', 'out', 'usr', 'project', 'bin', 'player')
s32 = mipsemu.s32
WEEK_EN = ['Sun.', 'Mon.', 'Tues.', 'Wed.', 'Thur.', 'Fri.', 'Sat.']
MON_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec']
KEYS_W = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']
KEYS_M = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sept', 'oct', 'nov', 'dec']
TEXT_EN = dict(zip(KEYS_W, WEEK_EN), **dict(zip(KEYS_M, MON_EN)))
TEXT_HU = dict(zip(KEYS_W, ['vasárnap', 'hétfő', 'kedd', 'szerda', 'csütörtök', 'péntek', 'szombat']),
               **dict(zip(KEYS_M, ['január', 'február', 'március', 'április', 'május', 'június', 'július',
                                   'augusztus', 'szeptember', 'október', 'november', 'december'])))


class Stop(Exception):
    pass


# ------------------------------------------------------------------ libc models (glibc, "C" locale)

def strftime(fmt, tm):
    """glibc strftime for the directives the PC tool uses: %H %I %M %S %y %Y %m %d %e %p %%, GNU flag '-'"""
    sec, mn, hour, mday, mon, year = tm[:6]
    out = bytearray(); i = 0
    while i < len(fmt):
        c = fmt[i:i + 1]
        if c != b'%':
            out += c; i += 1; continue
        i += 1
        flag = b''
        if fmt[i:i + 1] == b'-':
            flag = b'-'; i += 1
        d = fmt[i:i + 1]; i += 1
        def num(v, w, pad='0'):
            s = str(v)
            if flag == b'-': return s.encode()
            return s.rjust(w, pad).encode()
        if d == b'H': out += num(hour, 2)
        elif d == b'I': out += num(hour % 12 or 12, 2)
        elif d == b'M': out += num(mn, 2)
        elif d == b'S': out += num(sec, 2)
        elif d == b'y': out += num((year + 1900) % 100, 2)
        elif d == b'Y': out += str(year + 1900).encode()
        elif d == b'm': out += num(mon + 1, 2)
        elif d == b'd': out += num(mday, 2)
        elif d == b'e': out += num(mday, 2, ' ')
        elif d == b'p': out += b'AM' if hour < 12 else b'PM'
        elif d == b'%': out += b'%'
        else: raise ValueError('directive not modelled: %' + d.decode())
    return bytes(out)


def printf(fmt, args):
    """glibc printf for %s %d %u with flags 0/width, '%%' and positional %N$ (args: callable index -> value)"""
    out = bytearray(); i = 0; seq = 0
    pat = re.compile(rb'%(?:(\d+)\$)?(-?0?)(\d*)([sdu%])')
    while i < len(fmt):
        mt = pat.match(fmt, i)
        if fmt[i:i + 1] != b'%':
            out += fmt[i:i + 1]; i += 1; continue
        assert mt, fmt[i:]
        i = mt.end()
        pos, fl, w, conv = mt.groups()
        if conv == b'%':
            out += b'%'; continue
        if pos: k = int(pos) - 1
        else: k = seq; seq += 1
        v = args(k)
        if conv == b's': s = v
        else: s = str(s32(v) if conv == b'd' else v).encode()
        w = int(w) if w else 0
        if len(s) < w:
            s = s.rjust(w, b'0' if b'0' in fl and conv != b's' else b' ')
        out += s
    return bytes(out)


class World:
    def __init__(self, settings=None, lang_text=TEXT_EN, cur_lang=2):
        m = self.m = mipsemu.Machine(PLAYER)
        A.apply(m, settings)
        self.settings = dict(A.DEFAULT, **(settings or {}))
        self.text = lang_text; self.cur_lang = cur_lang
        self.get_text_calls = 0; self.now = 1766480000; self.screen = 1; self.app = 0
        self.log = []
        self.sysconfig = m.malloc(0x100)
        m.sw(A.SYSCONFIG, self.sysconfig)
        self.tm = m.malloc(0x2c)
        self.strs = {}
        lib = {}
        def cstr(p):
            b = bytearray()
            while True:
                c = m.lb(p + len(b))
                if not c: return bytes(b)
                b.append(c)
        self.cstr = cstr
        def stack_arg(k):                 # k-th word argument (0 = a0)
            return m.r[4 + k] if k < 4 else m.lw(m.r[29] + 4 * k)
        def c_strftime():
            buf, mx, fmt, tmp = m.r[4], m.r[5], cstr(m.r[6]), m.r[7]
            tm = [s32(m.lw(tmp + 4 * k)) for k in range(7)]
            s = strftime(fmt, tm)
            self.log.append(('strftime', fmt, s))
            if len(s) + 1 > mx: m.r[2] = 0; return
            m.write(buf, s + b'\0'); m.r[2] = len(s)
        def c_snprintf():
            buf, size, fmt = m.r[4], m.r[5], cstr(m.r[6])
            s = printf(fmt, lambda k: self.argval(fmt, k, stack_arg(3 + k)))
            self.log.append(('snprintf', size, fmt, s))
            if size:
                t = s[:size - 1]; m.write(buf, t + b'\0')
            m.r[2] = len(s)
        def c_sprintf():
            buf, fmt = m.r[4], cstr(m.r[5])
            s = printf(fmt, lambda k: self.argval(fmt, k, stack_arg(2 + k)))
            m.write(buf, s + b'\0'); m.r[2] = len(s)
        def c_time():
            if m.r[4]: m.sw(m.r[4], self.now)
            m.r[2] = self.now
        lib['strftime'] = c_strftime; lib['snprintf'] = c_snprintf; lib['sprintf'] = c_sprintf; lib['time'] = c_time
        self.fonts = []; self.draws = []
        def c_selectfont(): self.fonts.append((m.r[4], m.r[5])); m.r[2] = 0
        def c_draw():
            self.draws.append(cstr(m.r[5]).decode('utf-8')); m.r[2] = 0
        lib['SelectFont'] = c_selectfont; lib['DrawTextEx2'] = c_draw
        self.unstubbed = set()
        for addr, name in m.plt.items():
            if name in lib: m.stubs[addr] = lib[name]
            elif name not in m.lib:
                m.stubs[addr] = (lambda name=name: (self.unstubbed.add(name), m.r.__setitem__(2, 0)))
        def get_text():
            sec, key = cstr(m.r[4]), cstr(m.r[5]).decode()
            assert sec == b'date', sec
            self.get_text_calls += 1
            s = self.text[key].encode('utf-8')
            if s not in self.strs:
                p = m.malloc(len(s) + 1); m.write(p, s + b'\0'); self.strs[s] = p
            m.r[2] = self.strs[s]
        m.stubs[A.GET_TEXT] = get_text
        m.stubs[A.GET_CUR_LANG] = lambda: m.r.__setitem__(2, self.cur_lang)
        m.stubs[A.GET_CUR_DATE] = lambda: m.r.__setitem__(2, self.tm)
        m.stubs[A.GET_SCREEN] = lambda: m.r.__setitem__(2, self.screen)
        m.stubs[A.GET_APP] = lambda: m.r.__setitem__(2, self.app)
        self.ts = []; self.exec_count = []; self.jobs = []; self.msgs = []; self.refresh = 0
        def create_ts(): self.ts.append((m.r[4], m.r[5], m.r[6], m.r[7])); m.r[2] = 0x7000 + len(self.ts)
        m.stubs[A.CREATE_TS] = create_ts
        m.stubs[A.SET_EXEC] = lambda: (self.exec_count.append((m.r[4], m.r[5])), m.r.__setitem__(2, 0))
        m.stubs[A.START_JOB] = lambda: (self.jobs.append(m.r[4]), m.r.__setitem__(2, 0))
        m.stubs[0x424b38] = lambda: (self.msgs.append((m.r[4], m.r[5], m.r[6])), m.r.__setitem__(2, 0))  # send_msg
        def refresh(): self.refresh += 1; m.r[2] = 0
        m.stubs[A.REFRESH] = refresh
        self.win = None
        m.stubs[A.FIND_WIN] = lambda: m.r.__setitem__(2, self.win if m.r[4] == 0x14 and self.win else 0)
        m.stubs[0x46b734] = lambda: m.r.__setitem__(2, 0)               # cancel_timing

    def argval(self, fmt, k, word):
        """%s arguments are pointers: read the string (the format decides the type)"""
        convs = re.findall(rb'%(?:(\d+)\$)?-?0?\d*([sdu%])', fmt)
        types = {}
        seq = 0
        for pos, c in convs:
            if c == b'%': continue
            idx = int(pos) - 1 if pos else seq
            if not pos: seq += 1
            types[idx] = c
        return self.cstr(word) if types.get(k) == b's' else word

    def set_tm(self, hour, mn=7, sec=5, mday=23, mon=11, year=126, wday=3):
        for k, v in enumerate((sec, mn, hour, mday, mon, year, wday, 356, 0)):
            self.m.sw(self.tm + 4 * k, v)
        return (sec, mn, hour, mday, mon, year, wday)

    def set_mode(self, twelve):
        self.m.sw(self.sysconfig + 0x18, 1 if twelve else 0)

    def run_from(self, start, end, fp):
        m = self.m
        m.stubs[end] = self._stop
        m.r[30] = fp; m.r[29] = fp; m.r[31] = 0x00fffff0
        try:
            m.run(start, 10 ** 7)
        except Stop:
            pass
        else:
            raise AssertionError('did not reach %#x' % end)
        finally:
            del m.stubs[end]

    @staticmethod
    def _stop():
        raise Stop()


# ------------------------------------------------------------------ models

def model_variant(flags, sys12, hour):
    twelve = (sys12 == 1) if flags & A.FOLLOW else bool(flags & A.FORCE12)
    return 0 if not twelve else (1 if hour < 12 else 2)


def model_fmt(settings, slot, flags, sys12, tm, text=TEXT_EN, size=1 << 20):
    f = settings[['T_BAR', 'T_LOCK', 'D_LOCK'][slot]][model_variant(flags, sys12, tm[2])].encode()
    if not f: return None
    r = strftime(f, tm)
    if len(r) + 1 > A.TMP_SZ: r = b''
    if b'%' in r:
        w, mo = text[KEYS_W[tm[6]]].encode(), text[KEYS_M[tm[4]]].encode()
        r = printf(r, lambda k: [w, mo][k])
    return r[:size - 1]


def checks(log=print):
    ok = True
    def check(c, what):
        nonlocal ok
        if not c: ok = False
        log(('ok   ' if c else 'FAIL ') + what)

    # ---------------- dt_fmt
    fmts = {
        'T_BAR': ('%H:%M:%S', '%-I:%M:%S de.', 'du. %-I:%M:%S'),
        'T_LOCK': ('%H:%M', '%I:%M AM', '%I:%M PM'),
        'D_LOCK': ('%Y. %m. %d., %%s', '%%2$s %-d, %Y (%%1$s) AM', '%y-%m-%d %%s %%%% PM'),
    }
    bad = 0; n = 0
    for flags in (0, A.FOLLOW, A.FORCE12, A.FOLLOW | A.FORCE12):
        w = World(dict(fmts, flags=flags))
        lab = A.labels()
        for sys12 in (0, 1, None):
            if sys12 is None: w.m.sw(A.SYSCONFIG, 0)
            else: w.m.sw(A.SYSCONFIG, w.sysconfig); w.set_mode(sys12)
            for hour in (0, 11, 12, 13, 23):
                tm = w.set_tm(hour)
                for slot in (0, 1, 2):
                    buf = w.m.malloc(128)
                    v = w.m.call(lab['dt_fmt'], buf, 128, w.tm, slot)
                    got = w.cstr(buf)
                    want = model_fmt(dict(A.DEFAULT, **fmts), slot, flags, sys12 if sys12 is not None else -1, tm)
                    n += 1
                    if v != 1 or got != want:
                        bad += 1
                        if bad < 5: log(f'     flags {flags} sys {sys12} hour {hour} slot {slot}: {got} != {want}')
    check(bad == 0, f'dt_fmt: {n} cases (flags 0/1/2/3, sysconfig 24 h/12 h/none, hours 0/11/12/13/23, 3 slots) '
          'equal the model (variant choice, strftime, weekday/month names, positional %1$s/%2$s, %%)')
    w = World(dict(fmts, flags=A.FORCE12))
    tm = w.set_tm(15)
    buf = w.m.malloc(64); w.m.write(buf, b'\xaa' * 64)
    w.m.call(A.labels()['dt_fmt'], buf, 16, w.tm, A.D_LOCK)
    got = w.m.read(buf, 64)
    check(got[:16] == b'26-12-23 Wed. %\0' and got[16:] == b'\xaa' * 48,
          f'dt_fmt: size 16 truncates ("{got[:16]}") and writes nothing past it')
    w = World(dict(fmts, flags=0))
    w.set_tm(9)
    g0 = w.get_text_calls
    buf = w.m.malloc(64)
    w.m.call(A.labels()['dt_fmt'], buf, 64, w.tm, A.T_BAR)
    check(w.cstr(buf) == b'09:07:05' and w.get_text_calls == g0, 'dt_fmt: no % in the result: copied, no get_text')
    w = World({'D_LOCK': ('', '', ''), 'flags': 0})
    buf = w.m.malloc(64); w.m.write(buf, b'stock\0')
    v = w.m.call(A.labels()['dt_fmt'], buf, 64, w.tm, A.D_LOCK)
    check(v == 0 and w.cstr(buf) == b'stock', 'dt_fmt: an empty format returns 0 and leaves the buffer')
    w = World({'T_BAR': ('%Y' * 15, '', ''), 'flags': 0})
    w.set_tm(9)
    buf = w.m.malloc(128)
    v = w.m.call(A.labels()['dt_fmt'], buf, 128, w.tm, A.T_BAR)
    check(v == 1 and w.cstr(buf) == b'2026' * 15, 'dt_fmt: the longest strftime result a 31-byte format can give '
          '(15 x %Y = 60 bytes) fits the 96-byte temporary buffer')
    w = World({'D_LOCK': ('%%1$s' * 5, '', ''), 'flags': 0}, lang_text=TEXT_HU)
    w.set_tm(9, wday=4)
    buf = w.m.malloc(256); w.m.write(buf, b'\xaa' * 256)
    w.m.call(A.labels()['dt_fmt'], buf, 36, w.tm, A.D_LOCK)
    got = w.m.read(buf, 256)
    check(got.index(b'\0') == 35 and got[:35] == ('csütörtök' * 5).encode()[:35] and got[36:] == b'\xaa' * 220,
          'dt_fmt: a long UTF-8 result (5 x "csütörtök", 50 bytes) is cut at the size (35 bytes + NUL), nothing past it')

    # ---------------- status bar
    w = World()
    tb = w.m.malloc(0x100); w.m.sw(0xaf23c0, tb); w.m.sw(tb + 0x98, 0x5555)
    views = []
    def svg():
        views.append((w.m.r[4], w.m.r[5])); w.m.r[2] = 0x6000 + w.m.r[5]
    texts = []
    w.m.stubs[0x610278] = svg
    w.m.stubs[0x6990a0] = lambda: (texts.append((w.m.r[4], w.cstr(w.m.r[5]))), w.m.r.__setitem__(2, 0))
    res = []
    for twelve, hour in ((0, 0), (0, 13), (1, 0), (1, 9), (1, 12), (1, 23)):
        w.set_mode(twelve); w.set_tm(hour, mn=4)
        texts.clear()
        w.m.call(A.TB_ACTION, 0)
        res.append(texts[0][1].decode() if texts and texts[0][0] == 0x6007 else None)
    check(res == ['00:04', '13:04', '12:04', '09:04', '12:04', '11:04'] and w.refresh == 6 and not w.ts,
          f'status bar, factory default (stock look, 12 h "%02d" 1..12): {res}; refresh each time; no timer')
    w.m.sb(tb + 0x54, 1); w.m.call(A.TB_ACTION, 0)
    check(w.refresh == 6, 'status bar: no refresh_screen while toolbar+0x54 is set (stock condition)')
    # the init_toolbar block: text and width
    w2 = World({'flags': A.FOLLOW | A.BAR_SEC, 'bar_width': 99, 'T_BAR': ('%H:%M:%S', '%-I:%M:%S AM', '%-I:%M:%S PM')})
    w2.set_mode(1); w2.set_tm(21, mn=8, sec=33)
    fp = mipsemu.STK_HI - 0x8000
    w2.m.sw(fp + 0x54, 0xffffff)
    made = []
    tv = w2.m.malloc(0x120)
    def ctv(): made.append((w2.cstr(w2.m.r[4]), w2.m.r[5], w2.m.r[6])); w2.m.r[2] = tv
    widths = []
    w2.m.stubs[0x698c10] = ctv
    for a in (0x69a364, 0x69a4bc): w2.m.stubs[a] = lambda: w2.m.r.__setitem__(2, 0)
    w2.m.stubs[0x69a3a4] = lambda: (widths.append((w2.m.r[4], w2.m.r[5])), w2.m.r.__setitem__(2, 0))
    w2.run_from(0x5fdef4, 0x5fdf5c, fp)
    check(made == [(b'9:08:33 PM', 0xffffff, 0x16)] and widths == [(tv, 99)],
          f'init_toolbar: create_text_view gets the formatted text ({made}), set_fix_width the block width ({widths})')
    check(w2.ts == [(A.TICK_MS, 0, 0, A.labels()['dt_tick'])] and w2.exec_count == [(0x7001, 0x7fffffff)]
          and w2.jobs == [0x7001], f'BAR_SEC: one 250 ms timer service (dt_tick), exec count 0x7fffffff, started')
    tb2 = w2.m.malloc(0x100); w2.m.sw(0xaf23c0, tb2)
    w2.m.stubs[0x610278] = lambda: w2.m.r.__setitem__(2, 0x6000)
    got2 = []
    w2.m.stubs[0x6990a0] = lambda: (got2.append(w2.cstr(w2.m.r[5])), w2.m.r.__setitem__(2, 0))
    w2.m.call(A.TB_ACTION, 0); w2.m.call(A.TB_ACTION, 0)
    check(len(w2.ts) == 1 and len(w2.jobs) == 1 and got2 == [b'9:08:33 PM'] * 2,
          'BAR_SEC: the timer is created once; later updates only format')
    # dt_tick
    tick = A.labels()['dt_tick']
    w2.msgs.clear()
    seq = []
    for now, screen, app in ((100, 1, 0), (100, 1, 0), (101, 0, 0), (101, 1, 1), (101, 1, 0), (101, 1, 0), (102, 1, 0)):
        w2.now, w2.screen, w2.app = now, screen, app
        n0 = len(w2.msgs)
        w2.m.call(tick, 0)
        seq.append(len(w2.msgs) - n0)
    check(seq == [1, 0, 0, 0, 1, 0, 1] and all(x == (0x186a7, A.TB_ACTION, 0) for x in w2.msgs),
          f'dt_tick: posts toolbar_update_time_action once per new second, only with the screen on and app status 0 {seq}')

    # ---------------- lock screen sites in a synthetic frame
    def frame(w, tm_off, ctx=None, hdc_view=None):
        fp = mipsemu.STK_HI - 0x8000
        w.m.write(fp, b'\xcc' * 0x200)
        w.m.sw(fp + tm_off, w.tm)
        return fp
    def ctx_for(w, hour, mn):
        c = w.m.malloc(0x20c); w.m.sw(c + 0x138, hour); w.m.sw(c + 0x13c, mn); w.m.sw(c + 0x24, 0xf052)
        w.m.sw(c + 0x10, 0xf080); return c
    def site_run(w, idx, hour, mn=7, sec=5, wday=3, cur_lang=2):
        name, site, buf, size, tmo, slot, end, fb = A.LS_SITES[idx]
        end = A.D1_END if end == 'd1_font' else end
        w.cur_lang = cur_lang
        w.set_tm(hour, mn=mn, sec=sec, wday=wday)
        fp = frame(w, tmo)
        c = ctx_for(w, hour, mn)
        for off in (0x58, 0x40, 0x38): w.m.sw(fp + off, c)
        v = w.m.malloc(0x100); w.m.sw(v + 0x88, 0x4dc); w.m.sw(fp + 0xdc, v)
        w.fonts.clear()
        w.run_from(site, end, fp)
        out = w.m.read(fp + buf, 0x200 - buf if buf + 0x200 - buf <= 0x200 else 0)
        s = w.cstr(fp + buf)
        tail = w.m.read(fp + buf + size, min(16, 0x200 - buf - size)) if buf + size < 0x200 else b''
        return s.decode('utf-8', 'replace'), tail, list(w.fonts)
    stock_like = {}
    # factory default
    w = World()
    for twelve in (0, 1):
        w.set_mode(twelve)
        for hour in (0, 9, 12, 13):
            for i in range(6):
                stock_like[(twelve, hour, i)] = site_run(w, i, hour)[0]
    exp = {}
    for twelve in (0, 1):
        for hour in (0, 9, 12, 13):
            h24 = f'{hour:02d}:07'
            h12 = f'{hour % 12 or 12:02d}:07'
            ampm = 'AM' if (hour < 13 and hour != 0) else 'PM'          # the stock dial-0 bug
            exp[(twelve, hour, 0)] = h12 if twelve else h24
            exp[(twelve, hour, 1)] = f'12 23 Wed. {ampm}'
            exp[(twelve, hour, 2)] = h12 if twelve else h24
            exp[(twelve, hour, 3)] = '2026/12/23/ Wed.'
            exp[(twelve, hour, 4)] = 'Dec23  Wed.'
            exp[(twelve, hour, 5)] = 'Dec23  Wed.'
    diff = {k: (v, exp[k]) for k, v in stock_like.items() if v != exp[k]}
    check(not diff, 'factory default at the six lock-screen sites: times "%02d:%02d" (12 h 1..12, now also on face 1), '
          f'date lines the stock code (empty D_LOCK), incl. the stock dial-0 AM/PM {diff or ""}')
    w = World(cur_lang=0)
    s0 = site_run(w, 1, 13, cur_lang=0)[0]
    check(s0 == '12月23日 Wed. 下午', f'empty D_LOCK, Chinese: dial 0 keeps its stock zh_CN layout ({s0})')
    # chosen formats
    S = {'flags': A.FOLLOW | A.LOCK_SEC,
         'T_LOCK': ('%H:%M:%S', '%I:%M:%S', '%I:%M:%S'),
         'D_LOCK': ('%Y. %m. %d., %%s', '%Y. %m. %d., %%s de.', '%Y. %m. %d., %%s du.')}
    w = World(S, lang_text=TEXT_HU)
    w.set_mode(1)
    r = [site_run(w, i, 15, mn=42, sec=9, wday=4) for i in range(6)]
    check([x[0] for x in r] == ['03:42:09', '2026. 12. 23., csütörtök du.'] * 2 + ['2026. 12. 23., csütörtök du.'] * 2,
          f'Hungarian formats with seconds, 12 h, 15:42:09, at the six sites: {[x[0] for x in r]}')
    check(all(x[1] == b'\xcc' * len(x[1]) for x in r), 'no byte written past any site buffer')
    w = World({'flags': 0, 'T_LOCK': ('%H:%M:%S', '', '')})
    t, _, f = site_run(w, 2, 15, mn=42, sec=9)
    check(t == '15:42:09' and f == [(0x4dc, 0xf052)], f'dial 1: "{t}" (8 bytes > 5) is drawn with the 52 px font {f}')
    w = World({'flags': 0, 'T_LOCK': ('%H:%M', '', '')})
    t, _, f = site_run(w, 2, 15, mn=42)
    check(t == '15:42' and f == [], f'dial 1: "{t}" keeps the 80 px font')
    w = World({'flags': 0, 'T_LOCK': ('', '', ''), 'D_LOCK': ('', '', '')})
    r = [site_run(w, i, 15, mn=42)[0] for i in range(6)]
    check(r == ['15:42', '12 23 Wed. PM', '15:42', '2026/12/23/ Wed.', 'Dec23  Wed.', 'Dec23  Wed.'],
          f'empty T_LOCK and D_LOCK: every face runs its stock code {r}')
    # draw_dial3's hour
    for flags, twelve, hour, want in ((A.FOLLOW, 0, 0, '00'), (A.FOLLOW, 1, 0, '12'), (A.FOLLOW, 1, 12, '12'),
                                      (A.FOLLOW, 1, 13, '01'), (A.FOLLOW, 1, 11, '11'), (A.FORCE12, 0, 23, '11'),
                                      (0, 1, 23, '23')):
        w = World({'flags': flags}); w.set_mode(twelve)
        fp = frame(w, 0x3c); c = ctx_for(w, hour, 7); w.m.sw(fp + 0x38, c)
        w.run_from(A.SITE_D3H, 0x66dbc0, fp)
        got = w.cstr(fp + 0x74).decode()
        check(got == want, f'draw_dial3 hour: flags {flags} sysconfig {twelve} hour {hour} -> "{got}"')

    # ---------------- whole draw functions
    for dial, fn, S2, want in (
            (0, A.DRAW_DIAL0, {'flags': A.FORCE12, 'T_LOCK': ('', '%-I:%M:%S AM', '%-I:%M:%S PM'),
                                'D_LOCK': ('', '%y-%m-%d %%s', '%y-%m-%d %%s')}, ['9:41:03 PM', '26-12-23 Wed.']),
            (1, A.DRAW_DIAL1, {'flags': 0, 'T_LOCK': ('%H:%M:%S', '', ''), 'D_LOCK': ('%d.%m.%Y %%s', '', '')},
             ['21:41:03', '23.12.2026 Wed.'])):
        w = World(S2)
        w.set_tm(21, mn=41, sec=3)
        ctx = w.m.malloc(0x20c); w.m.sw(ctx, dial); w.m.sw(ctx + 0x130, 1)
        for k in range(4, 0x28, 4): w.m.sw(ctx + k, 0xf000 + k)
        view = w.m.malloc(0x120); w.m.sw(view + 8, 340); w.m.sw(view + 0xc, 400); w.m.sw(view + 0x80, ctx)
        w.m.sw(view + 0x88, 0x4dc); w.m.sw(view + 0x8c, 1)
        w.draws.clear()
        try:
            w.m.call(fn, 0x4dc, view, 0, 0)
            err = None
        except Exception as e:                                   # noqa: BLE001
            err = repr(e)
        got = [d for d in w.draws if d]
        check(err is None and all(x in got for x in want),
              f'{["draw_dial0", "draw_dial1"][dial]} run whole: DrawTextEx2 texts {got} {err or ""}')
        if dial == 1:
            check((0x4dc, 0xf024) in w.fonts, 'draw_dial1 run whole: the time selected the 52 px font (ctx+0x24)')

    # ---------------- lock-screen timer: period and dt_ls_action
    for flags, want in ((A.FOLLOW, 1000), (A.FOLLOW | A.LOCK_SEC, 250)):
        w = World({'flags': flags})
        fp = frame(w, 0x18)
        w.m.stubs[A.CREATE_TS] = lambda: (w.ts.append((w.m.r[4], w.m.r[5], w.m.r[6], w.m.r[7])), World._stop())
        try:
            w.m.r[30] = fp; w.m.r[29] = fp; w.m.run(A.SITE_LSPER, 10 ** 6)
        except Stop:
            pass
        check(w.ts == [(want, 0, 0, 0x66ebbc)], f'lock_screen_on_create: flags {flags}: timer {w.ts}')
    w = World({'flags': A.FOLLOW})
    w.m.call(0x66ebbc, 0)
    check(w.msgs == [(0x186a7, A.labels()['dt_ls_action'], 0)], 'lock-screen timer callback posts dt_ls_action')
    def ls_world(flags, draw):
        w = World({'flags': flags})
        ctx = w.m.malloc(0x20c); w.m.sw(ctx + 0x12c, draw)
        view = w.m.malloc(0x120); w.m.sw(view + 0x80, ctx)
        root = w.m.malloc(0x40); w.m.sw(root + 0x18, view)
        w.win = w.m.malloc(0x40); w.m.sw(w.win, root)
        return w, ctx, view
    act = A.labels()['dt_ls_action']
    w, ctx, view = ls_world(A.FOLLOW | A.LOCK_SEC, A.DRAW_DIAL0)
    seq = []
    for now, screen in ((500, 1), (500, 1), (501, 1), (502, 0), (502, 1), (502, 1)):
        w.now, w.screen = now, screen
        r0 = w.refresh; w.m.sw(view + 0x8c, 0); w.m.sw(ctx + 0x130, 0x10)
        w.m.call(act, 0)
        seq.append((w.refresh - r0, w.m.lw(view + 0x8c), w.m.lw(ctx + 0x130)))
    check([x[0] for x in seq] == [1, 0, 1, 0, 1, 0] and all(x[1:] == (1, 0x11) for x in seq if x[0]),
          f'dt_ls_action (face 0, LOCK_SEC): one redraw (view+0x8c = 1, ctx+0x130 |= 1) per new second, none with the '
          f'screen off {seq}')
    check(w.m.lw(ctx + 0x1ec) == 0, 'dt_ls_action: the stock action ran (ctx+0x1ec cleared)')
    for flags, draw, what in ((A.FOLLOW, A.DRAW_DIAL0, 'without LOCK_SEC'), (A.FOLLOW | A.LOCK_SEC, 0x66d5c0, 'face 2'),
                              (A.FOLLOW | A.LOCK_SEC, 0x66c2bc, 'faces 3/4')):
        w, ctx, view = ls_world(flags, draw)
        for now in (600, 601, 602):
            w.now = now; w.m.call(act, 0)
        check(w.refresh == 0, f'dt_ls_action {what}: no redraw')
    w, ctx, view = ls_world(A.FOLLOW | A.LOCK_SEC, A.DRAW_DIAL1)
    w.now = 700; w.m.call(act, 0)
    check(w.refresh == 1, 'dt_ls_action face 1: redraw')
    return ok


if __name__ == '__main__':
    sys.exit(0 if checks() else 1)
