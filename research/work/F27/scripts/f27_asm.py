"""F27 code and edits: the lock screen without the playing song, or with the song but without its buttons
(research/investigations/F27.md; imported by gen_f27.py).

The flags word (the first word of the cave, written by m3pfix): bit 4 (0x10) HIDE_SONG, bit 5 (0x20) HIDE_CTRL.
- ls_status: 3 ("stopped") with HIDE_SONG, else get_play_status(): every lock-screen display decision that asks for the
  play status takes the stock "nothing playing" path (no song panel, no title on faces 0 and 1, plain face 0 background).
- ls_any: the same with HIDE_SONG or HIDE_CTRL: only for the unlock swipe limit (y < 317 while playing), so the swipe
  works on the whole screen when the panel is gone or has no buttons.
- ls_ctrl: at the end of lock_screen_song_info_view (its frame): with HIDE_CTRL, previous, next and play/pause are
  hidden (+0x9c = 0; hidden views get no touch, long presses included); then destroy_theme_lock_screen as stock.
The hardware keys are not touched.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

CAVE = (0x476afc, 0x476ee8)          # query_all_table (dead, checked in gen_f27.py)
FLAGS = CAVE[0]
HIDE_SONG, HIDE_CTRL = 0x10, 0x20
GPS, DTL = 0x4c2750, 0x4ef06c         # get_play_status, destroy_theme_lock_screen

STATUS_SITES = [  # jal get_play_status -> jal ls_status
    (0x667494, 'show_lock_screen: the song view hidden at creation when "stopped"'),
    (0x668bd8, 'lock_screen_on_create: face 0 panel background only while playing'),
    (0x6690b8, 'ls_msg_handler: the 5 s tick'),
    (0x66919c, 'ls_msg_handler: play status change'),
    (0x669320, 'ls_msg_handler: screen on'),
    (0x66a4d4, 'draw_dial0: title/artist'),
    (0x66aa40, 'draw_dial0: title/artist'),
    (0x66be48, 'draw_dial1: title/artist'),
    (0x66bf58, 'draw_dial1: title/artist'),
    (0x66c02c, 'draw_dial1: title/artist'),
]
ANY_SITE = (0x667e94, 'lock screen on_resume: the unlock swipe limited to y < 317 only while playing')
CTRL_SITE = (0x670680, 'lock_screen_song_info_view: jal destroy_theme_lock_screen -> jal ls_ctrl')


def cave_code(flags=HIDE_SONG | HIDE_CTRL):
    L = [
        'ls_any:', 'b ls_chk', 'li $t1, 0x30',
        'ls_status:', 'li $t1, 0x10',
        'ls_chk:', f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)', 'and $t0, $t0, $t1',
        'beqz $t0, ls_real', 'nop', 'jr $ra', 'li $v0, 3',
        'ls_real:', f'j {GPS:#x}', 'nop',
        'ls_ctrl:', f'lui $t0, {hi(FLAGS):#x}', f'lw $t0, {lo(FLAGS)}($t0)', 'andi $t0, $t0, 0x20',
        'beqz $t0, c_ret', 'nop',
        'lw $t0, 0x24($fp)', 'sw $zero, 0x9c($t0)',
        'lw $t0, 0x28($fp)', 'sw $zero, 0x9c($t0)',
        'lw $t0, 0x18($fp)', 'sw $zero, 0x9c($t0)',
        'c_ret:', f'j {DTL:#x}', 'nop',
    ]
    code, lab = assemble(CAVE[0] + 4, L)
    return (flags & 0xffffffff).to_bytes(4, 'little') + code, lab


def labels():
    return cave_code()[1]


def edits(flags=HIDE_SONG | HIDE_CTRL):
    code, lab = cave_code(flags)
    J = lambda va, t: assemble(va, [f'jal {t:#x}'])[0]
    out = [(va, J(va, lab['ls_status']), ['jal 0x4c2750'], note + ': jal get_play_status -> jal ls_status')
           for va, note in STATUS_SITES]
    out.append((ANY_SITE[0], J(ANY_SITE[0], lab['ls_any']), ['jal 0x4c2750'], ANY_SITE[1] + ': -> jal ls_any'))
    out.append((CTRL_SITE[0], J(CTRL_SITE[0], lab['ls_ctrl']), ['jal 0x4ef06c'], CTRL_SITE[1]))
    out.append((CAVE[0], code, None, f'cave (query_all_table, dead): the flags word and ls_any/ls_status/ls_ctrl, '
                f'{len(code)} bytes'))
    return out


def apply(m, flags=HIDE_SONG | HIDE_CTRL):
    for va, b, _, _ in edits(flags):
        m.write(va, b)
