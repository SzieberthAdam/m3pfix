"""F21 "No delete on the player", the hidden controls: the code cave and the emulation of the four delete controls' screens.

Imported by gen_no_delete.py (and through it by emulate_combined.py).  The emulation runs the real player code (stock
and patched image side by side) with the GUI library calls recorded:
  - the mark-mode action bar (show_data_set_action_win 0x5ba960): the real window code builds the bar, the real
    image_view_on_measure / linear_layout_on_measure / linear_layout_on_layout place the buttons, the real
    search_focus_child_view (the touch dispatcher's hit test) says which button a tap at x hits;
  - the Now Playing menu (create_play_menu_view 0x591800): the real menu, relative layout and hit test, the real
    play_menu_click (taps outside the items) and the real pmv_on_draw, whose bitmap and clip calls are replayed with
    the real play_menu_bg.png to a picture that is compared pixel by pixel with the expected one;
  - the playing control view's second page (add_child 0x5963d4, control_2sec_on_layout): buttons and hit test;
  - the key menu (play_menu.c): the items show_menu_win builds and the "down" key limit.
"""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
import gen_cue_folder as g

# GUI library (PLT) and view framework
FBWB, BITBLT, SELCLIP, GETCLIP, CLIPINT = 0xac7df0, 0xac7bd0, 0xac7db0, 0xac7f30, 0xac8400
CREATE_VG, INSERT_GV, SEARCH_FOCUS, IV_MEASURE = 0x60e600, 0x60f56c, 0x60fad8, 0x6902a4
IS_UI_THREAD, VG_INVALID_ALL, INVALID_VG = 0x424ce0, 0x610e84, 0x60f9c8
# action bar
SHOW_DSAW, LL_MEASURE, LL_LAYOUT, E_BAR = 0x5ba960, 0x6914b0, 0x691148, 0x5bacf0
LIKE_REMOVE, DB_REMOVE, LSE_REMOVE = 0x5c3538, 0x5bfe0c, 0x5c80e4
# Now Playing menu
CREATE_PMV, PMV_DRAW, PMV_CLICK, RL_MEASURE, RL_LAYOUT = 0x591800, 0x591b6c, 0x592ab8, 0x691fc0, 0x692038
E_PMV_ITEM4, E_PMV_MARGIN, E_PMV_DRAW, E_PMV_CLICK, PMV_AFTER_ITEMS = 0x5918e4, 0x591b48, 0x591cdc, 0x592ad8, 0x591918
ITEM_H, ITEM1_TOP = 0x4d, 0x1b7                        # menu item height 77, first item's top margin 439
# playing control view, second page
CV_ADD_CHILD, CV_MEASURE, CV_LAYOUT, E_CV_HIDE = 0x5963d4, 0x59636c, 0x59680c, 0x5965c0
CV_TABLE, CV_BOTTOM_LEFT, CV_BOTTOM_CENTRE = 0xa16d28, 0x5969cc, 0x596a30
E_CV_TABLE = CV_TABLE + 4 * 0x10                       # the jump table entry of button 0x10 (track info)
# key menu (play_menu.c)
KM_LOOP, KM_LOOP_END, E_KM_LOOP, E_KM_DOWN, KM_MSG = 0x58daa4, 0x58db14, 0x58db08, 0x58ee80, 0x58ec98
# the cave: show_relative_layout_test, dead (no call, no address load, no pointer)
CAVE = (0x681f10, 0x6820a4)
W_BAR = (113, 113, 114)                                # 340 = 113 + 113 + 114


def gen_cave():
    """f21_bar: replaces `jal insert_gv` of the unmark-all button in show_data_set_action_win ($fp = its frame:
    0x70 ds, 0x34 favourite, 0x38 add to play list, 0x3c delete, 0x40 mark all; a0 bar, a1 unmark all).  A data set
    without do_delete (ds+0x10 == 0) gets no delete button (+0x9c visible = 0, so layout, drawing and the touch hit
    test skip it) and the other buttons share the bar's 340 pixels (113, 113, 114); then the stock insert_gv.
    f21_menu_bg: replaces FillBoxWithBitmap(memdc, 0, 0, w, h, play_menu_bg) in pmv_on_draw: the bitmap is drawn
    77 pixels (one item) lower, so the three-item panel starts where the second item started, and its 441 dimming
    rows are extended upwards by drawing the bitmap once more at y = 0 clipped to the top 77 rows."""
    a = g.Asm(CAVE[0])
    a.L('f21_bar')
    a.lw('t0', 0x70, 'fp'); a.lw('t0', 0x10, 't0')          # ds->do_delete
    a.bnez('t0', 'bar_out'); a.lw('t1', 0x3c, 'fp')         # delay slot: the delete button
    a.sw('zero', 0x9c, 't1')                                # hidden
    a.addiu('t2', 'zero', W_BAR[0])
    for off in (0x34, 0x38):
        a.lw('t1', off, 'fp'); a.lw('t1', 0xb0, 't1'); a.sw('t2', 0x4c, 't1')   # image view width (priv+0x4c)
    a.addiu('t2', 'zero', W_BAR[2])
    a.lw('t1', 0x40, 'fp'); a.lw('t1', 0xb0, 't1'); a.sw('t2', 0x4c, 't1')
    a.lw('t1', 0xb0, 'a1'); a.sw('t2', 0x4c, 't1')
    a.L('bar_out')
    a.j(INSERT_GV); a.nop()
    a.L('f21_menu_bg')                                      # (hdc, x, y, w, h, bmp) as FillBoxWithBitmap
    a.addiu('sp', 'sp', -0x50); a.sw('ra', 0x4c, 'sp'); a.sw('s0', 0x48, 'sp'); a.sw('s1', 0x44, 'sp')
    a.sw('s2', 0x40, 'sp')
    a.move('s0', 'a0'); a.lw('s1', 0x64, 'sp'); a.move('s2', 'a3')
    a.move('a0', 's0'); a.jal(GETCLIP); a.addiu('a1', 'sp', 0x20)       # saved clip box at sp+0x20
    a.sw('zero', 0x30, 'sp'); a.sw('zero', 0x34, 'sp'); a.sw('s2', 0x38, 'sp'); a.addiu('t0', 'zero', ITEM_H)
    a.sw('t0', 0x3c, 'sp')                                  # {0, 0, w, 77}
    a.move('a0', 's0'); a.jal(CLIPINT); a.addiu('a1', 'sp', 0x30)
    for y in (0, ITEM_H):
        a.move('a0', 's0'); a.move('a1', 'zero'); a.addiu('a2', 'zero', y); a.move('a3', 's2')
        a.lw('t0', 0x60, 'sp'); a.sw('t0', 0x10, 'sp'); a.jal(FBWB); a.sw('s1', 0x14, 'sp')
        if y == 0:
            a.move('a0', 's0'); a.jal(SELCLIP); a.addiu('a1', 'sp', 0x20)   # the saved clip again
    a.lw('ra', 0x4c, 'sp'); a.lw('s0', 0x48, 'sp'); a.lw('s1', 0x44, 'sp'); a.lw('s2', 0x40, 'sp')
    a.jr('ra'); a.addiu('sp', 'sp', 0x50)
    code = a.code()
    assert CAVE[0] + len(code) <= CAVE[1], hex(len(code))
    return code, dict(a.lab)


s32 = lambda v: v - (1 << 32) if v & 0x80000000 else v


def kids(m, vg):
    out, ch = [], m.r32(vg + 0x18)
    while ch:
        out.append(ch); ch = m.r32(ch + 0x20)
    return out


def rect(m, v): return tuple(s32(m.r32(v + o)) for o in (0, 4, 8, 12))


def segments(vals):
    """[(start, end_exclusive, value)] of runs in a list."""
    out = []
    for k, v in enumerate(vals):
        if out and out[-1][2] == v: out[-1][1] = k + 1
        else: out.append([k, k + 1, v])
    return [tuple(x) for x in out]


def view_world(w):
    c, st = w.c, w.c.stubs
    st[IS_UI_THREAD] = lambda c: 1
    st[VG_INVALID_ALL] = lambda c: 0
    st[INVALID_VG] = lambda c: 0
    return c, c.m, st


def hit_id(c, m, parent, x, y):
    v = c.call(SEARCH_FOCUS, parent, x & 0xffff, y & 0xffff)
    return m.r32(v + 0x84) if v else None


def bar(UiWorld, image, kind):
    """The mark-mode action bar of a data set; returns the visible buttons (id, x0, x1) and the hit test along the bar
    before and after "mark all"."""
    w = UiWorld(image)
    c, m, st = view_world(w)
    if kind in ('file browser', 'file browser F19 sheet'):
        D = '/mnt/sd_0/Albums/'
        ds, _ = w.open(D, d=D, dirs=['Bonus'], m3us=[], files=['a.flac', 'b.mp3'], cues=[])
    elif kind == 'M3U':
        ds = c.call(0x5e1890, 0)                                      # create_m3u_data_set
    else:
        ds = c.alloc(0x60)
        m.w32(ds + 0x10, {'favourites': LIKE_REMOVE, 'library songs': DB_REMOVE, 'play list': LSE_REMOVE,
                          'albums': 0}[kind])
    if m.r32(ds + 0x28): st[m.r32(ds + 0x28)] = lambda c: 0
    win = c.alloc(0x60); root = c.call(CREATE_VG); m.w32(win, root)
    st[0x68a7f0] = lambda c: win                                      # create_side_back_window
    st[0x69bab0] = lambda c: c.call(CREATE_VG)                        # create_file_scroll_list_view_ex
    for a in (0x69d5cc, 0x69d664, 0x695d7c, 0x4efff4, 0x4f005c,       # fslv_*, slv_*, theme list action
              0x4f9140, 0x4f91cc, 0x4f9258, 0x4f92e4, 0x4f9370, 0x4f93fc, 0x4f8f14, 0x4f8f9c, 0x4f9028, 0x4f90b4,
              0x4f9488, 0x691d18, 0x68bd20, 0x68be20, 0x68be74, 0x68c1bc, 0x68bf0c, 0x46ea30):
        st[a] = lambda c: 0
    c.call(SHOW_DSAW, ds, 0, 0, 0, stack_args=(0,))
    lay = [v for v in kids(m, root) if m.r32(v + 0x84) == 7]
    assert len(lay) == 1
    lay = lay[0]
    btn = kids(m, lay)
    assert [m.r32(v + 0x84) for v in btn] == [1, 2, 3, 4, 5]
    def place():
        for v in btn: c.call(m.r32(v + 0x6c), v, 0, 0)
        c.call(LL_MEASURE, lay, 0, 0); c.call(LL_LAYOUT, lay)
        assert rect(m, lay)[2:] == (340, 68)
        vis = [(m.r32(v + 0x84), rect(m, v)[0], rect(m, v)[2]) for v in btn if m.r32(v + 0x9c)]
        hits = segments([hit_id(c, m, lay, x, 34) for x in range(340)])
        return vis, hits
    out = {'do_delete': m.r32(ds + 0x10), 'before mark all': place()}
    m.w32(btn[3] + 0x9c, 0); m.w32(btn[4] + 0x9c, 1)                  # action_click "mark all" (stock 0x5bbd2c)
    out['after mark all'] = place()
    return out


def menu(UiWorld, image, bmp_size):
    """The Now Playing menu: items, item rectangles, what a tap does at each y, and the drawing calls."""
    w = UiWorld(image)
    c, m, st = view_world(w)
    text = {}
    st[0x4ccb04] = lambda c: 0                                        # get_ps_ab_repeat_enable_status
    st[0x42fd80] = lambda c: 0                                        # get_color
    def ctv(c):                                                       # create_text_view (a real view group)
        t = m.cstr(c.r[4]); v = c.call(CREATE_VG); text[v] = t; return v
    st[0x698c10] = ctv
    st[0x69a3a4] = lambda c: m.w32(c.r[4] + 8, c.r[5]) or 0          # text_view_set_fix_width
    st[0x69a3e4] = lambda c: m.w32(c.r[4] + 0xc, c.r[5]) or 0        # text_view_set_fix_height
    for a in (0x69a464, 0x692b98, 0x4ea8b0, 0x500a34, 0x53b898, 0x4eacc0):
        st[a] = lambda c: 0                                           # fix size, destroy cb, theme, load_bmp
    lay = c.call(CREATE_PMV)
    c.call(RL_MEASURE, lay, 0, 0); c.call(RL_LAYOUT, lay)
    assert rect(m, lay) == (0, 0, 340, 767), rect(m, lay)
    items = [(m.r32(v + 0x84), text[v], rect(m, v)[1], rect(m, v)[3]) for v in kids(m, lay)]
    closed = []
    st[0x5a1a58] = lambda c: closed.append(c.r[5]) or 0               # playing_view_show_menu(view, 0) = close
    def tap(y):
        k = hit_id(c, m, lay, 170, y)
        if k is not None: return f'item {k}'
        n = len(closed); c.call(PMV_CLICK, lay, 170, y)
        return 'close' if len(closed) > n else 'nothing'
    taps = segments([tap(y) for y in range(767)])
    # pmv_on_draw: BITMAP size in the view's private block, the GUI calls recorded with the memory DC's clip
    priv = m.r32(lay + 0x80)
    m.w32(priv + 8, bmp_size[0]); m.w32(priv + 0xc, bmp_size[1])
    assert m.r32(priv + 0x20) & 1 and m.r32(lay + 0x8c) == 1 and m.r32(lay + 0x88) == 0xffffffff
    MEMDC, SCREEN = 0x4d454d, 0x5c4e
    clip = {MEMDC: (0, 0) + tuple(bmp_size)}
    calls = []
    A = lambda k: c.r[4 + k]
    sp = lambda k: m.r32(c.r[29] + 0x10 + 4 * k)
    st[0x42fbc4] = lambda c: MEMDC                                    # create_mem_dc
    st[0x610e24] = lambda c: 0                                        # view_group_get_win_fb_dirty
    st[BITBLT] = lambda c: calls.append(('BitBlt', A(0), s32(A(1)), s32(A(2)), A(3), sp(0), sp(1))) or 0
    def fbwb(c):
        assert sp(1) == priv and A(0) == MEMDC
        calls.append(('FillBoxWithBitmap', s32(A(1)), s32(A(2)), A(3), sp(0), clip[MEMDC])); return 1
    st[FBWB] = fbwb
    def getclip(c):
        for k, v in enumerate(clip[A(0)]): m.w32(A(1) + 4 * k, v)
        return 0
    def clipint(c):
        r = rect(m, A(1)); o = clip[A(0)]
        clip[A(0)] = (max(o[0], r[0]), max(o[1], r[1]), min(o[2], r[2]), min(o[3], r[3])); return 0
    def selclip(c): clip[A(0)] = rect(m, A(1)); return 0
    st[GETCLIP], st[CLIPINT], st[SELCLIP] = getclip, clipint, selclip
    c.call(PMV_DRAW, SCREEN, lay, 0, 0)
    assert clip[MEMDC] == (0, 0) + tuple(bmp_size), clip            # the memory DC's clip is left as it was
    return {'items': items, 'taps': taps, 'draw': calls}


def control_view(UiWorld, image):
    """The playing control view's second page: visible children (id, rect) and the hit test along the bottom row."""
    w = UiWorld(image)
    c, m, st = view_world(w)
    for a in (0x4ea8b0, 0x5005d4, 0x500660, 0x5006ec, 0x500778, 0x4ff4e4, 0x4ff56c, 0x5003a4, 0x500174, 0x4ff828,
              0x4ff8b4, 0x4eacc0, 0x63acf0, 0x63ac70, 0x63acb0, 0x42fddc, 0x69a364):
        st[a] = lambda c: 0                                           # theme bitmaps, seek bar callbacks, colours
    def mk(wd, ht):
        def f(c):
            v = c.call(CREATE_VG); m.w32(v + 8, wd); m.w32(v + 0xc, ht); return v
        return f
    st[0x63914c] = mk(0x134, 0x32)                                    # create_touch_seek_bar_ex
    st[0x698c10] = mk(60, 20)                                         # create_text_view (time texts)
    parent = c.call(CREATE_VG)
    c.call(CV_ADD_CHILD, parent)
    ch = kids(m, parent)
    assert [m.r32(v + 0x84) for v in ch] == [1, 2, 4, 8, 0x10, 0x20]
    for v in ch:
        if m.r32(v + 0x6c) == IV_MEASURE: c.call(IV_MEASURE, v, 0, 0)
    c.call(CV_MEASURE, parent, 0, 0); c.call(CV_LAYOUT, parent)
    vis = [(m.r32(v + 0x84), rect(m, v)) for v in ch if m.r32(v + 0x9c)]
    r = rect(m, ch[-1]); y = (r[1] + r[3]) // 2
    hits = segments([hit_id(c, m, parent, x, y) for x in range(340)])
    return {'visible': vis, 'bottom row hits': hits, 'parent': rect(m, parent)}


def key_menu(UiWorld, image):
    """play_menu.c: the item indices show_menu_win builds, and where "down" stops."""
    w = UiWorld(image)
    c, m, st = view_world(w)
    built = []
    st[0x58efec] = lambda c: built.append(c.r[7]) or c.alloc(0x40)  # view_builder(.., index)
    st[0x60ef30] = lambda c: 0                                        # insert_view
    win, root, priv = c.alloc(0x40), c.alloc(0x100), c.alloc(0x394)
    m.w32(win, root)
    w.run_from(KM_LOOP, (KM_LOOP_END,), {0x40: win, 0x44: priv})
    vg = c.alloc(0x100); m.w32(vg + 0x80, priv)
    st[0x60f944] = lambda c: c.alloc(0x40)                            # find_view_by_id
    for a in (0x591328, 0x591604, 0x591674, 0x4247bc):
        st[a] = lambda c: 0                                           # item scroll, refresh_screen_sync
    down = []
    for start in (3, 4, 5):
        m.w32(priv + 0x380, start); c.call(KM_MSG, vg, 0x10, 0x1b, 0); down.append((start, m.r32(priv + 0x380)))
    return {'items': built, 'down': down}


def emulate_controls(UiWorld, stock, img, res_theme, tag=''):
    from PIL import Image
    menu_bmp = Image.open(os.path.join(res_theme, 'playing', 'play_menu_bg.png')).convert('RGBA')
    out = {}
    for name, image in (('stock', stock), ('F21', img)):
        r = {}
        for kind in ('file browser', 'M3U', 'albums', 'favourites', 'library songs', 'play list'):
            r[f'bar {kind}'] = bar(UiWorld, image, kind)
        r['menu'] = menu(UiWorld, image, menu_bmp.size)
        r['control'] = control_view(UiWorld, image)
        r['key menu'] = key_menu(UiWorld, image)
        out[name] = r
    s, f = out['stock'], out['F21']
    stock_bar = [(1, 0, 85), (2, 85, 170), (3, 170, 255), (4, 255, 340)]
    stock_hits = [(0, 85, 1), (85, 170, 2), (170, 255, 3), (255, 340, 4)]
    x1, x2 = W_BAR[0], W_BAR[0] + W_BAR[1]
    f21_bar_want = [(1, 0, x1), (2, x1, x2), (4, x2, 340)]
    f21_hits_want = [(0, x1, 1), (x1, x2, 2), (x2, 340, 4)]
    for kind in ('file browser', 'M3U', 'albums', 'favourites', 'library songs', 'play list'):
        b = s[f'bar {kind}']
        assert b['before mark all'] == (stock_bar, stock_hits), (kind, b)
        assert b['after mark all'] == ([(1, 0, 85), (2, 85, 170), (3, 170, 255), (5, 255, 340)],
                                       [(0, 85, 1), (85, 170, 2), (170, 255, 3), (255, 340, 5)]), (kind, b)
    for kind in ('file browser', 'M3U', 'albums'):
        b = f[f'bar {kind}']
        assert b['do_delete'] == 0
        assert b['before mark all'] == (f21_bar_want, f21_hits_want), (kind, b)
        assert b['after mark all'] == ([(1, 0, x1), (2, x1, x2), (5, x2, 340)],
                                       [(0, x1, 1), (x1, x2, 2), (x2, 340, 5)]), (kind, b)
    for kind in ('favourites', 'library songs', 'play list'):
        assert f[f'bar {kind}'] == s[f'bar {kind}'], kind               # lists keep their delete (remove) button
    assert s['bar file browser']['do_delete'] and s['bar M3U']['do_delete'] and not s['bar albums']['do_delete']
    # Now Playing menu
    texts = ['playmenu/open_ab', 'playmenu/EQ', 'playmenu/info', 'playmenu/del']
    assert s['menu']['items'] == [(k + 1, texts[k], 439 + 77 * k, 516 + 77 * k) for k in range(4)], s['menu']
    assert f['menu']['items'] == [(k + 1, texts[k], 516 + 77 * k, 593 + 77 * k) for k in range(3)], f['menu']
    assert s['menu']['taps'] == [(0, 439, 'close'), (439, 516, 'item 1'), (516, 593, 'item 2'), (593, 670, 'item 3'),
                                 (670, 747, 'item 4'), (747, 767, 'nothing')], s['menu']['taps']
    assert f['menu']['taps'] == [(0, 516, 'close'), (516, 593, 'item 1'), (593, 670, 'item 2'),
                                 (670, 747, 'item 3'), (747, 767, 'nothing')], f['menu']['taps']
    W, H = menu_bmp.size
    snap = ('BitBlt', 0x5c4e, 0, 0, W, H, 0x4d454d)                    # the screen under the menu -> memory DC
    show = ('BitBlt', 0x4d454d, 0, 0, W, H, 0x5c4e)                    # memory DC -> screen
    assert s['menu']['draw'] == [snap, ('FillBoxWithBitmap', 0, 0, W, H, (0, 0, W, H)), show], s['menu']['draw']
    assert f['menu']['draw'] == [snap, ('FillBoxWithBitmap', 0, 0, W, H, (0, 0, W, ITEM_H)),
                                 ('FillBoxWithBitmap', 0, ITEM_H, W, H, (0, 0, W, H)), show], f['menu']['draw']
    # playing control view, second page
    sv, fv = s['control']['visible'], f['control']['visible']
    assert [k for k, _ in sv] == [1, 2, 4, 8, 0x10, 0x20] and [k for k, _ in fv] == [1, 2, 4, 0x10, 0x20]
    R = dict(sv); Rf = dict(fv)
    assert Rf[0x10] == R[8] and Rf[0x20] == R[0x20] and all(Rf[k] == R[k] for k in (1, 2, 4))
    hs, hf = s['control']['bottom row hits'], f['control']['bottom row hits']
    assert [h[2] for h in hs] == [None, 8, None, 0x10, None, 0x20, None], hs
    assert [h[2] for h in hf] == [None, 0x10, None, 0x20, None], hf
    assert hf[1][:2] == hs[1][:2] and hf[3][:2] == hs[5][:2]
    # key menu
    assert s['key menu'] == {'items': [0, 1, 2, 3, 4, 5], 'down': [(3, 4), (4, 5), (5, 5)]}, s['key menu']
    assert f['key menu'] == {'items': [0, 1, 2, 3, 4], 'down': [(3, 4), (4, 4), (5, 5)]}, f['key menu']
    for k in ('bar file browser', 'bar M3U', 'bar albums', 'bar favourites', 'menu', 'control', 'key menu'):
        print(f'{tag}  {k:18} stock: {s[k]}\n{tag}  {"":18} F21:   {f[k]}')
    return out


# ---- pictures for the owner (what the screens look like; compared with the stock bitmaps) ----

def compose_menu(menu_bmp, draw, items, labels, under):
    """Replay the recorded pmv_on_draw calls: the screen under the menu (BitBlt snapshot), then each
    FillBoxWithBitmap clipped as recorded; then the item texts."""
    from PIL import Image, ImageDraw
    mem = under.copy()
    for d in draw:
        if d[0] != 'FillBoxWithBitmap': continue
        _, x, y, w_, h_, cl = d
        layer = Image.new('RGBA', mem.size, (0, 0, 0, 0)); layer.paste(menu_bmp, (x, y))
        mask = Image.new('L', mem.size, 0); mask.paste(255, cl)
        mem = Image.composite(Image.alpha_composite(mem, layer), mem, mask)
    dr = ImageDraw.Draw(mem)
    for k, key, y0, y1 in items:
        dr.text((63, (y0 + y1) // 2 - 6), labels.get(key, key), fill=(255, 255, 255, 255))
    return mem


def check_menu_picture(menu_bmp, out):
    """Pixel check: with F21 the rows above the panel are the screen dimmed exactly as stock dims it, and the panel is
    the bitmap's rows 441..689 moved down by 77; the stock picture is the bitmap over the screen."""
    from PIL import Image
    W, H = menu_bmp.size
    px = menu_bmp.load()
    dim = px[0, 0]
    assert all(px[x, y] == dim for y in range(441) for x in range(W)), 'the dimming rows are not uniform'
    under = Image.new('RGBA', (W, H))
    under.putdata([((x * 7 + y) % 256, (y * 3) % 256, (x + 2 * y) % 256, 255) for y in range(H) for x in range(W)])
    pics = {}
    for name in ('stock', 'F21'):
        pics[name] = compose_menu(menu_bmp, out[name]['menu']['draw'], [], {}, under)
    # expected F21: rows 0..517 = screen dimmed; rows 518.. = screen under the bitmap rows 441..689
    dimmed = Image.alpha_composite(under, Image.new('RGBA', (W, H), dim))
    lower = Image.new('RGBA', (W, H), (0, 0, 0, 0)); lower.paste(menu_bmp, (0, ITEM_H))
    exp_f = Image.alpha_composite(under, lower)
    exp_f.paste(dimmed.crop((0, 0, W, ITEM_H)), (0, 0))
    assert list(pics['F21'].getdata()) == list(exp_f.getdata()), 'F21 menu picture differs'
    top = pics['F21'].crop((0, 0, W, 441 + ITEM_H)); want = dimmed.crop((0, 0, W, 441 + ITEM_H))
    assert list(top.getdata()) == list(want.getdata()), 'F21: rows above the panel not dimmed like stock'
    exp_s = Image.alpha_composite(under, menu_bmp)
    assert list(pics['stock'].getdata()) == list(exp_s.getdata())
    return 'menu picture: F21 rows 0..517 = the screen dimmed as stock dims it, rows 518..766 = bitmap rows 441..689'


def previews(res_theme, lang_en, out, dst):
    """research/work/F21/preview_*.png: the three screens, stock beside F21."""
    from PIL import Image, ImageDraw
    th = lambda *p: Image.open(os.path.join(res_theme, *p)).convert('RGBA')
    labels = {}
    for ln in open(os.path.join(lang_en, 'playmenu'), encoding='utf-8', errors='replace'):
        if ':' in ln:
            k, v = ln.strip().split(':', 1); labels['playmenu/' + k.strip('"')] = v.strip('"')
    # action bar
    icons = {1: th('list_action', 'btn_playlist_addlove_n.png'), 2: th('list_action', 'btn_list_addlist_n.png'),
             3: th('list_action', 'btn_playlist_delete_n.png'), 4: th('list_action', 'btn_playlist_checkall_n.png'),
             5: th('list_action', 'btn_playlist_uncheck_all_n.png')}
    bg = th('list_action', 'img_playlist_bottom_bg.png')
    rows = [('stock, file browser', out['stock']['bar file browser']['before mark all'][0]),
            ('F21, file browser / M3U / albums', out['F21']['bar file browser']['before mark all'][0]),
            ('F21, favourites / play list / library songs', out['F21']['bar favourites']['before mark all'][0])]
    pic = Image.new('RGBA', (340, 92 * len(rows)), (20, 20, 20, 255)); dr = ImageDraw.Draw(pic)
    for k, (title, vis) in enumerate(rows):
        y = 92 * k; dr.text((4, y + 4), title, fill=(255, 255, 255, 255))
        pic.alpha_composite(bg, (0, y + 22))
        for i, x0, x1 in vis:
            ic = icons[i]; pic.alpha_composite(ic, (x0 + (x1 - x0 - ic.size[0]) // 2, y + 22 + (68 - ic.size[1]) // 2))
    pic.save(os.path.join(dst, 'preview_action_bar.png'))
    # Now Playing menu
    menu_bmp = th('playing', 'play_menu_bg.png')
    W, H = menu_bmp.size
    under = Image.new('RGBA', (W, H), (90, 110, 140, 255)); d2 = ImageDraw.Draw(under)
    d2.rectangle((40, 60, 300, 320), fill=(200, 160, 60, 255)); d2.text((60, 340), 'Now Playing (any screen)',
                                                                        fill=(255, 255, 255, 255))
    pic = Image.new('RGBA', (2 * W + 20, H + 20), (0, 0, 0, 255)); dr = ImageDraw.Draw(pic)
    for k, name in enumerate(('stock', 'F21')):
        mm = compose_menu(menu_bmp, out[name]['menu']['draw'], out[name]['menu']['items'], labels, under)
        pic.paste(mm, (k * (W + 20), 20)); dr.text((k * (W + 20) + 4, 4), 'stock' if k == 0 else 'F21',
                                                   fill=(255, 255, 255, 255))
    pic.save(os.path.join(dst, 'preview_now_playing_menu.png'))
    # playing control view, second page (bottom row)
    ic = {8: th('playing', 'btn_delete_n.png'), 0x10: th('playing', 'icon_songinfo_n.png'),
          0x20: th('playing', 'btn_playview_meuns_eq_n.png')}
    pic = Image.new('RGBA', (340, 2 * 100), (30, 30, 30, 255)); dr = ImageDraw.Draw(pic)
    for k, name in enumerate(('stock', 'F21')):
        dr.text((4, 100 * k + 4), 'stock' if k == 0 else 'F21', fill=(255, 255, 255, 255))
        top = out[name]['control']['parent'][3] - 80
        for i, r in out[name]['control']['visible']:
            if i in ic:
                b = ic[i]; pic.alpha_composite(b, (r[0] + (r[2] - r[0] - b.size[0]) // 2,
                                                   100 * k + 22 + r[1] - top + (r[3] - r[1] - b.size[1]) // 2))
    pic.save(os.path.join(dst, 'preview_control_view.png'))
