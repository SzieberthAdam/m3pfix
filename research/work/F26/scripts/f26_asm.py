"""F26 code and edits: an instant lock screen, as a Home screen item (id 9) and as a fourth row of the Settings menu
(imported by gen_f26.py and f26_emu.py; research/investigations/F26.md).

Three edit groups, written by m3pfix:
  COMMON    f26_title and the title table, in the dead print_db_list (0x464828..0x464c93).  Written when HOME or
            SETTINGS is on (the factory bytes when both are off).  The table has NLANG = 11 fields of FIELD = 48
            bytes, one per player language place (index = get_cur_lang(), 0..10); each field is a NUL-terminated
            UTF-8 string (at most 47 bytes), padded with zeros.  m3pfix fills it with the title in the language of
            each place (table_bytes()); a value outside 0..10 (get_cur_lang() returns -1 before the language is
            loaded) uses place 2 (English, fixed).
  HOME      the three code blocks of Home item 9 (icon, click, title) and the 96 px picture path, after the table
            in print_db_list.  Written when item 9 stands in a Home slot; m3pfix then writes HOME_BLOCKS['icon'],
            ['click'], ['title'] into that slot's entries of the three home tables (0xa17d40, 0xa17d6c, 0xa17e2c).
  SETTINGS  in place in m5_setting_win.c: the row count +1, row 3 = Lock screen (click: show_lock_screen; title:
            f26_title; icon: the unused +0x40 bitmap, loaded from PATH52), the factory "tool" row moves to row 4.
            Written when the owner switches the Settings row on.

The click calls show_lock_screen (0x666ee0) directly: clicks run on the GUI thread, and the function shows the
lock window itself (it refuses silently during a scan, in the USB modes 2..4, while recording, with app status 2 and
in Bluetooth receiver mode).  It takes no argument.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

BASE = 0x400000
# player functions
SHOW_LOCK, GET_TEXT, LOAD_BMP, GET_CUR_LANG = 0x666ee0, 0x51fad0, 0x53b898, 0x52083c
# home: the exits of the three switch functions
HOME_ICON_EXIT, HOME_CLICK_EXIT, HOME_TITLE_EXIT = 0x5ad6cc, 0x5adc54, 0x5ae064
HOME_TABLES = (0xa17d40, 0xa17d6c, 0xa17e2c)        # icon, click, title (9 words each; entry = slot 0..8)
# settings strings and data
S_SETTINGS, S_TOOL = 0xa14a94, 0xa14a8c
TITLE_WITH_TOOLS = 0xade83c                         # update_ml, play_settings, sys_settings, tool

PATH96 = '/usr/project/res/m3pfix_lock96.png'       # Home tile (96 x 96)
PATH52 = '/usr/project/res/m3pfix_lock52.png'       # Settings row icon (52 x 52)

# ---- COMMON: print_db_list (dead debug print, 1132 bytes)
CAVE = (0x464828, 0x464c94)
TITLE_FN = 0x464828
NLANG, FIELD = 11, 48
TABLE = 0x464870
TABLE_END = TABLE + NLANG * FIELD                   # 0x464a80
TABLE_OFF = TABLE - BASE                            # file offset of the table
ENGLISH = 2
DEFAULT_TITLES = ['Lock screen'] * NLANG
# ---- HOME: after the table
HOME_BASE = TABLE_END


def pad4(b): return b + b'\0' * (-len(b) % 4)


def cstr(s): return pad4(s.encode('utf-8') + b'\0')


def table_bytes(titles=None):
    """the 528 table bytes from 11 Python strings (index = player language place 0..10)"""
    titles = DEFAULT_TITLES if titles is None else titles
    assert len(titles) == NLANG, len(titles)
    out = b''
    for t in titles:
        b = t.encode('utf-8')
        assert 0 < len(b) < FIELD and b'\0' not in b, t
        out += b + bytes(FIELD - len(b))
    return out


def common_code():
    L = [
        # f26_title() -> v0 = the table field of the current language (never NULL)
        'f26_title:',
        'addiu $sp, $sp, -0x18', 'sw $ra, 0x14($sp)',
        f'jal {GET_CUR_LANG:#x}', 'nop',
        f'sltiu $t0, $v0, {NLANG}', 'bnez $t0, t_ok', 'nop',
        f'li $v0, {ENGLISH}',
        't_ok:',
        'sll $t0, $v0, 4', 'sll $v0, $v0, 5', 'addu $v0, $v0, $t0',     # * 48
        f'lui $t0, {hi(TABLE):#x}', f'addiu $t0, $t0, {lo(TABLE)}', 'addu $v0, $v0, $t0',
        'lw $ra, 0x14($sp)', 'jr $ra', 'addiu $sp, $sp, 0x18',
    ]
    code, lab = assemble(TITLE_FN, L)
    assert TITLE_FN + len(code) <= TABLE, hex(TITLE_FN + len(code))
    return code, lab


def home_code():
    p96 = HOME_BASE + 0x38                      # after the 14 code words (checked below)
    L = [
        # icon block: inside main_item_draw's frame; the BITMAP at 0x38($fp) is zeroed, init_theme_home ran
        'icon:',
        f'lui $a1, {hi(p96):#x}', f'addiu $a1, $a1, {lo(p96)}',
        f'jal {LOAD_BMP:#x}', 'addiu $a0, $fp, 0x38',
        f'j {HOME_ICON_EXIT:#x}', 'nop',
        # click block: inside main_item_click's frame; the exit returns 1
        'click:',
        f'jal {SHOW_LOCK:#x}', 'nop',
        f'j {HOME_CLICK_EXIT:#x}', 'nop',
        # title block: inside main_item_get_name's frame; the result is 0x18($fp)
        'title:',
        f'jal {TITLE_FN:#x}', 'nop',
        f'j {HOME_TITLE_EXIT:#x}', 'sw $v0, 0x18($fp)',
        'end:',
    ]
    code, lab = assemble(HOME_BASE, L)
    assert lab['end'] <= p96, hex(lab['end'])
    code = code + bytes(p96 - lab['end']) + cstr(PATH96)
    lab['p96'] = p96
    assert HOME_BASE + len(code) <= CAVE[1]
    return code, lab


HOME_BLOCKS = {k: v for k, v in home_code()[1].items() if k in ('icon', 'click', 'title')}

# ---- SETTINGS: in place (m5_setting_win.c)
T0, TEND = 0x56c818, 0x56c8e0         # item_view_draw: the title choice (50 words)
B0, BEND = 0x56ca30, 0x56caa8         # draw_item_view_bitmap: the bitmap choice (30 words)
P52_VA = TEND - len(cstr(PATH52))     # 0x56c8bc


def settings_title_code():
    L = [
        'lw $v0, 0x5c($fp)', 'lw $v1, 0x84($v0)',                       # row
        'sltiu $v0, $v1, 3', 'beqz $v0, ge3', 'sll $v0, $v1, 2',
        f'lui $a1, {hi(TITLE_WITH_TOOLS):#x}', 'addu $a1, $a1, $v0', f'lw $a1, {lo(TITLE_WITH_TOOLS)}($a1)',
        f'lui $a0, {hi(S_SETTINGS):#x}', f'jal {GET_TEXT:#x}', f'addiu $a0, $a0, {lo(S_SETTINGS)}',
        'b after', 'sw $v0, 0x30($fp)',                                  # rows 0..2: get_text("settings", key)
        'ge3:',
        'addiu $v0, $v1, -3', 'bnez $v0, tool', 'nop',
        f'jal {TITLE_FN:#x}', 'nop',
        'b after', 'sw $v0, 0x30($fp)',                                  # row 3: the F26 title
        'tool:',
        f'lui $v0, {hi(S_TOOL):#x}', f'addiu $v0, $v0, {lo(S_TOOL)}',
        'b after', 'sw $v0, 0x30($fp)',                                  # row 4: "tool" (factory row, as stock)
    ]
    code, lab = assemble(T0, L, {'after': TEND})
    assert T0 + len(code) <= P52_VA
    return code + bytes(P52_VA - T0 - len(code)) + cstr(PATH52), len(code)


def settings_bitmap_code():
    L = [
        'lw $v0, 0x3c($fp)', 'lw $v0, 0x84($v0)', 'lw $v1, 0x28($fp)',  # row, details
        'beqz $v0, st', 'addiu $a0, $zero, 0x60',                        # row 0: +0x60 (update media lib)
        'addiu $a1, $v0, -1', 'beqz $a1, st', 'addiu $a0, $zero, 0x20',  # row 1: +0x20 (play settings)
        'addiu $a1, $v0, -3', 'bnez $a1, st', 'move $a0, $zero',         # rows 2, 4: +0 (system settings)
        'addiu $a0, $zero, 0x40',                                        # row 3: +0x40 (F26 picture)
        'st:',
        'addu $v1, $v1, $a0', 'sw $v1, 0x20($fp)',
    ]
    code, _ = assemble(B0, L)
    return code + bytes(BEND - B0 - len(code)), len(code)


def A(va, L): return assemble(va, L)[0]


def edits(group, titles=None):
    """[(va, new bytes, expected stock disassembly or None, note)] of one group: 'common', 'home', 'settings'"""
    if group == 'common':
        code, lab = common_code()
        blob = code + bytes(TABLE - TITLE_FN - len(code)) + table_bytes(titles)
        return [(TITLE_FN, blob, None,
                 f'COMMON (dead print_db_list): f26_title {TITLE_FN:#x} ({len(code)} bytes; get_cur_lang(), outside '
                 f'0..10 -> {ENGLISH}; returns table + 48 * lang), the title table {TABLE:#x}..{TABLE_END - 1:#x} '
                 f'(11 x {FIELD} bytes, NUL-terminated UTF-8, written by m3pfix)')]
    if group == 'home':
        code, lab = home_code()
        return [(HOME_BASE, code, None,
                 f'HOME (dead print_db_list): item 9 blocks icon {lab["icon"]:#x} (load_bmp(fp+0x38, "{PATH96}")), '
                 f'click {lab["click"]:#x} (show_lock_screen), title {lab["title"]:#x} (f26_title); m3pfix writes '
                 'these three addresses into the slot entries of the home tables')]
    if group == 'settings':
        tcode, tn = settings_title_code()
        bcode, bn = settings_bitmap_code()
        return [
            (0x56c200, A(0x56c200, ['li $v0, 5']), ['addiu $v0, $zero, 4'],
             'get_setting_count, factory file on the SD card: 4 -> 5 rows'),
            (0x56c20c, A(0x56c20c, ['li $v0, 4']), ['addiu $v0, $zero, 3'], 'get_setting_count: 3 -> 4 rows'),
            (0x56c47c, A(0x56c47c, [f'lui $v0, {hi(P52_VA):#x}', f'addiu $v0, $v0, {lo(P52_VA)}']),
             ['jal 0x50407c', 'nop'],
             f'load_setting_bmp: the unused bitmap +0x40 (get_tset_bt, icon_bt_setting.png, missing from the theme) '
             f'loads "{PATH52}" ({P52_VA:#x})'),
            (0x56c5a8, A(0x56c5a8, ['li $v1, 4']), ['addiu $v1, $zero, 3'],
             'on_item_click: the factory tool row is row 4 (was 3)'),
            (0x56c614, A(0x56c614, [f'jal {SHOW_LOCK:#x}']), ['nop'],
             'on_item_click: the out-of-range exit (row 3 now) calls show_lock_screen; the stock nop at 0x56c618 is '
             'its delay slot, and the tool row\'s two branches land on 0x56c618, after the call'),
            (T0, tcode, None,
             f'item_view_draw: the title choice rewritten in place ({tn // 4} words): rows 0..2 '
             'get_text("settings", title_with_tools[row]), row 3 f26_title(), row 4 "tool"; no is_file_exit per '
             f'draw; the 52 px path at {P52_VA:#x}'),
            (B0, bcode, None,
             f'draw_item_view_bitmap: the bitmap choice rewritten in place ({bn // 4} words + nops): row 0 +0x60, '
             'row 1 +0x20, row 2 +0, row 3 +0x40 (F26), row 4 +0 (as stock)'),
        ]
    raise ValueError(group)


GROUPS = ('common', 'home', 'settings')
# the stock code at the in-place sites, for gen's checks (the whole rewritten ranges)
STOCK_RANGES = {T0: TEND - T0, B0: BEND - B0}


def apply(m, groups=GROUPS, titles=None):
    """write the edits of the groups into a mipsemu.Machine"""
    for g in groups:
        for va, b, _, _ in edits(g, titles):
            m.write(va, b)


def set_home_slot(m, slot):
    """what m3pfix's home_write does for item 9 in a slot (1..8): the three table words"""
    for t, k in zip(HOME_TABLES, ('icon', 'click', 'title')):
        m.sw(t + 4 * slot, HOME_BLOCKS[k])
