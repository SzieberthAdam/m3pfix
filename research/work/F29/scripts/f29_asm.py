"""F29 code and edits: wake to Now Playing (research/investigations/F29.md; imported by gen_f29.py).

Two hooks, three functions in the free rest of query_all_table (dead), one .bss word (the "pending" flag):

    0x4a0fd4  power_key_screen_action, screen off -> on:  jal set_backlight_normal  ->  jal f29_wake
    0x668854  content_view_destroy of the lock window:    jal set_lock_screen_status(0)  ->  jal f29_unlock

f29_wake (UI thread, the screen is still off): if the lock screen is up (lock status != 0) it only sets the pending
flag (the decision waits for the unlock); otherwise it posts f29_go to the UI thread (send_msg 0x186a7, as
show_new_playing_win does).  Then it tail-jumps to set_backlight_normal: the stock wake continues unchanged.

f29_unlock (inside the destruction of the lock window): calls set_lock_screen_status(0) as stock, then, if the
pending flag is set, clears it and posts f29_go.  The flag is set only by a wake with the lock screen up, so a lock
screen shown and unlocked with the screen on (F26) unlocks as stock.

f29_go (a posted action, UI thread, after the current dispatch): does nothing unless the play status is 1 (playing),
the app status is 0, the lock status is 0, no media scan runs and no dialog is up.  Then, as the home item
"Now playing" would but without a second window 1:
- window 1 (the Now Playing window, new_playing_win.c) does not exist: show_playing_win_action(0) (the action the
  home click posts), unless the top window is the lock window 0x14;
- it exists: the windows above it are dismissed from the top one by one with dismiss_window_wrap(win, 0), as
  back_to_home (the swipe up to Home) dismisses them, until window 1 is on top; the loop also stops at window 2
  (Home), at window 0x14, on an empty stack, when a dismissal leaves the same top window (refused) and after 16 rounds.
  dismiss_window resumes the new top window itself (on_playing_resume).
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

CAVE = (0x476bcc, 0x476ee8)          # the free rest of query_all_table (F27 0x476afc-0x476b63, F28 0x476b68-0x476bcb)
FUNC = (0x476afc, 0x476ee8)          # the whole of query_all_table, for the dead check
FLAG = 0xb29f00                      # .bss page tail (zero-filled, unused): 1 = woken with the lock screen up

WAKE_SITE = 0x4a0fd4                 # power_key_screen_action: jal set_backlight_normal (screen off -> on)
UNLOCK_SITE = 0x668854               # content_view_destroy (lock window): jal set_lock_screen_status, a0 = 0

F = {                                # player functions used (checked against the symbol table by gen_f29.py)
    'send_msg': 0x424b38,
    'get_app_status': 0x424ed4,
    'get_lock_screen_status': 0x425c4c,
    'set_lock_screen_status': 0x425c94,
    'get_cur_dialog': 0x42c668,
    'dismiss_window_wrap': 0x470b70,
    'get_cur_window': 0x471e10,
    'find_win_by_id': 0x47226c,
    'set_backlight_normal': 0x4a2094,
    'get_play_status': 0x4c2750,
    'check_scanning': 0x4e7b34,
    'show_playing_win_action': 0x58a4fc,
}

MSG_ACTION = 0x186a7                 # send_msg(0x186a7, fn, arg): the UI thread runs fn(arg)
WIN_PLAYING, WIN_HOME, WIN_LOCK = 1, 2, 0x14
MAX_ROUNDS = 16


def _lines(go):
    f = F
    post = [                                         # send_msg(0x186a7, f29_go, 0)
        'lui $a0, 1', f'ori $a0, $a0, {MSG_ACTION & 0xffff:#x}',
        f'lui $a1, {hi(go):#x}', f'addiu $a1, $a1, {lo(go)}',
        f'jal {f["send_msg"]:#x}', 'move $a2, $zero',
    ]
    return [
        'f29_wake:',
        'addiu $sp, $sp, -0x18', 'sw $ra, 0x14($sp)',
        f'jal {f["get_lock_screen_status"]:#x}', 'nop',
        'beqz $v0, f29_wpost',
        f'lui $v1, {hi(FLAG):#x}',                   # (delay)
        'li $t0, 1',
        'b f29_wout',
        f'sw $t0, {lo(FLAG)}($v1)',                  # (delay) lock screen up: pending = 1, decide at the unlock
        'f29_wpost:',
        *post,
        'f29_wout:',
        'lw $ra, 0x14($sp)',
        f'j {f["set_backlight_normal"]:#x}',         # the stock call, as a tail call
        'addiu $sp, $sp, 0x18',

        'f29_unlock:',
        'addiu $sp, $sp, -0x18', 'sw $ra, 0x14($sp)',
        f'jal {f["set_lock_screen_status"]:#x}', 'nop',   # a0 = 0 from the caller (0x668850): the stock call
        f'lui $v1, {hi(FLAG):#x}',
        f'lw $v0, {lo(FLAG)}($v1)',
        'beqz $v0, f29_uout',
        f'sw $zero, {lo(FLAG)}($v1)',                # (delay) pending = 0 in every case
        *post,
        'f29_uout:',
        'lw $ra, 0x14($sp)',
        'jr $ra',
        'addiu $sp, $sp, 0x18',

        'f29_go:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $s1, 0x18($sp)', 'sw $s0, 0x14($sp)',
        f'jal {f["get_play_status"]:#x}', 'nop',
        'li $t0, 1',
        'bne $v0, $t0, f29_out', 'nop',              # only while playing (status 1)
        f'jal {f["get_app_status"]:#x}', 'nop',
        'bnez $v0, f29_out', 'nop',                  # normal app state only (not USB, sleep, charging, factory)
        f'jal {f["get_lock_screen_status"]:#x}', 'nop',
        'bnez $v0, f29_out', 'nop',                  # never under / instead of the lock screen
        f'jal {f["check_scanning"]:#x}', 'nop',
        'bnez $v0, f29_out', 'nop',                  # no media scan running
        f'jal {f["get_cur_dialog"]:#x}', 'nop',
        'bnez $v0, f29_out', 'nop',                  # no dialog up
        f'jal {f["find_win_by_id"]:#x}',
        f'li $a0, {WIN_PLAYING}',                    # (delay)
        'bnez $v0, f29_unwind',
        f'li $s1, {MAX_ROUNDS}',                     # (delay)
        f'jal {f["get_cur_window"]:#x}', 'nop',      # no Now Playing window: show one, as the home click does
        'beqz $v0, f29_out', 'nop',
        'lw $v1, 0x40($v0)',
        f'li $t0, {WIN_LOCK}',
        'beq $v1, $t0, f29_out', 'nop',
        f'jal {f["show_playing_win_action"]:#x}',
        'move $a0, $zero',                           # (delay)
        'b f29_out', 'nop',
        'f29_unwind:',                               # Now Playing exists: dismiss the windows above it
        'move $s0, $zero',
        'f29_loop:',
        f'jal {f["get_cur_window"]:#x}', 'nop',
        'beq $v0, $s0, f29_out',                     # same top as before: refused (or an empty stack at the start)
        'move $s0, $v0',                             # (delay)
        'beqz $s0, f29_out', 'nop',
        'lw $v1, 0x40($s0)',
        f'li $t0, {WIN_PLAYING}',
        'beq $v1, $t0, f29_out',                     # Now Playing on top: done
        f'li $t0, {WIN_HOME}',                       # (delay)
        'beq $v1, $t0, f29_out',
        f'li $t0, {WIN_LOCK}',                       # (delay)
        'beq $v1, $t0, f29_out', 'nop',
        'move $a0, $s0',
        f'jal {f["dismiss_window_wrap"]:#x}',
        'move $a1, $zero',                           # (delay)
        'addiu $s1, $s1, -1',
        'bnez $s1, f29_loop', 'nop',
        'f29_out:',
        'lw $s0, 0x14($sp)', 'lw $s1, 0x18($sp)', 'lw $ra, 0x1c($sp)',
        'jr $ra',
        'addiu $sp, $sp, 0x20',
    ]


def cave_code():
    _, lab = assemble(CAVE[0], _lines(CAVE[0]))      # first pass: where f29_go lands
    code, lab2 = assemble(CAVE[0], _lines(lab['f29_go']))
    assert lab2 == lab
    return code, lab


def labels():
    return cave_code()[1]


def edits():
    code, lab = cave_code()
    return [
        (WAKE_SITE, assemble(WAKE_SITE, [f'jal {lab["f29_wake"]:#x}'])[0], ['jal 0x4a2094', 'nop'],
         'power_key_screen_action (screen off -> on): jal set_backlight_normal -> jal f29_wake'),
        (UNLOCK_SITE, assemble(UNLOCK_SITE, [f'jal {lab["f29_unlock"]:#x}'])[0], ['jal 0x425c94', 'nop'],
         'content_view_destroy (lock window): jal set_lock_screen_status -> jal f29_unlock'),
        (CAVE[0], code, None,
         f'f29_wake, f29_unlock, f29_go in the free rest of query_all_table (dead), {len(code)} bytes'),
    ]


def apply(m):
    for va, b, _, _ in edits():
        m.write(va, b)
