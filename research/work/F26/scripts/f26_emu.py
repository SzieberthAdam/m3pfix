"""Emulation for F26: the player's own home switch functions (main_item_draw, main_item_click, main_item_get_name)
with item 9's blocks in a slot, and the player's own Settings functions (get_setting_count, on_item_click,
item_view_draw with draw_item_view_bitmap, load_setting_bmp) with the SETTINGS group, on the stock player with F26's
edits written in; MiniGUI, theme and window calls are stubbed.  get_cur_lang is stubbed per language place.

Usage (repository root): python -E -P research/work/F26/scripts/f26_emu.py
"""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import mipsemu                     # noqa: E402
import f26_asm as A                # noqa: E402

PLAYER = os.path.join(REPO, 'firmware', 'rootfs', 'out', 'usr', 'project', 'bin', 'player')
s32 = mipsemu.s32

# titles in the 11 places (factory list order of values: zh_CN, zh_TW, en, fr, de, ja, ko, es, th, ru, it); the
# Russian one is 33 bytes, the last 47 bytes (the longest a 48-byte field holds)
TITLES = ['锁屏', '鎖定螢幕', 'Lock screen', "Verrouiller l'écran", 'Bildschirm sperren', '画面ロック', '화면 잠금',
          'Bloquear pantalla', 'ล็อกหน้าจอ', 'Блокировка экрана', 'x' * 47]

# stubbed functions
INIT_THEME_HOME, DESTROY_THEME_HOME, UNLOAD_BMP = 0x4efc94, 0x4efcfc, 0x53baf0
GET_COLOR, GET_COLOR_RGBA, RGB2PIXEL, GET_DRAW_TEXT_SIZE = 0x42fd80, 0x42fddc, 0x56bf30, 0x53a524
SET_DC_ATTR, SELECT_FONT, DRAWTEXT, FILLBOX, ROUNDRECT, BITBLT = 0xac6c00, 0xac8340, 0xac7030, 0xac7df0, 0xac83e0, 0xac7bd0
IS_FILE_EXIT, FIND_WIN = 0x54565c, 0x47226c
SHOW_SCAN, SHOW_PLAY, SHOW_SYS, SHOW_MAIN_TEST = 0x69fa50, 0x557bc0, 0x56cd90, 0x6800c0
INIT_THEME_SETTING, DESTROY_THEME_SETTING = 0x4ed64c, 0x4ed6c0
GET_TSET = {0x503ff0: 'ps', 0x503f68: 'ss', 0x50407c: 'bt', 0x504108: 'scan',
            0x4f706c: 'home_cate', 0x4f7180: 'home_playing', 0x4f70f4: 'home_file', 0x4f7298: 'home_recorder',
            0x4f720c: 'home_setting', 0x4f7324: 'home_ebook', 0x4f73b0: 'home_calculator', 0x4f74c8: 'home_picture'}


class World:
    def __init__(self, patched=True, groups=A.GROUPS, titles=TITLES):
        m = self.m = mipsemu.Machine(PLAYER)
        if patched: A.apply(m, groups, titles)
        self.lang = 2; self.sd = 0; self.log = []; self.strs = {}
        def ret(v): m.r[2] = v & 0xffffffff
        def rec(name, val=0):
            def f(): self.log.append((name, m.r[4], m.r[5], m.r[6], m.r[7], m.r[29])); ret(val)
            return f
        for a, n in [(INIT_THEME_HOME, 'init_theme_home'), (DESTROY_THEME_HOME, 'destroy_theme_home'),
                     (UNLOAD_BMP, 'unload_bmp'), (GET_COLOR, 'get_color'), (GET_COLOR_RGBA, 'get_color_rgba'),
                     (RGB2PIXEL, 'RGB2Pixel'), (GET_DRAW_TEXT_SIZE, 'get_draw_text_size'), (SET_DC_ATTR, 'SetDCAttr'),
                     (SELECT_FONT, 'SelectFont'), (ROUNDRECT, 'RoundRect'), (BITBLT, 'BitBlt'),
                     (A.SHOW_LOCK, 'show_lock_screen'), (SHOW_SCAN, 'show_scan_setting_win'),
                     (SHOW_PLAY, 'show_play_settings'), (SHOW_SYS, 'show_system_settings'),
                     (SHOW_MAIN_TEST, 'show_main_test'), (INIT_THEME_SETTING, 'init_theme_setting'),
                     (DESTROY_THEME_SETTING, 'destroy_theme_setting')]:
            m.stubs[a] = rec(n, 1 if n == 'show_lock_screen' else 0)
        def get_cur_lang(): ret(self.lang)
        def is_file_exit(): self.log.append(('is_file_exit', self.cstr(m.r[4]))); ret(self.sd)
        def load_bmp():
            self.log.append(('load_bmp', m.r[4], self.cstr(m.r[5])))
            m.sw(m.r[4] + 8, 96); m.sw(m.r[4] + 0xc, 96); ret(0)
        def drawtext(): self.log.append(('DrawText', self.cstr(m.r[5]))); ret(1)
        def fillbox(): self.log.append(('FillBoxWithBitmap', m.lw(m.r[29] + 0x14))); ret(1)
        def get_text():
            s = self.cstr(m.r[4]) + '/' + self.cstr(m.r[5])
            if s not in self.strs:
                a = m.malloc(64); m.write(a, s.encode() + b'\0'); self.strs[s] = a
            self.log.append(('get_text', s)); ret(self.strs[s])
        def find_win(): ret(self.win)
        def tset():
            n = GET_TSET[self.m.pc]; a = m.malloc(64); m.write(a, (('theme/' if n.startswith('home') else 'theme/setting/') + n).encode() + b'\0'); ret(a)
        m.stubs[A.GET_CUR_LANG] = get_cur_lang; m.stubs[IS_FILE_EXIT] = is_file_exit; m.stubs[A.LOAD_BMP] = load_bmp
        m.stubs[DRAWTEXT] = drawtext; m.stubs[FILLBOX] = fillbox; m.stubs[A.GET_TEXT] = get_text
        m.stubs[FIND_WIN] = find_win
        for a in GET_TSET: m.stubs[a] = tset
        # the Settings window: win -> root view -> +0x80 details (four BITMAPs of 0x20 bytes)
        self.details = m.malloc(0x80)
        root = m.malloc(0x100); m.sw(root + 0x80, self.details)
        self.win = m.malloc(0x60); m.sw(self.win, root)

    def cstr(self, a):
        out = b''
        while True:
            c = self.m.lb(a)
            if not c: return out.decode('utf-8')
            out += bytes([c]); a += 1

    def view(self, idx, flags=0):
        m = self.m
        v = m.malloc(0xc0)
        m.sw(v + 8, 170); m.sw(v + 0xc, 76)
        p = m.malloc(0x20); m.sw(p, flags); m.sw(v + 0x80, p)
        m.sw(v + 0x84, idx); m.sw(v + 0x88, 0x9000); m.sw(v + 0x8c, 1)
        return v

    def calls(self, name): return [e for e in self.log if e[0] == name]


def checks(log=print):
    ok = True
    def check(c, what):
        nonlocal ok
        if not c: ok = False
        log(('ok   ' if c else 'FAIL ') + what)

    # ---------------- the table
    w = World()
    tb = w.m.read(A.TABLE, A.NLANG * A.FIELD)
    check(tb == A.table_bytes(TITLES), f'table at {A.TABLE:#x}: 11 fields of {A.FIELD} bytes as table_bytes() builds them')
    try:
        A.table_bytes(['x' * 48] * 11); bad = False
    except AssertionError:
        bad = True
    check(bad, 'table_bytes refuses a 48-byte string (no room for the NUL)')

    # ---------------- Home item 9
    for slot in (1, 5, 8):
        w = World()
        A.set_home_slot(w.m, slot)
        got = []
        for lang in list(range(11)) + [-1, 11, 0x7fffffff]:
            w.lang = lang & 0xffffffff
            got.append(w.cstr(w.m.call('main_item_get_name', slot)))
        want = TITLES + [TITLES[A.ENGLISH]] * 3
        check(got == want, f'slot {slot}: main_item_get_name returns the table title of each place 0..10, English '
              f'for -1, 11, 0x7fffffff')
        n = len(w.log)
        v = w.view(slot)
        r = w.m.call('main_item_click', v, 0, 0)
        check(r == 1 and [e[0] for e in w.log[n:]] == ['show_lock_screen'],
              f'slot {slot}: main_item_click calls show_lock_screen once and returns 1 ({w.log[n:]})')
        w.log.clear()
        w.lang = 9
        v = w.view(slot, flags=3)
        w.m.call('main_item_draw', 0x9000, v, 0, 0)
        lb = w.calls('load_bmp'); fb = w.calls('FillBoxWithBitmap'); ub = w.calls('unload_bmp')
        dt = w.calls('DrawText')
        check(len(lb) == 1 and lb[0][2] == A.PATH96 and fb and fb[0][1] == lb[0][1] and ub and ub[0][1] == lb[0][1]
              and w.calls('destroy_theme_home'),
              f'slot {slot}: main_item_draw loads {A.PATH96} into its bitmap, destroy_theme_home, draws and unloads it')
        check(dt == [('DrawText', TITLES[9])], f'slot {slot}: main_item_draw draws the title of place 9 ({dt})')
    # a stock item next to it is unchanged
    w = World(); A.set_home_slot(w.m, 8)
    w.log.clear(); v = w.view(5, flags=1); w.m.call('main_item_draw', 0x9000, v, 0, 0)
    w2 = World(patched=False)
    w2.log.clear(); v2 = w2.view(5, flags=1); w2.m.call('main_item_draw', 0x9000, v2, 0, 0)
    check([e[0] for e in w.log] == [e[0] for e in w2.log] and w.calls('load_bmp')[0][2] == w2.calls('load_bmp')[0][2],
          'a stock item (slot 5) draws as in the stock player')

    # ---------------- Settings
    for sd in (0, 1):
        w = World(); w.sd = sd
        ws = World(patched=False); ws.sd = sd
        n = w.m.call(0x56c1d4, 0); ns = ws.m.call(0x56c1d4, 0)
        check(n == 4 + sd and ns == 3 + sd, f'factory file {"on" if sd else "off"} the SD card: {n} rows (stock {ns})')
        acts = []
        for row in range(n):
            w.log.clear()
            w.m.call(0x56c550, w.view(row), 0, 0)
            acts.append([e[0] for e in w.log if e[0] != 'is_file_exit'])
        want = [['show_scan_setting_win'], ['show_play_settings'], ['show_system_settings'], ['show_lock_screen']]
        if sd: want.append(['show_main_test'])
        check(acts == want, f'on_item_click rows 0..{n - 1}: {acts}')
        if not sd:
            w.log.clear(); w.m.call(0x56c550, w.view(4), 0, 0)
            check([e[0] for e in w.log if e[0] != 'is_file_exit'] == [], 'row 4 without the factory file: nothing')
        stock = []
        for row in range(ns):
            ws.log.clear(); ws.m.call(0x56c550, ws.view(row), 0, 0)
            stock.append([e[0] for e in ws.log if e[0] != 'is_file_exit'])
        check(stock == want[:3] + ([['show_main_test']] if sd else []),
              f'stock on_item_click for comparison: {stock}')
    # load_setting_bmp
    w = World()
    w.log.clear(); w.m.call('load_setting_bmp', w.details)
    lb = [(e[1] - w.details, e[2]) for e in w.calls('load_bmp')]
    check(lb == [(0x20, 'theme/setting/ps'), (0, 'theme/setting/ss'), (0x40, A.PATH52), (0x60, 'theme/setting/scan')],
          f'load_setting_bmp: +0x40 loads {A.PATH52}, the others as stock ({lb})')
    # item_view_draw: title and icon of each row, for several languages, with and without the factory file
    for sd in (0, 1):
        for lang in (2, 9, 0, -1):
            w = World(); w.sd = sd; w.lang = lang & 0xffffffff
            titles, icons = [], []
            for row in range(4 + sd):
                w.log.clear()
                w.m.call(0x56c634, 0x9000, w.view(row), 0, 0)
                titles.append([e[1] for e in w.calls('DrawText')])
                icons.append([e[1] - w.details for e in w.calls('FillBoxWithBitmap')])
            tl = TITLES[lang if 0 <= lang < 11 else A.ENGLISH]
            want_t = [['settings/update_ml'], ['settings/play_settings'], ['settings/sys_settings'], [tl]] + ([['tool']] if sd else [])
            want_i = [[0x60], [0x20], [0], [0x40]] + ([[0]] if sd else [])
            check(titles == want_t and icons == want_i and not w.calls('is_file_exit'),
                  f'item_view_draw, factory file {"on" if sd else "off"}, language {lang}: titles {titles}, '
                  f'bitmaps {[hex(i[0]) for i in icons]}')
    # stock item_view_draw for comparison (rows 0..2, and the tool row with the file)
    ws = World(patched=False); ws.sd = 1
    titles, icons = [], []
    for row in range(4):
        ws.log.clear(); ws.m.call(0x56c634, 0x9000, ws.view(row), 0, 0)
        titles.append([e[1] for e in ws.calls('DrawText')])
        icons.append([e[1] - ws.details for e in ws.calls('FillBoxWithBitmap')])
    check(titles == [['settings/update_ml'], ['settings/play_settings'], ['settings/sys_settings'], ['tool']]
          and icons == [[0x60], [0x20], [0], [0]], f'stock item_view_draw (file on): {titles} {icons}')
    # HOME alone (SETTINGS off) and SETTINGS alone (HOME off) with COMMON
    w = World(groups=('common', 'home')); A.set_home_slot(w.m, 3); w.lang = 4
    w2 = World(groups=('common', 'settings')); w2.lang = 4; w2.log.clear()
    w2.m.call(0x56c634, 0x9000, w2.view(3), 0, 0)
    check(w.cstr(w.m.call('main_item_get_name', 3)) == TITLES[4] and w2.calls('DrawText') == [('DrawText', TITLES[4])],
          'COMMON + HOME alone and COMMON + SETTINGS alone work')
    ws = World(groups=('common', 'home')); ws.sd = 1
    check(ws.m.call(0x56c1d4, 0) == 4, 'COMMON + HOME: the Settings menu is stock (4 rows with the file)')
    return ok


if __name__ == '__main__':
    sys.exit(0 if checks() else 1)
