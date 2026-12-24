"""F25 code and edits: date and time formats on the display (status bar clock, lock-screen clock faces), from strftime
format strings in a settings block that m3pfix writes (imported by gen_f25.py and f25_emu.py).

Settings block (BLOCK = 0x516e48, the start of the dead print_audio_cue_list; little-endian; 296 bytes):
  +0x000  u32   flags
                  bit 0 FOLLOW      pick the 12 h / 24 h variant by the player's own "24-hour" switch
                                    (sysconfig+0x18: 1 = 12 h; no sysconfig = 24 h)
                  bit 1 FORCE12     (only when bit 0 is 0) 1 = always 12 h, 0 = always 24 h
                  bit 2 BAR_SEC     the status bar shows seconds: a 250 ms timer (created at the first status-bar
                                    update) posts a status-bar update at each new second while the screen is on
                  bit 3 LOCK_SEC    the lock screen's big time shows seconds: its own timer runs every 250 ms
                                    (stock 1000 ms) and redraws the time at each new second (faces 0 and 1)
  +0x004  u32   bar_width         fixed width of the status-bar clock text view in px (stock 60), read by init_toolbar
  +0x008  9 x 32 bytes            NUL-terminated strftime formats (at most 31 bytes of UTF-8 each), slot-major:
                  slot 0 T_BAR  status bar time               +0x008 24 h, +0x028 12 h before noon, +0x048 12 h after noon
                  slot 1 T_LOCK lock-screen big time (0, 1)   +0x068 24 h, +0x088 12 h AM,          +0x0a8 12 h PM
                  slot 2 D_LOCK lock-screen date line (0-4)   +0x0c8 24 h, +0x0e8 12 h AM,          +0x108 12 h PM
                Variant: 24 h, or (12 h) tm_hour < 12 -> "before noon", else "after noon"; so AM/PM words and their
                position are literal text of the strings ("%I:%M de.", "오전 %-I:%M", or none).
                After strftime the result is the format of snprintf(out, size, result, weekday, month) where weekday
                = get_text("date", week[tm_wday]) and month = get_text("date", mon[tm_mon]) (the player's own
                localized names): so "%%s" in the strftime string gives the weekday, "%%1$s"/"%%2$s" the weekday or
                the month in any order (glibc positional arguments; do not mix "%%s" and "%%N$s" in one string), and
                a literal percent sign must be written "%%%%".  snprintf is called (and the names looked up) only when
                the strftime result contains a '%'.
                An EMPTY string at a lock-screen slot (T_LOCK, D_LOCK) leaves that face's stock text (the stock code
                is still in place and runs).  An empty T_BAR hides the status-bar clock (empty text).
  +0x128  code

Output buffers (snprintf truncates; UTF-8 can be cut in the middle of a character, so the PC tool must keep the
strings short enough): status bar 32 (.bss), dial 0 time 36, dial 0 date 128 (stack 256), dial 1 time 16, dial 1 date
36, dial 2 (draw_dial3) date 52, dials 3/4 (draw_dial2_4) date 56; the strftime result itself is at most 95 bytes.

Sites:
  toolbar_format_time 0x601014     -> rewritten whole (204 of 220 bytes): dt_bar formats into the .bss TBUF and
                                      returns it (the 8-byte stack buffer of toolbar_update_time_action is no longer
                                      used; BAR_SEC: creates the 250 ms timer once), plus draw_dial1's two fallbacks;
                                      its two callers use the returned pointer (0x603ad4, 0x5fdf04: addiu v0,fp,N -> nop)
  init_toolbar 0x5fdf4c            -> jal dt_width (a1 = bar_width from the block)
  lock_screen_on_create 0x668e34   -> jal dt_lsper (a0 = 250 with LOCK_SEC, else 1000)
  lock timer callback 0x66ebd0     -> posts dt_ls_action (stock action, then the per-second redraw) instead of
                                      timer_service_callback_action
  draw_dial0 time 0x669d6c, date 0x66a1dc; draw_dial1 time 0x66b3e0, date 0x66b7fc; draw_dial2_4 date 0x66cd44;
  draw_dial3 date 0x66ddb4         -> jal t_*: dt_fmt into the stock buffer and continue after the stock block, or
                                      (empty slot) run the displaced words and the stock block
  draw_dial3 hour 0x66db9c         -> jal t_d3h: the hour in 12 h mode is 1..12 (stock: always 0..23)
  draw_dial1: a time longer than 5 bytes (seconds, AM/PM) is drawn with the face's 52 px font (ctx+0x24) instead of
  80 px.
"""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

# cave: print_audio_cue_list (1460 bytes, dead; checked in gen_f25.py)
CAVE = (0x516e48, 0x516e48 + 1460)
BLOCK = CAVE[0]
FLAGS, WIDTH, FMT = BLOCK, BLOCK + 4, BLOCK + 8
FS, NSLOT, NVAR = 32, 3, 3
BLOCK_SIZE = 8 + NSLOT * NVAR * FS                    # 0x128
T_BAR, T_LOCK, D_LOCK = 0, 1, 2
FOLLOW, FORCE12, BAR_SEC, LOCK_SEC = 1, 2, 4, 8

# .bss (zeroed page tail after .bss; F24 uses 0xb29a68-0xb29bff)
DATA = 0xb29c00
TBUF, TBUF_SZ = DATA, 32                              # status-bar text
TMP, TMP_SZ = DATA + 0x20, 96                         # strftime result
TICKH, LAST, LSLAST = DATA + 0x80, DATA + 0x84, DATA + 0x88
DATA_END = DATA + 0x8c

# player functions, globals and PLT stubs
GET_CUR_DATE, GET_TEXT, GET_TIME_MODE, GET_CUR_LANG = 0x531c04, 0x51fad0, 0x4666a0, 0x52083c
SYSCONFIG, WEEK, MON, DATESTR = 0xaf1180, 0xade920, 0xade93c, 0xa22e88
CREATE_TS, SET_EXEC, START_JOB = 0x46b310, 0x46d010, 0x46c0e4
GET_SCREEN, GET_APP, REFRESH, FIND_WIN = 0x424e30, 0x424ed4, 0x424760, 0x47226c
TB_UPDATE, TB_ACTION, LS_ACTION = 0x601b08, 0x603a7c, 0x66ec08
DRAW_DIAL0, DRAW_DIAL1 = 0x6693dc, 0x66b1ac
PLT = {'sprintf': 0xac6c30, 'snprintf': 0xac8300, 'strftime': 0xac8290, 'time': 0xac7c00, 'strlen': 0xac7800,
       'SelectFont': 0xac8340}
STRFTIME, SNPRINTF, TIME, STRLEN, SELECTFONT = (PLT[k] for k in ('strftime', 'snprintf', 'time', 'strlen', 'SelectFont'))
TICK_MS, LS_FAST, LS_STOCK = 250, 250, 1000

# lock-screen sites: name, site, buffer (fp offset), size, tm (fp offset), slot, end of the stock block, fallback
LS_SITES = [
    ('t_d0t', 0x669d6c, 0x198, 36, 0x70, T_LOCK, 0x669e3c, GET_TIME_MODE),
    ('t_d0d', 0x66a1dc, 0x98, 128, 0x70, D_LOCK, 0x66a34c, GET_CUR_LANG),
    ('t_d1t', 0x66b3e0, 0x74, 16, 0x44, T_LOCK, 'd1_font', 'fb_d1t'),
    ('t_d1d', 0x66b7fc, 0x90, 36, 0x44, D_LOCK, 0x66b878, 'fb_d1d'),
    ('t_d24d', 0x66cd44, 0x94, 56, 0x44, D_LOCK, 0x66ce9c, GET_CUR_LANG),
    ('t_d3d', 0x66ddb4, 0x84, 52, 0x3c, D_LOCK, 0x66df0c, GET_CUR_LANG),
]
D1_END = 0x66b40c
TBF_SIZE = 220                                        # toolbar_format_time, rewritten whole
SITE_TBF, SITE_UPD, SITE_INIT, SITE_WIDTH, SITE_LSPER, SITE_LSCB, SITE_D3H = (
    0x601014, 0x603ad4, 0x5fdf04, 0x5fdf4c, 0x668e34, 0x66ebd0, 0x66db9c)


def la(reg, v):
    return [f'lui {reg}, {hi(v):#x}', f'addiu {reg}, {reg}, {lo(v)}']


def code_lines():
    L = [
        # ---- dt_mode() -> v0 = 1 for 12 h (leaf; t0-t2)
        'dt_mode:',
        f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)',
        f'andi $t1, $t0, {FOLLOW}', 'beqz $t1, m_force', 'srl $v0, $t0, 1',
        f'lui $t2, {hi(SYSCONFIG):#x}', f'lw $t2, {lo(SYSCONFIG)}($t2)',
        'beqz $t2, m_ret', 'move $v0, $zero',
        'lw $v0, 0x18($t2)', 'xori $v0, $v0, 1', 'jr $ra', 'sltiu $v0, $v0, 1',
        'm_force:',
        'jr $ra', 'andi $v0, $v0, 1',
        'm_ret:',
        'jr $ra', 'nop',

        # ---- dt_fmt(a0 buf, a1 size, a2 tm, a3 slot) -> v0 = 1 written, 0 empty format (buf untouched)
        'dt_fmt:',
        'addiu $sp, $sp, -0x38', 'sw $ra, 0x34($sp)',
        'sw $s0, 0x20($sp)', 'sw $s1, 0x24($sp)', 'sw $s2, 0x28($sp)', 'sw $s3, 0x2c($sp)',
        'move $s0, $a0', 'move $s1, $a1', 'move $s2, $a2',
        'jal dt_mode', 'move $s3, $a3',
        'beqz $v0, f_v', 'move $t0, $zero',                                   # 24 h: variant 0
        'lw $t1, 8($s2)', 'sltiu $t1, $t1, 12',
        'bnez $t1, f_v', 'li $t0, 1',                                         # before noon: 1
        'li $t0, 2',                                                          # after noon: 2
        'f_v:',
        'sll $t1, $s3, 1', 'addu $t1, $t1, $s3', 'addu $t1, $t1, $t0', f'sll $t1, $t1, 5',
        *la('$t2', FMT), 'addu $a2, $t2, $t1',
        'lbu $t3, 0($a2)', 'beqz $t3, f_ret', 'move $v0, $zero',
        'lw $t4, 0x18($s2)', 'sw $t4, 0x18($sp)',                             # wday, mon before any other call
        'lw $t4, 0x10($s2)', 'sw $t4, 0x1c($sp)',
        *la('$a0', TMP), f'li $a1, {TMP_SZ}',
        f'jal {STRFTIME:#x}', 'move $a3, $s2',
        f'lui $t0, {hi(TMP):#x}',
        'bnez $v0, f_ok', f'addiu $t0, $t0, {lo(TMP)}',
        'sb $zero, 0($t0)',                                                   # 0: too long (or empty)
        'f_ok:',
        'li $t2, 0x25',
        'f_scan:',
        'lbu $t1, 0($t0)', 'beqz $t1, f_plain', 'addiu $t0, $t0, 1',
        'bne $t1, $t2, f_scan', 'nop',
        'lw $t1, 0x18($sp)', 'sll $t1, $t1, 2', f'lui $t3, {hi(WEEK):#x}', 'addu $t3, $t3, $t1',
        f'lw $a1, {lo(WEEK)}($t3)',
        f'lui $a0, {hi(DATESTR):#x}', f'jal {GET_TEXT:#x}', f'addiu $a0, $a0, {lo(DATESTR)}',
        'sw $v0, 0x18($sp)',
        'lw $t1, 0x1c($sp)', 'sll $t1, $t1, 2', f'lui $t3, {hi(MON):#x}', 'addu $t3, $t3, $t1',
        f'lw $a1, {lo(MON)}($t3)',
        f'lui $a0, {hi(DATESTR):#x}', f'jal {GET_TEXT:#x}', f'addiu $a0, $a0, {lo(DATESTR)}',
        'sw $v0, 0x10($sp)',                                                  # 5th argument: month
        'b f_print', 'lw $a3, 0x18($sp)',                                     # 4th: weekday
        'f_plain:',                                                           # no conversion: a copy
        'f_print:',
        'move $a0, $s0', 'move $a1, $s1',
        f'lui $a2, {hi(TMP):#x}', f'jal {SNPRINTF:#x}', f'addiu $a2, $a2, {lo(TMP)}',
        'li $v0, 1',
        'f_ret:',
        'lw $s0, 0x20($sp)', 'lw $s1, 0x24($sp)', 'lw $s2, 0x28($sp)', 'lw $s3, 0x2c($sp)',
        'lw $ra, 0x34($sp)', 'jr $ra', 'addiu $sp, $sp, 0x38',

        # ---- dt_tick(arg): the 250 ms status-bar timer (timer thread): at a new second, screen on, app status 0,
        # toolbar_update_time() (posts toolbar_update_time_action to the GUI thread)
        'dt_tick:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)',
        f'jal {TIME:#x}', 'move $a0, $zero',
        f'lui $t0, {hi(LAST):#x}', f'lw $t1, {lo(LAST)}($t0)',
        'beq $v0, $t1, k_ret', 'sw $v0, 0x18($sp)',
        f'jal {GET_SCREEN:#x}', 'nop', 'beqz $v0, k_ret', 'nop',
        f'jal {GET_APP:#x}', 'nop', 'bnez $v0, k_ret', 'nop',
        'lw $v0, 0x18($sp)', f'lui $t0, {hi(LAST):#x}', f'sw $v0, {lo(LAST)}($t0)',
        f'jal {TB_UPDATE:#x}', 'nop',
        'k_ret:',
        'lw $ra, 0x1c($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',

        # ---- dt_width(): a1 = bar width (a0 kept)
        'dt_width:',
        f'lui $t0, {hi(WIDTH):#x}', 'jr $ra', f'lw $a1, {lo(WIDTH)}($t0)',

        # ---- dt_lsper(): a0 = the lock-screen timer period (a1 kept)
        'dt_lsper:',
        f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)', f'andi $t0, $t0, {LOCK_SEC}',
        'beqz $t0, p_ret', f'li $a0, {LS_STOCK}',
        f'li $a0, {LS_FAST}',
        'p_ret:',
        'jr $ra', 'nop',

        # ---- dt_ls_action(arg): the lock-screen timer's action (GUI thread): the stock action, then with LOCK_SEC
        # and the screen on, on face 0 or 1, at a new second: redraw the time part
        'dt_ls_action:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $s0, 0x18($sp)',
        f'jal {LS_ACTION:#x}', 'nop',
        f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)', f'andi $t0, $t0, {LOCK_SEC}',
        'beqz $t0, l_ret', 'nop',
        f'jal {GET_SCREEN:#x}', 'nop', 'beqz $v0, l_ret', 'nop',
        f'jal {FIND_WIN:#x}', 'li $a0, 0x14',
        'beqz $v0, l_ret', 'nop',
        'lw $v0, 0($v0)', 'beqz $v0, l_ret', 'nop',
        'lw $s0, 0x18($v0)', 'beqz $s0, l_ret', 'nop',
        'lw $t0, 0x80($s0)', 'beqz $t0, l_ret', 'nop',
        'lw $t1, 0x1f0($t0)', 'bnez $t1, l_ret', 'nop',
        'lw $t1, 0x12c($t0)', f'lui $t2, {hi(DRAW_DIAL0):#x}',
        f'addiu $t3, $t2, {lo(DRAW_DIAL0)}', 'beq $t1, $t3, l_face', f'addiu $t3, $t2, {lo(DRAW_DIAL1)}',
        'bne $t1, $t3, l_ret', 'nop',
        'l_face:',
        f'jal {TIME:#x}', 'move $a0, $zero',
        f'lui $t0, {hi(LSLAST):#x}', f'lw $t1, {lo(LSLAST)}($t0)',
        'beq $v0, $t1, l_ret', 'nop',
        f'sw $v0, {lo(LSLAST)}($t0)',
        'lw $t0, 0x80($s0)', 'lw $t1, 0x130($t0)', 'ori $t1, $t1, 1', 'sw $t1, 0x130($t0)',
        'li $t1, 1', 'sw $t1, 0x8c($s0)',
        f'jal {REFRESH:#x}', 'nop',
        'l_ret:',
        'lw $s0, 0x18($sp)', 'lw $ra, 0x1c($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',

        # ---- dt_site(a0 buf, a1 size, a2 tm, a3 slot; t8 continue when written, t9 fallback), entered with ra =
        # the site + 8 and the draw function's own fp/sp: dt_fmt, then jr t8 (after the stock block) or jr t9 (the
        # displaced stock words, which return to the site + 8 and so run the stock block)
        'dt_site:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $t8, 0x18($sp)', 'sw $t9, 0x14($sp)',
        'jal dt_fmt', 'nop',
        'lw $ra, 0x1c($sp)', 'lw $t8, 0x18($sp)', 'lw $t9, 0x14($sp)',
        'bnez $v0, s_ok', 'addiu $sp, $sp, 0x20',
        'jr $t9', 'nop',
        's_ok:',
        'jr $t8', 'nop',

        # ---- d1_font: draw_dial1's time was written: longer than 5 bytes -> the face's 52 px font (ctx+0x24)
        'd1_font:',
        f'jal {STRLEN:#x}', 'addiu $a0, $fp, 0x74',
        'sltiu $v0, $v0, 6', 'bnez $v0, d1_end', 'nop',
        'lw $v0, 0xdc($fp)', 'lw $a0, 0x88($v0)', 'lw $v0, 0x40($fp)',
        f'jal {SELECTFONT:#x}', 'lw $a1, 0x24($v0)',
        'd1_end:',
        f'j {D1_END:#x}', 'nop',

        # ---- t_d3h (draw_dial3's hour; v0 = ctx from the delay slot) -> v0 = hour, 1..12 in 12 h mode
        't_d3h:',
        'addiu $sp, $sp, -0x18', 'sw $ra, 0x14($sp)',
        'lw $t0, 0x138($v0)', 'jal dt_mode', 'sw $t0, 0x10($sp)',
        'lw $t0, 0x10($sp)',
        'beqz $v0, h_ret', 'nop',
        'bnez $t0, h_1', 'sltiu $t1, $t0, 13',
        'b h_ret', 'li $t0, 12',
        'h_1:',
        'bnez $t1, h_ret', 'nop',
        'addiu $t0, $t0, -12',
        'h_ret:',
        'move $v0, $t0',
        'lw $ra, 0x14($sp)', 'jr $ra', 'addiu $sp, $sp, 0x18',
    ]
    # thunks of the lock-screen sites
    for name, site, buf, size, tmo, slot, end, fb in LS_SITES:
        L += [f'{name}:',
              f'addiu $a0, $fp, {buf:#x}', f'li $a1, {size}', f'lw $a2, {tmo:#x}($fp)', f'li $a3, {slot}',
              f'lui $t8, %HI:{end}%', f'addiu $t8, $t8, %LO:{end}%',
              f'lui $t9, %HI:{fb}%', 'b dt_site', f'addiu $t9, $t9, %LO:{fb}%']
    return L


def tbf_lines():
    """dt_bar and draw_dial1's fallbacks, in place of toolbar_format_time (0x601014, 220 bytes)"""
    return [
        # ---- dt_bar() -> v0 = TBUF: the whole of toolbar_format_time (GUI thread; the caller's buffer is not used)
        'dt_bar:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $s0, 0x18($sp)',
        *la('$s0', TBUF),
        f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)', f'andi $t0, $t0, {BAR_SEC}',
        'beqz $t0, b_fmt', f'lui $t1, {hi(TICKH):#x}',
        f'lw $t2, {lo(TICKH)}($t1)', 'bnez $t2, b_fmt', 'nop',
        f'li $a0, {TICK_MS}', 'move $a1, $zero', 'move $a2, $zero',
        'lui $a3, %HI:dt_tick%', 'addiu $a3, $a3, %LO:dt_tick%',
        f'jal {CREATE_TS:#x}', 'nop',
        f'lui $t1, {hi(TICKH):#x}',
        'beqz $v0, b_fmt', f'sw $v0, {lo(TICKH)}($t1)',
        'move $a0, $v0', 'lui $a1, 0x7fff', f'jal {SET_EXEC:#x}', 'ori $a1, $a1, 0xffff',
        f'lui $t1, {hi(TICKH):#x}', f'jal {START_JOB:#x}', f'lw $a0, {lo(TICKH)}($t1)',
        'b_fmt:',
        f'jal {GET_CUR_DATE:#x}', 'nop',
        'move $a0, $s0', f'li $a1, {TBUF_SZ}', 'move $a2, $v0',
        'jal dt_fmt', f'li $a3, {T_BAR}',
        'bnez $v0, b_ret', 'nop',
        'sb $zero, 0($s0)',
        'b_ret:',
        'move $v0, $s0',
        'lw $s0, 0x18($sp)', 'lw $ra, 0x1c($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',

        # ---- fallbacks of draw_dial1's sites (the displaced words)
        'fb_d1t:',
        'lw $v0, 0x44($fp)', 'jr $ra', 'lw $v1, 8($v0)',
        'fb_d1d:',
        'lw $v0, 0x44($fp)', 'jr $ra', 'lw $v0, 0x14($v0)',

    ]


def _resolve(L, lab):
    def val(t):
        return lab[t] if t in lab else int(t, 0) if isinstance(t, str) else t
    out = []
    for s in L:
        if '%HI:' in s or '%LO:' in s:
            pre, rest = s.split('%', 1)
            kind, rest = rest.split(':', 1)
            t, post = rest.split('%', 1)
            v = val(t)
            s = pre + (f'{hi(v):#x}' if kind == 'HI' else f'{lo(v)}') + post
        out.append(s)
    return out


def _pass1(base, L, ext=None):
    tmp = [s if '%' not in s else (s.split('%')[0] + '0' + s.split('%', 2)[2]) for s in L]
    return assemble(base, tmp, ext)[1]


def cave_code():
    """(code after the settings block, code in place of toolbar_format_time, labels of both)"""
    base = BLOCK + BLOCK_SIZE
    L, T = code_lines(), tbf_lines()
    lab = _pass1(base, L)
    lab.update(_pass1(SITE_TBF, T, lab))
    code, lab1 = assemble(base, _resolve(L, lab), lab)
    tbf, lab2 = assemble(SITE_TBF, _resolve(T, lab), lab)
    assert all(lab[k] == v for k, v in {**lab1, **lab2}.items())
    assert len(tbf) <= TBF_SIZE, len(tbf)
    return code, tbf, lab


# ------------------------------------------------------------------ settings block

DEFAULT = {
    'flags': FOLLOW,
    'bar_width': 60,
    # stock look: 24 h "%02d:%02d"; 12 h: hour % 12, 0 -> 12, "%02d", no AM/PM
    'T_BAR': ('%H:%M', '%I:%M', '%I:%M'),
    'T_LOCK': ('%H:%M', '%I:%M', '%I:%M'),
    # empty: each face keeps its stock date line
    'D_LOCK': ('', '', ''),
}


def settings_block(s=None):
    """bytes of the settings block (BLOCK_SIZE) from a dict like DEFAULT (missing keys from DEFAULT)"""
    s = dict(DEFAULT, **(s or {}))
    out = bytearray()
    out += (s['flags'] & 0xffffffff).to_bytes(4, 'little')
    out += (s['bar_width'] & 0xffffffff).to_bytes(4, 'little')
    for slot in ('T_BAR', 'T_LOCK', 'D_LOCK'):
        v = s[slot]
        assert len(v) == NVAR, slot
        for f in v:
            b = f.encode('utf-8')
            assert len(b) < FS, (slot, f)
            out += b + bytes(FS - len(b))
    assert len(out) == BLOCK_SIZE
    return bytes(out)


def fmt_addr(slot, variant):
    return FMT + (slot * NVAR + variant) * FS


# ------------------------------------------------------------------ edits

def site_edits(lab, tbf):
    """[(va, new bytes, expected stock disassembly, note)] of the in-place sites"""
    A = lambda va, L: assemble(va, L)[0]
    out = [
        (SITE_TBF, tbf, ['addiu $sp, $sp, -0x28', 'sw $ra, 0x24($sp)', 'sw $fp, 0x20($sp)', 'move $fp, $sp'],
         f'toolbar_format_time rewritten ({len(tbf)} of {TBF_SIZE} bytes): dt_bar (formats the status-bar time into '
         'a 32-byte .bss buffer, returns it, creates the seconds timer once with BAR_SEC) and draw_dial1\'s fallbacks'),
        (SITE_UPD, bytes(4), ['addiu $v0, $fp, 0x20'],
         'toolbar_update_time_action: addiu v0,fp,0x20 -> nop (text_view_set_text gets the returned buffer)'),
        (SITE_INIT, bytes(4), ['addiu $v0, $fp, 0xa0'],
         'init_toolbar: addiu v0,fp,0xa0 -> nop (create_text_view gets the returned buffer)'),
        (SITE_WIDTH, A(SITE_WIDTH, [f'jal {lab["dt_width"]:#x}', 'lw $a0, 0x58($fp)']),
         ['lw $a0, 0x58($fp)', 'addiu $a1, $zero, 0x3c'],
         'init_toolbar: text_view_set_fix_width(clock, 60) -> width from the settings block (jal dt_width)'),
        (SITE_LSPER, A(SITE_LSPER, [f'jal {lab["dt_lsper"]:#x}', 'move $a1, $zero']),
         ['addiu $a0, $zero, 0x3e8', 'move $a1, $zero'],
         'lock_screen_on_create: lock-screen timer period 1000 ms -> 250 ms with LOCK_SEC (jal dt_lsper)'),
        (SITE_LSCB, A(SITE_LSCB, la('$v0', lab['dt_ls_action'])),
         ['lui $v0, 0x67', 'addiu $v0, $v0, -0x13f8'],
         'lock-screen timer callback: posts dt_ls_action (stock action + per-second time redraw) instead of '
         'timer_service_callback_action'),
        (SITE_D3H, A(SITE_D3H, [f'jal {lab["t_d3h"]:#x}', 'lw $v0, 0x38($fp)']),
         ['lw $v0, 0x38($fp)', 'lw $v0, 0x138($v0)'],
         'draw_dial3 (face 2): the hour through t_d3h (1..12 in 12 h mode)'),
        (0x669e58, A(0x669e58, ['addiu $a3, $zero, 0x154']), ['addiu $a3, $zero, 0xa1'],
         'draw_dial0 (face 0): the time box 340 px wide (was 161, sized for "HH:MM": "HH:MM:SS" was cut on both '
         'sides); the box is centred, the area was erased over the full width already'),
    ]
    stock = {0x669d6c: ['jal 0x4666a0', 'nop'], 0x66a1dc: ['jal 0x52083c', 'nop'],
             0x66b3e0: ['lw $v0, 0x44($fp)', 'lw $v1, 8($v0)'], 0x66b7fc: ['lw $v0, 0x44($fp)', 'lw $v0, 0x14($v0)'],
             0x66cd44: ['jal 0x52083c', 'nop'], 0x66ddb4: ['jal 0x52083c', 'nop']}
    where = {0x669d6c: 'draw_dial0 time', 0x66a1dc: 'draw_dial0 date', 0x66b3e0: 'draw_dial1 time',
             0x66b7fc: 'draw_dial1 date', 0x66cd44: 'draw_dial2_4 date', 0x66ddb4: 'draw_dial3 date'}
    for name, site, buf, size, tmo, slot, end, fb in LS_SITES:
        out.append((site, A(site, [f'jal {lab[name]:#x}', 'nop']), stock[site],
                     f'{where[site]}: jal {name} (dt_fmt(fp+{buf:#x}, {size}, {tmo:#x}(fp), '
                     f'{["T_BAR", "T_LOCK", "D_LOCK"][slot]}); an empty format runs the stock code)'))
    return out


def edits(settings=None):
    """[(va, new bytes, expected stock disassembly or None, note)]; the cave (settings block + code) last"""
    code, tbf, lab = cave_code()
    blk = settings_block(settings)
    cave = blk + code
    assert CAVE[0] + len(cave) <= CAVE[1], len(cave)
    return site_edits(lab, tbf) + [
        (CAVE[0], cave, None, f'cave (dead print_audio_cue_list): settings block {BLOCK_SIZE} bytes (flags, bar width, '
         f'9 strftime formats x {FS} bytes) + F25 code {len(code)} bytes'),
    ]


def labels():
    return cave_code()[2]


def apply(m, settings=None):
    """write the edits into a mipsemu.Machine"""
    for va, b, _, _ in edits(settings):
        m.write(va, b)
