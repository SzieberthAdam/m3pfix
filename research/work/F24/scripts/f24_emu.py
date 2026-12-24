"""Emulation for F24: the player's own win_msg_handler (message 0xb1) and invalid_vg with F24 on a synthetic view
tree (a scroll_text_view, a text_view, a file browser row, a Song info row, a hidden branch), f24_tick, and f24_info
with stubbed MiniGUI calls; the offsets are compared with a model of the ping-pong.

Usage (repository root): python -E -P research/work/F24/scripts/f24_emu.py
"""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import mipsemu                     # noqa: E402
import f24_asm as A                # noqa: E402

PLAYER = os.path.join(REPO, 'firmware', 'rootfs', 'out', 'usr', 'project', 'bin', 'player')
M = 0xffffffff
s32 = mipsemu.s32
NOT_INVALID = 0x400100             # a stub address: root->is_invalid returns 0 (nothing drawn after the walk)


def model(c_old, O, d):
    """(counter, offset) as f24_step"""
    ph = 0 if c_old == 0 else c_old - 1 + d
    T = A.P1 + A.P2 + 2 * O
    if ph >= T: ph -= T
    if ph >= T: ph = 0
    if ph < A.P1: off = 0
    elif ph < A.P1 + O: off = -(ph - A.P1)
    elif ph < A.P1 + O + A.P2: off = -O
    else: off = (ph - A.P1 - O - A.P2) - O
    return ph + 1, off


class World:
    def __init__(self, mask, win_id=A.WIN_NP):
        m = self.m = mipsemu.Machine(PLAYER)
        A.apply(m, mask)
        self.ts_created = []; self.jobs = []; self.refresh = 0; self.texts = []; self.clips = []
        def create_ts():
            self.ts_created.append((m.r[4], m.r[5], m.r[6], m.r[7])); m.r[2] = 0x7000
        def start_job():
            self.jobs.append(m.r[4]); m.r[2] = 0
        def refresh():
            self.refresh += 1; m.r[2] = 0
        def not_invalid(): m.r[2] = 0
        def text_w(): m.r[2] = self.text_width
        def drawtext():
            r = m.r; rc = tuple(s32(m.lw(r[7] + 4 * k)) for k in range(4))
            self.texts.append((r[4], r[5], s32(r[6]), rc, tuple(m.lw(r[29] + 0x10 + 4 * k) for k in range(3)))); r[2] = 1
        def clip():
            r = m.r; self.clips.append(tuple(s32(m.lw(r[5] + 4 * k)) for k in range(4))); r[2] = 0
        m.stubs[A.CREATE_TS] = create_ts; m.stubs[A.START_JOB] = start_job; m.stubs[A.REFRESH] = refresh
        m.stubs[NOT_INVALID] = not_invalid; m.stubs[A.TEXT_W] = text_w
        m.stubs[A.DRAWTEXT] = drawtext; m.stubs[A.CLIPRECT] = clip
        self.text_width = 0
        # views (0x120 bytes): rect +0..+0xc, child +0x18, next +0x20, draw +0x30, is_invalid +0x4c, invalid +0x8c,
        # +0x90, flags +0x98, visible +0x9c, parent +0xb8
        def view(draw, parent=None, w=340, h=45, visible=1):
            v = m.malloc(0x120)
            m.sw(v + 8, w); m.sw(v + 0xc, h); m.sw(v + 0x30, draw); m.sw(v + 0x9c, visible)
            if parent:
                m.sw(v + 0xb8, parent)
                last = m.lw(parent + 0x18)
                if not last: m.sw(parent + 0x18, v)
                else:
                    while m.lw(last + 0x20): last = m.lw(last + 0x20)
                    m.sw(last + 0x20, v)
            return v
        self.root = view(0x610884); m.sw(self.root + 0x4c, NOT_INVALID)
        self.win = m.malloc(0x60); m.sw(self.win, self.root); m.sw(self.win + 0x40, win_id)
        bar = view(0x610884, self.root)
        self.st = view(A.DRAW_ST, bar); p = self.st_p = m.malloc(0x78); m.sw(self.st + 0x80, p); m.sw(p + 0x70, 30)
        self.tv = view(A.DRAW_TV, bar, w=200); p = self.tv_p = m.malloc(0x68); m.sw(self.tv + 0xb0, p)
        m.sw(p + 0x28, 300); m.sw(p + 0x30, 1)                          # text 300 px in 200: overflow 100
        self.fit = view(A.DRAW_TV, bar, w=200); p = m.malloc(0x68); m.sw(self.fit + 0xb0, p); m.sw(p + 0x28, 150)
        lst = view(0x610884, self.root)
        self.row = view(A.DRAW_FILE, lst); p = self.row_p = m.malloc(0x98); m.sw(self.row + 0x80, p)
        m.sw(p, 0x123456); m.sw(p + 0x90, 12)
        self.info = view(A.DRAW_INFO, lst, h=90)
        hid = view(0x610884, self.root, visible=0)
        self.hid_st = view(A.DRAW_ST, hid); p = self.hid_p = m.malloc(0x78); m.sw(self.hid_st + 0x80, p); m.sw(p + 0x70, 40)

    def refresh_msg(self):
        """win_msg_handler(win, 0xb1, 0, 0), the player's own"""
        self.m.call('win_msg_handler', self.win, 0xb1, 0, 0)

    def tick(self):
        self.m.call(A.labels()['f24_tick'], 0)

    def lw(self, a): return s32(self.m.lw(a))

    def info_draw(self, text=0x5000):
        """f24_info as item_view_draw calls it: fp's 0x84 = the row view, rc 0x3a,0 - 340,90"""
        m = self.m
        fr = m.malloc(0x100); m.sw(fr + 0x84, self.info)
        rc = m.malloc(16)
        for k, v in enumerate((0x3a, 0, 340, 90)): m.sw(rc + 4 * k, v)
        m.r[30] = fr
        n = len(self.texts)
        m.call(A.labels()['f24_info'], 0x9000, text, -1, rc, stack_args=(0, 0x24, 0))
        m.r[30] = 0
        return self.texts[n:]


def checks(log=print):
    ok = True
    def check(c, what):
        nonlocal ok
        if not c: ok = False
        log(('ok   ' if c else 'FAIL ') + what)

    # f24_step against the model
    w = World(A.MASK_ALL)
    step = A.labels()['f24_step']
    bad = 0
    for O in (1, 5, 30, 400):
        for c in [0] + list(range(1, 2 * (A.P1 + A.P2 + 2 * O) + 3, 3)):
            for d in (0, 1, 4):
                w.m.r[17] = d
                w.m.call(step, 0, c, O)
                got = (w.m.r[2], s32(w.m.r[3]))
                if got != model(c, O, d): bad += 1
    check(bad == 0, f'f24_step equals the model (overflow 1, 5, 30, 400; {bad} mismatches)')

    # the walk: everything on, Now Playing window
    w = World(A.MASK_ALL)
    info_O = 218
    w.text_width = 282 + info_O
    w.info_draw()                                     # Song info: the first draw stores the overflow
    st_c = tv_c = row_c = info_c = 0
    tv_c = 0
    offs = {'st': [], 'tv': [], 'row': [], 'info': []}
    jobs_ok = True
    for t in range(400):
        if t:
            pend = w.lw(A.RUN)
            w.tick()
            jobs_ok &= w.lw(A.RUN) == 0
        w.refresh_msg()
        d = 0 if t == 0 else 1
        st_c, so = model(st_c, 30, d); offs['st'].append((w.lw(w.st_p + 0x74), so))
        tv_c, to = model(tv_c, 100, d); offs['tv'].append((w.lw(w.tv_p + 0x34), to))
        row_c, ro = model(row_c, 12, d); offs['row'].append((w.lw(w.row_p + 0x94), ro))
        info_c, io = model(info_c, info_O, d)
        e = [A.TAB + k * A.ESZ for k in range(A.NTAB) if w.m.lw(A.TAB + k * A.ESZ) == w.info]
        offs['info'].append((w.lw(e[0] + 0x10) if e else None, io))
        jobs_ok &= w.lw(A.RUN) == 1
    for k, v in offs.items():
        check(all(a == b for a, b in v), f'{k}: offsets follow the ping-pong for 400 ticks '
              f'(first mismatch {next(((i, a, b) for i, (a, b) in enumerate(v) if a != b), None)})')
    check(min(b for _, b in offs['st']) == -30 and offs['st'][A.P1 - 1][0] == 0 and offs['st'][A.P1 + 1][0] == -1,
          'title: 3 s at the start, then 1 px per tick to -30')
    check(len(w.ts_created) == 1 and w.ts_created[0][0] == A.TICK_MS and w.ts_created[0][3] == A.labels()['f24_tick'],
          'one timer service (40 ms, f24_tick), created once')
    check(len(w.jobs) == 400 and jobs_ok, f'one job per tick, pending flag set by the walk and cleared by the tick ({len(w.jobs)})')
    check(w.refresh == 399, f'each tick posts one refresh ({w.refresh})')
    check(w.lw(w.hid_p + 0x74) == 0 and w.lw(w.hid_p + 0x24) == 0, 'a hidden branch does not move')
    fp = w.m.lw(w.fit + 0xb0)
    check(w.lw(fp + 0x30) == 0 and w.lw(fp + 0x34) == 0, 'a text that fits does not move')
    check(w.m.lw(w.tv + 0x90) == 1 and w.m.lw(w.tv + 0x8c) == 1 and w.m.lw(w.root + 0x8c) == 1
          and w.m.lw(w.root + 0x98) & 4, 'text_view repaint: +0x90 = 1, invalid_vg up to the root')
    check(w.m.lw(w.row_p + 0x28) & 0x80, 'file row repaint: flag 0x80')
    check(w.m.lw(w.fit + 0x90) == 1, 'something moves: a text view that fits blits again too (f24_post)')
    w7b = World(A.MASK_INFO, win_id=0x22)
    w7b.refresh_msg()
    check(w7b.m.lw(w7b.fit + 0x90) == 0, 'nothing moves: no text view is made to blit')

    # a new text starts again at its start
    w.m.sw(w.st_p + 0x24, 0); w.m.sw(w.tv_p + 0x30, 1); w.m.sw(w.row_p, 0x654321)
    w.tick(); w.refresh_msg()
    check(w.lw(w.st_p + 0x74) == 0 and w.lw(w.st_p + 0x24) == 1, 'title: a new text starts at 0')
    check(w.lw(w.tv_p + 0x34) == 0 and w.lw(w.tv_p + 0x30) == 2, 'artist: a new text starts at 0')
    check(w.lw(w.row_p + 0x94) == 0, 'file row: a new title (recycled row) starts at 0')

    # the Song info row text: clipped, at the offset
    w2 = World(A.MASK_ALL, win_id=0xe)
    w2.text_width = 500
    t = w2.info_draw()
    check(len(t) == 1 and t[0][3] == (0x3a, 0, 0x3a + 500 + 8, 90) and t[0][4] == (0, 0x24, 0)
          and w2.clips == [(0x3a, 0, 340, 90), (0, 0, 340, 90)], f'Song info: drawn clipped from its start {t} {w2.clips}')
    for _ in range(A.P1 + 50):
        w2.tick(); w2.refresh_msg()
    t = w2.info_draw()
    check(t[0][3][0] == 0x3a - 49, f'Song info: 3 s + 50 ticks after the first walk, drawn 49 px to the left ({t[0][3]})')
    w2.text_width = 200
    t = w2.info_draw()
    check(t[0][3] == (0x3a, 0, 340, 90) and len(w2.clips) == 4, 'Song info: a text that fits is drawn as stock')

    # masks
    w3 = World(A.MASK_NP, win_id=0x22)
    for _ in range(A.P1 + 20):
        w3.tick(); w3.refresh_msg()
    check(w3.lw(w3.st_p + 0x74) == 0 and w3.lw(w3.tv_p + 0x34) == 0 and w3.lw(w3.row_p + 0x94) == 0 and not w3.jobs,
          'Now Playing only, another window: nothing moves, no timer')
    w4 = World(A.MASK_NP)
    for _ in range(A.P1 + 20):
        w4.tick(); w4.refresh_msg()
    check(w4.lw(w4.st_p + 0x74) == -19 and w4.lw(w4.tv_p + 0x34) == -19 and w4.lw(w4.row_p + 0x94) == 0,
          'Now Playing only, Now Playing window: title and artist move, file rows do not')
    w5 = World(A.MASK_OTHER, win_id=0x22)
    for _ in range(A.P1 + 20):
        w5.tick(); w5.refresh_msg()
    check(w5.lw(w5.st_p + 0x74) == -19 and w5.lw(w5.row_p + 0x94) == 0, 'other texts only, another window: text views move')
    w6 = World(A.MASK_FILES, win_id=0x22)
    w6.text_width = 500
    t = w6.info_draw()
    for _ in range(A.P1 + 20):
        w6.tick(); w6.refresh_msg()
    check(w6.lw(w6.row_p + 0x94) == -12 and w6.lw(w6.st_p + 0x74) == 0 and t[0][3] == (0x3a, 0, 340, 90) and not w6.clips,
          'file browser only: rows move, Song info drawn as stock')
    w8 = World(A.MASK_INFO, win_id=0x22)                 # nothing of this kind: no timer, unless a draw follows
    w8.refresh_msg()
    n0 = len(w8.jobs)
    w8.m.sw(w8.root + 0x98, 4); w8.refresh_msg()
    check(n0 == 0 and len(w8.jobs) == 1, f'nothing moves: no tick; a draw follows the walk: one more tick ({n0}, {len(w8.jobs)})')
    w8.tick(); w8.refresh_msg(); w8.tick(); w8.refresh_msg()
    check(len(w8.jobs) == 1, f'the draw bit stays set (root without its own draw): no further ticks ({len(w8.jobs)})')
    w8.m.sw(w8.root + 0x98, 0); w8.refresh_msg(); w8.m.sw(w8.root + 0x98, 4); w8.refresh_msg()
    check(len(w8.jobs) == 2, f'cleared, then a new draw: one more tick ({len(w8.jobs)})')
    # another window: the moving file row is marked for f24_blit, no text view is made to blit (the list's title would
    # cover the alphabet bar's top)
    w9 = World(A.MASK_ALL, win_id=0x22)
    for _ in range(A.P1 + 5):
        w9.tick(); w9.refresh_msg()
    check(w9.m.lw(w9.fit + 0x90) == 0 and w9.m.lw(w9.row_p + 0x28) & A.ROW_BAR and w9.m.lw(w9.row_p + 0x28) & 0x80,
          'another window, a file row moves: the row is marked for the bar, no text view blits again')
    # f24_blit in file_item_draw: a marked row, while the list stands still, is blitted only up to the bar column
    blits = []
    def blit_stub():
        r = w9.m.r; blits.append((s32(r[7]), w9.m.lw(r[29] + 0x18))); r[2] = 0
    w9.m.stubs[A.BITBLT] = blit_stub
    m = w9.m
    win = m.malloc(0x80)
    root = m.malloc(0x120); m.sw(root + 0x114, win)
    slv = m.malloc(0x120); m.sw(slv + 0xb8, root)
    priv = m.malloc(0xa0); m.sw(slv + 0x80, priv)
    rowv = m.malloc(0x120); rp = m.malloc(0x98)
    m.sw(rowv + 0x80, rp); m.sw(rowv + 0xb8, slv)
    fr = m.malloc(0x100); m.sw(fr + 0x94, rowv)
    def blit(flags, x=0, w=340):
        blits.clear(); m.sw(rp + 0x28, flags)
        m.r[30] = fr
        m.call(A.labels()['f24_blit'], 0x7000, 0, 0, w, stack_args=(76, 0x9000, x, 175, 0))
        m.r[30] = 0
        return blits[:], m.lw(rp + 0x28)
    b, f = blit(0x10)
    check(b == [(340, 0)] and f == 0x10, f'f24_blit: an unmarked row: the stock blit ({b})')
    b, f = blit(0x10 | A.ROW_BAR)
    check(b == [(A.BAR_X, 0)] and f == 0x10, f'f24_blit: a moved row, the list still: up to x {A.BAR_X}, the mark cleared ({b}, {f:#x})')
    b, f = blit(A.ROW_BAR, x=20, w=300)
    check(b == [(A.BAR_X - 20, 20)], f'f24_blit: a row at x 20: up to x {A.BAR_X} ({b})')
    b, f = blit(A.ROW_BAR, w=200)
    check(b == [(200, 0)], f'f24_blit: a narrower row: as it is ({b})')
    b, f = blit(A.ROW_BAR, x=A.BAR_X)
    check(b == [] and f == 0, f'f24_blit: a row right of the bar column: nothing ({b})')
    m.sw(win + 0x5c, 1)
    b, f = blit(A.ROW_BAR)
    check(b == [(340, 0)] and f == 0, f'f24_blit: the framebuffer dirty (every row blits): whole, the mark cleared ({b})')
    m.sw(win + 0x5c, 0); m.sw(priv + 0x90, 1)
    b, f = blit(A.ROW_BAR)
    check(b == [(A.BAR_X, 0)], f'f24_blit: the bar shown (priv+0x90, also at rest): up to x {A.BAR_X} ({b})')
    m.sw(priv + 0x90, 0); m.sw(slv + 0x90, 1)
    b, f = blit(A.ROW_BAR)
    check(b == [(340, 0)], f'f24_blit: the list repainted whole (slv+0x90): whole ({b})')
    m.sw(slv + 0x90, 0); m.sw(priv + 0x7c, 2)
    b, f = blit(A.ROW_BAR)
    check(b == [(340, 0)], f'f24_blit: the state 2: whole ({b})')
    m.sw(priv + 0x7c, 0); m.sw(root + 0x114, 0)
    b, f = blit(A.ROW_BAR)
    check(b == [(A.BAR_X, 0)], f'f24_blit: no window found (stock: not dirty): up to x {A.BAR_X} ({b})')
    # the letter bar off (m3pfix's Slider block): the column word is SLIDER_X, the slider's column
    m.sw(root + 0x114, win)
    col = A.blit_column_va()
    m.sw(col, A.li_t8(A.SLIDER_X)); m.cache.pop(col, None)
    b, f = blit(A.ROW_BAR)
    check(b == [(A.SLIDER_X, 0)] and f == 0, f'f24_blit, letter bar off: a moved row up to x {A.SLIDER_X} ({b})')
    b, f = blit(A.ROW_BAR, x=20, w=300)
    check(b == [(300, 20)], f'f24_blit, letter bar off: a row at x 20, 300 wide: as it is ({b})')
    m.sw(col, A.li_t8(A.BAR_X)); m.cache.pop(col, None)
    w7 = World(0)
    for _ in range(5):
        w7.refresh_msg()
    check(not w7.jobs and not w7.ts_created, 'mask 0: nothing moves, no timer')
    return ok


if __name__ == '__main__':
    sys.exit(0 if checks() else 1)
