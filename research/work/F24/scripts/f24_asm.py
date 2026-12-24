"""F24 code and edits: a text line that does not fit its box scrolls "ping-pong": it shows its start for a while,
scrolls slowly to its end, waits there, scrolls back, waits again, and so on (imported by gen_f24.py and f24_emu.py).

Where (each part has a bit in the mask word at the end of the cave, set by m3pfix):
  MASK_NP     1  Now Playing (window id 1): the title (scroll_text_view) and the artist (text_view)
  MASK_INFO   2  Song info (window id 0xe): the rows (title, artist, album, genre, ...)
  MASK_FILES  4  the file browser rows (slv file items)
  MASK_OTHER  8  every other text_view and scroll_text_view (menus, settings, picture and e-book titles, ...)

How:
1. win_msg_handler, message 0xb1 (a refresh, posted by refresh_screen): before the invalid test, layout and draw,
   f24_walk(win) walks the window's live view tree (first child +0x18, next +0x20, parent +0xb8; views with +0x9c = 0
   are skipped with their children) in the GUI thread and moves every overflowing text of the kinds switched on:
   - scroll_text_view (draw 0x697524, priv +0x80): overflow priv+0x70, offset priv+0x74 (<= 0), counter priv+0x24
     (set_st_view_text clears it: a new text starts again at its start); repaint invalid_vg(v, 4);
   - text_view (draw 0x699790, priv +0xb0): priv+0x30 is 1 when the text is wider than the view (alloc_mem_dc, a new
     or relaid text) and 0 when it fits; F24 keeps its counter there (>= 2); overflow = text width priv+0x28 - view
     width; offset priv+0x34; repaint view+0x90 = 1 and invalid_vg(v, 4);
   - file browser row (draw 0x69e044, priv +0x80): overflow priv+0x90, offset priv+0x94, counter in the table (keyed
     by the row and its title pointer, so a recycled row starts again); repaint flag 0x80 in priv+0x28 (the row's own,
     never used, re-scroll path) and invalid_vg(v, 4);
   - Song info row (draw 0x588864): overflow and offset in the table (f24_info, the row's DrawText, stores the
     overflow); repaint invalid_vg(v, 4).
   The counter advances by the ticks since the last walk (at most 4), so other refreshes do not change the speed.
   When something moves, or a draw follows the walk (root+0x98 bit 4: the draw may measure a new text), and no tick is
   pending (once after a walk without one: the bit stays set in a window whose root has no own draw), one 40 ms job of the F24 timer service is started (created once);
   f24_tick (timer thread) counts the tick and posts a refresh.  While the screen is off the refresh is dropped, so
   no new job starts; the next refresh with the screen on starts it again.  When nothing overflows, nothing starts.
2. item_view_draw (Song info), the row text: jal DrawText -> jal f24_info: with MASK_INFO, a row whose text is wider
   than its box is drawn clipped to the box at the row's offset; otherwise as stock.
Ping-pong: 1 px per tick (25 px/s), P1 ticks at the start (3 s), P2 at the end (1.5 s).
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

CAVE = (0x493e68, 0x4943a0)          # the dead rest of delete_all_song_list (checked in gen_f24.py)
CAVE3 = (0x476d64, 0x476ee8)         # the free rest of query_all_table (after F27, F28, F29): f24_post
CAVE4 = (0x464adc, 0x464c94)         # the dead rest of print_db_list (after F26): f24_blit
CAVE2 = (0x522710, 0x5228b8)         # the dead rest of print_m3u_list (after B22): f24_info
DATA = 0xb29a68                      # .bss page tail (zero at start)
TICK, SEEN, TS, RUN, GEN, TAB = (DATA + k for k in (0, 4, 8, 0xc, 0x10, 0x14))
NTAB, ESZ = 16, 24                   # table: view, key, counter, overflow, offset, gen
FOLLOW = TAB + NTAB * ESZ            # a draw followed the last walk
DATA_END = FOLLOW + 4
MASK_NP, MASK_INFO, MASK_FILES, MASK_OTHER = 1, 2, 4, 8
MASK_ALL = 15
TICK_MS, P1, P2, DMAX = 40, 75, 38, 4
WIN_NP = 1                           # Now Playing (new_playing_win.c; 0x14 is the lock screen: research/investigations/F29.md)

# player functions and PLT stubs
DRAW_ST, DRAW_TV, DRAW_FILE, DRAW_INFO = 0x697524, 0x699790, 0x69e044, 0x588864
ROW_BAR = 0x40000000                 # file row priv+0x28: F24 moved it (f24_post), f24_blit keeps the bar column
BAR_X = 315                          # the alphabet bar column starts here (F9's strip; stock 320)
SLIDER_X = 336                       # with the letter bar off (m3pfix's Slider block): F9's slider column
NAME_END_NOBAR = -0xc                # ... and the name box ends 12 px before the row's right edge (stock)
BITBLT = 0xac7bd0
INVALID_VG, REFRESH = 0x60f9c8, 0x424760
CREATE_TS, START_JOB = 0x46b310, 0x46c0e4
DRAWTEXT, CLIPRECT, TEXT_W = 0xac7030, 0xac7db0, 0x541714

SITE_WALK = 0x4707b4     # win_msg_handler, 0xb1: lw v0,0x30(fp); lw v0,0(v0)
SITE_INFO = 0x588f04     # item_view_draw: jal DrawText (the row text)
SITE_BLIT = (0x69f19c, 0x69f250)   # file_item_draw: jal BitBlt (the row picture to the list), its two paths


def cave_code(base, mask=MASK_ALL):
    L = [
        # ---- f24_walk(a0 = win): returns v0 = *(win) for win_msg_handler's own test
        'f24_walk:',
        'addiu $sp, $sp, -0x38', 'sw $ra, 0x34($sp)',
        'sw $s0, 0x10($sp)', 'sw $s1, 0x14($sp)', 'sw $s2, 0x18($sp)', 'sw $s3, 0x1c($sp)',
        'sw $s4, 0x20($sp)', 'sw $s5, 0x24($sp)', 'sw $s6, 0x28($sp)', 'sw $s7, 0x2c($sp)',
        'move $s0, $a0',
        f'lui $s7, {hi(DATA):#x}', f'addiu $s7, $s7, {lo(DATA)}',
        # s1 = ticks since the last walk, at most DMAX
        'lw $t0, 0($s7)', 'lw $t1, 4($s7)', 'sw $t0, 4($s7)', 'subu $s1, $t0, $t1',
        f'sltiu $t2, $s1, {DMAX + 1}', 'bnez $t2, w_d', 'nop', f'li $s1, {DMAX}',
        'w_d:',
        'lw $t0, 0x10($s7)', 'addiu $t0, $t0, 1', 'sw $t0, 0x10($s7)',          # gen++
        # s2 = mask, s3 = the mask bit of text views in this window
        'lui $t0, %#x' % 0, 'nop',                                           # placeholder, patched below
        'w_m:',
        'lw $t0, 0x40($s0)', f'li $t1, {WIN_NP:#x}', f'li $s3, {MASK_OTHER}',
        'bne $t0, $t1, w_m2', 'nop', f'li $s3, {MASK_NP}',
        'w_m2:',
        'and $s3, $s3, $s2',
        'move $s4, $zero',                                                    # views moving
        'lw $s5, 0($s0)', 'beqz $s5, w_ret', 'nop', 'move $s6, $s5',
        'w_loop:',
        'lw $t0, 0x9c($s6)', 'beqz $t0, w_up', 'nop',                         # hidden: skip it and its children
        'jal f24_one', 'move $a0, $s6',
        'lw $t0, 0x18($s6)', 'beqz $t0, w_up', 'nop',
        'b w_loop', 'move $s6, $t0',
        'w_up:',
        'beq $s6, $s5, w_done', 'nop',
        'lw $t0, 0x20($s6)', 'bnez $t0, w_sib', 'nop',
        'lw $s6, 0xb8($s6)', 'bnez $s6, w_up', 'nop',
        'b w_done', 'nop',
        'w_sib:',
        'b w_loop', 'move $s6, $t0',
        'w_done:',
        # something moves: every visible text view of the window blits again (f24_post), because an ancestor with
        # its own draw (the cover page) repaints its whole area and would wipe the text views that did not change
        'jal f24_post', 'move $a0, $s5',
        # a draw follows this walk (root+0x98 bit 4) and none followed the walk before: one more tick, so a text
        # measured by that draw starts moving (once: the bit stays set in a window whose root has no own draw)
        'lw $t0, 0x98($s5)', 'andi $t0, $t0, 4',
        f'lw $t1, {FOLLOW - DATA:#x}($s7)', f'sw $t0, {FOLLOW - DATA:#x}($s7)',
        'bnez $t1, w_sw0', 'nop', 'addu $s4, $s4, $t0',
        'w_sw0:',
        # table sweep: an entry not seen in this walk is free again
        'lw $t2, 0x10($s7)', 'addiu $t0, $s7, 0x14', f'addiu $t1, $s7, {0x14 + NTAB * ESZ}',
        'w_sw:',
        'lw $t3, 0x14($t0)', 'beq $t3, $t2, w_sw2', 'nop', 'sw $zero, 0($t0)',
        'w_sw2:',
        f'addiu $t0, $t0, {ESZ}', 'bne $t0, $t1, w_sw', 'nop',
        # the tick: one job when something moves and none is pending
        'beqz $s4, w_ret', 'nop',
        'lw $t0, 0xc($s7)', 'bnez $t0, w_ret', 'nop',
        'lw $a0, 8($s7)', 'bnez $a0, w_start', 'nop',
        f'li $a0, {TICK_MS}', 'move $a1, $zero', 'move $a2, $zero',
        'lui $a3, %#x' % 0, 'nop',                                           # placeholder (f24_tick), patched below
        'w_c:',
        f'jal {CREATE_TS:#x}', 'nop',
        'sw $v0, 8($s7)', 'beqz $v0, w_ret', 'move $a0, $v0',
        'w_start:',
        'li $t0, 1', 'sw $t0, 0xc($s7)',
        f'jal {START_JOB:#x}', 'nop',
        'w_ret:',
        'lw $v0, 0($s0)',
        'lw $s0, 0x10($sp)', 'lw $s1, 0x14($sp)', 'lw $s2, 0x18($sp)', 'lw $s3, 0x1c($sp)',
        'lw $s4, 0x20($sp)', 'lw $s5, 0x24($sp)', 'lw $s6, 0x28($sp)', 'lw $s7, 0x2c($sp)',
        'lw $ra, 0x34($sp)', 'jr $ra', 'addiu $sp, $sp, 0x38',

        # ---- f24_one(a0 = view), inside f24_walk: s1 ticks, s2 mask, s3 text view bit, s4 count, s7 data
        'f24_one:',
        'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $a0, 0x18($sp)',
        'lw $t9, 0x30($a0)',
        f'lui $t0, {hi(DRAW_ST):#x}', f'addiu $t0, $t0, {lo(DRAW_ST)}', 'beq $t9, $t0, o_st', 'nop',
        f'lui $t0, {hi(DRAW_TV):#x}', f'addiu $t0, $t0, {lo(DRAW_TV)}', 'beq $t9, $t0, o_tv', 'nop',
        f'lui $t0, {hi(DRAW_FILE):#x}', f'addiu $t0, $t0, {lo(DRAW_FILE)}', 'beq $t9, $t0, o_file', 'nop',
        f'lui $t0, {hi(DRAW_INFO):#x}', f'addiu $t0, $t0, {lo(DRAW_INFO)}', 'beq $t9, $t0, o_info', 'nop',
        'o_ret:',
        'lw $ra, 0x1c($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',
        # scroll_text_view
        'o_st:',
        'beqz $s3, o_ret', 'nop',
        'lw $t8, 0x80($a0)', 'beqz $t8, o_ret', 'nop',
        'lw $a2, 0x70($t8)', 'blez $a2, o_ret', 'nop',
        'sw $t8, 0x14($sp)',
        'jal f24_step', 'lw $a1, 0x24($t8)',
        'lw $t8, 0x14($sp)', 'sw $v0, 0x24($t8)', 'addiu $s4, $s4, 1',
        'lw $t0, 0x74($t8)', 'beq $t0, $v1, o_ret', 'nop',
        'sw $v1, 0x74($t8)',
        'b o_inv', 'nop',
        # text_view
        'o_tv:',
        'beqz $s3, o_ret', 'nop',
        'lw $t8, 0xb0($a0)', 'beqz $t8, o_ret', 'nop',
        'lw $t0, 0x30($t8)', 'blez $t0, o_ret', 'nop',                      # fits (0)
        'lw $a2, 0x28($t8)', 'lw $t1, 8($a0)', 'lw $t2, 0($a0)', 'subu $t1, $t1, $t2', 'subu $a2, $a2, $t1',
        'blez $a2, o_ret', 'nop',
        'addiu $a1, $t0, -1',                                               # 1 (new) -> 0 = start again
        'sw $t8, 0x14($sp)',
        'jal f24_step', 'nop',
        'lw $t8, 0x14($sp)', 'addiu $v0, $v0, 1', 'sw $v0, 0x30($t8)', 'addiu $s4, $s4, 1',
        'lw $t0, 0x34($t8)', 'beq $t0, $v1, o_ret', 'nop',
        'sw $v1, 0x34($t8)',
        'lw $a0, 0x18($sp)', 'li $t0, 1', 'sw $t0, 0x90($a0)',
        'b o_inv', 'nop',
        # file browser row
        'o_file:',
        f'andi $t0, $s2, {MASK_FILES}', 'beqz $t0, o_ret', 'nop',
        'lw $t8, 0x80($a0)', 'beqz $t8, o_ret', 'nop',
        'lw $t0, 0x90($t8)', 'blez $t0, o_ret', 'nop',
        'sw $t8, 0x14($sp)',
        'lw $a1, 0($t8)', 'jal f24_find', 'li $a2, 1',
        'beqz $v0, o_ret', 'nop',
        'sw $v0, 0x10($sp)',
        'lw $t8, 0x14($sp)', 'lw $a2, 0x90($t8)', 'jal f24_step', 'lw $a1, 8($v0)',
        'lw $t0, 0x10($sp)', 'sw $v0, 8($t0)', 'addiu $s4, $s4, 1',
        'lw $t8, 0x14($sp)', 'lw $t0, 0x94($t8)', 'beq $t0, $v1, o_ret', 'nop',
        'sw $v1, 0x94($t8)',
        'lw $t0, 0x28($t8)', 'ori $t0, $t0, 0x80', 'sw $t0, 0x28($t8)',
        'b o_inv', 'nop',
        # Song info row (overflow from f24_info)
        'o_info:',
        f'andi $t0, $s2, {MASK_INFO}', 'beqz $t0, o_ret', 'nop',
        'move $a1, $zero', 'jal f24_find', 'move $a2, $zero',
        'beqz $v0, o_ret', 'nop',
        'lw $a2, 0xc($v0)', 'blez $a2, o_ret', 'nop',
        'sw $v0, 0x10($sp)',
        'jal f24_step', 'lw $a1, 8($v0)',
        'lw $t0, 0x10($sp)', 'sw $v0, 8($t0)', 'addiu $s4, $s4, 1',
        'lw $t1, 0x10($t0)', 'beq $t1, $v1, o_ret', 'nop',
        'sw $v1, 0x10($t0)',
        'o_inv:',
        'lw $a0, 0x18($sp)', f'jal {INVALID_VG:#x}', 'li $a1, 4',
        'b o_ret', 'nop',

        # ---- f24_step(a1 = counter, 0 = start again; a2 = overflow > 0; s1 = ticks) -> v0 counter (>= 1), v1 offset
        'f24_step:',
        'beqz $a1, s_ph', 'move $t0, $zero',
        'addiu $t0, $a1, -1', 'addu $t0, $t0, $s1',
        's_ph:',
        'sll $t1, $a2, 1', f'addiu $t1, $t1, {P1 + P2}',                    # period
        'sltu $t2, $t0, $t1', 'bnez $t2, s_in', 'nop',
        'subu $t0, $t0, $t1',
        'sltu $t2, $t0, $t1', 'bnez $t2, s_in', 'nop',
        'move $t0, $zero',
        's_in:',
        'addiu $v0, $t0, 1',
        f'sltiu $t2, $t0, {P1}', 'bnez $t2, s_out', 'move $v1, $zero',      # the start
        f'addiu $t3, $t0, {-P1}',                                           # t3 = phase - P1
        'sltu $t2, $t3, $a2', 'bnez $t2, s_out', 'subu $v1, $zero, $t3',    # to the end
        'subu $t3, $t3, $a2',                                               # phase - P1 - O
        f'sltiu $t2, $t3, {P2}', 'bnez $t2, s_out', 'subu $v1, $zero, $a2', # the end
        f'addiu $t3, $t3, {-P2}',
        'subu $v1, $t3, $a2',                                               # back: -O .. -1
        's_out:',
        'jr $ra', 'nop',

        # ---- f24_find(a0 = view, a1 = key, a2 = mode) -> v0 entry or 0; marks it seen
        # mode 1: find or take a free one; a different key starts it again.  mode 0: find by the view only.
        'f24_find:',
        f'lui $t7, {hi(DATA):#x}', f'addiu $t7, $t7, {lo(DATA)}',
        'lw $t6, 0x10($t7)',
        'addiu $t0, $t7, 0x14', f'addiu $t1, $t7, {0x14 + NTAB * ESZ}', 'move $t5, $zero',
        'f_loop:',
        'lw $t2, 0($t0)', 'bne $t2, $a0, f_nx', 'nop',
        'beqz $a2, f_hit', 'nop',
        'lw $t3, 4($t0)', 'beq $t3, $a1, f_hit', 'nop',
        'sw $a1, 4($t0)', 'sw $zero, 8($t0)', 'sw $zero, 0x10($t0)',
        'f_hit:',
        'sw $t6, 0x14($t0)', 'jr $ra', 'move $v0, $t0',
        'f_nx:',
        'bnez $t2, f_nx2', 'nop', 'bnez $t5, f_nx2', 'nop', 'move $t5, $t0',
        'f_nx2:',
        f'addiu $t0, $t0, {ESZ}', 'bne $t0, $t1, f_loop', 'nop',
        'beqz $a2, f_none', 'nop', 'beqz $t5, f_none', 'nop',
        'sw $a0, 0($t5)', 'sw $a1, 4($t5)', 'sw $zero, 8($t5)', 'sw $zero, 0xc($t5)', 'sw $zero, 0x10($t5)',
        'sw $t6, 0x14($t5)', 'jr $ra', 'move $v0, $t5',
        'f_none:',
        'jr $ra', 'move $v0, $zero',

        # ---- f24_tick(arg), the F24 timer service's thread: one tick, then a refresh
        'f24_tick:',
        'addiu $sp, $sp, -0x18', 'sw $ra, 0x14($sp)',
        f'lui $t7, {hi(DATA):#x}', f'addiu $t7, $t7, {lo(DATA)}',
        'lw $t0, 0($t7)', 'addiu $t0, $t0, 1', 'sw $t0, 0($t7)', 'sw $zero, 0xc($t7)',
        f'jal {REFRESH:#x}', 'nop',
        'lw $ra, 0x14($sp)', 'jr $ra', 'addiu $sp, $sp, 0x18',

        'f24_mask:',
        'nop',                                                              # the mask word (data)
    ]
    # f24_post (third cave; s4 = the walker's count of moving views): every visible text view blits again
    L3 = [
        'f24_post:',
        'beqz $s4, p_ret', 'move $t0, $a0',
        f'lui $t3, {hi(DRAW_TV):#x}', f'addiu $t3, $t3, {lo(DRAW_TV)}', 'li $t4, 1',
        f'lui $t5, {hi(DRAW_FILE):#x}', f'addiu $t5, $t5, {lo(DRAW_FILE)}', f'lui $t7, {ROW_BAR >> 16:#x}',
        'lw $t8, 0x40($s0)', f'addiu $t8, $t8, {-WIN_NP}', 'sltiu $t8, $t8, 1',   # t8 = the Now Playing window
        'p_loop:',
        'lw $t1, 0x9c($t0)', 'beqz $t1, p_up', 'nop',
        'lw $t1, 0x30($t0)', 'bne $t1, $t3, p_file', 'nop',
        'beqz $t8, p_kid', 'nop', 'sw $t4, 0x90($t0)',                       # text views: Now Playing only
        'p_file:',                                                          # a file row the walk moved (0x80):
        'bne $t1, $t5, p_kid', 'nop',                                       # mark it for f24_blit (bit 30)
        'lw $t2, 0x80($t0)', 'beqz $t2, p_kid', 'nop',
        'lw $t1, 0x28($t2)', 'andi $t6, $t1, 0x80', 'beqz $t6, p_kid', 'nop',
        'or $t1, $t1, $t7', 'sw $t1, 0x28($t2)',
        'p_kid:',
        'lw $t1, 0x18($t0)', 'beqz $t1, p_up', 'nop',
        'b p_loop', 'move $t0, $t1',
        'p_up:',
        'beq $t0, $a0, p_ret', 'nop',
        'lw $t1, 0x20($t0)', 'bnez $t1, p_sib', 'nop',
        'lw $t0, 0xb8($t0)', 'bnez $t0, p_up', 'nop',
        'b p_ret', 'nop',
        'p_sib:',
        'b p_loop', 'move $t0, $t1',
        'p_ret:',
        'jr $ra', 'nop',

    ]
    code3, lab4 = assemble(CAVE3[0], L3)
    L4 = [
        # ---- f24_blit (fourth cave), file_item_draw's two BitBlt calls of the row picture to the list (tail call, same
        # arguments: a3 the width, sp+0x18 the row's x on the screen).  A row that F24 moved (ROW_BAR, set by f24_post)
        # while the list is not repainted whole (the list's own repaint flag slv+0x90, which slv_draw clears after the
        # rows; not the state 2, priv+0x7c; the window's framebuffer not dirty, win+0x5c) is blitted only up to x BAR_X
        # (priv+0x90 is no test: it says the bar is shown and stays 1 at rest): the alphabet bar column keeps what is on the
        # screen, the bar or not, as the stock list leaves it (only the name moved; its box ends at x 312).  Otherwise
        # the stock blit.  The mark is cleared either way.
        'f24_blit:',
        'lw $t0, 0x94($fp)',                                                # the row (file_item_draw's frame)
        'lw $t1, 0x80($t0)', 'beqz $t1, x_go', 'nop',
        'lw $t2, 0x28($t1)', f'lui $t3, {ROW_BAR >> 16:#x}', 'and $t4, $t2, $t3', 'beqz $t4, x_go', 'nop',
        'xor $t2, $t2, $t3', 'sw $t2, 0x28($t1)',                           # the mark is used up
        'lw $t5, 0xb8($t0)', 'beqz $t5, x_go', 'nop',                       # the list view
        'lw $t7, 0x90($t5)', 'bnez $t7, x_go', 'nop',                       # the list repainted whole
        'lw $t6, 0x80($t5)', 'beqz $t6, x_go', 'nop',
        'lw $t7, 0x7c($t6)', 'li $t8, 2', 'beq $t7, $t8, x_go', 'nop',       # the state 2
        'move $t7, $t0',                                                    # view_group_search_attach_win, inline
        'x_win:',
        'lw $t8, 0x114($t7)', 'bnez $t8, x_have', 'nop',
        'lw $t7, 0xb8($t7)', 'bnez $t7, x_win', 'nop',
        'b x_cut', 'nop',
        'x_have:',
        'lw $t8, 0x5c($t8)', 'bnez $t8, x_go', 'nop',                       # framebuffer dirty: every row whole
        'x_cut:',
        'lw $t7, 0x18($sp)', f'li $t8, {BAR_X}', 'subu $t8, $t8, $t7',      # the width up to BAR_X
        'slt $t9, $t8, $a3', 'movn $a3, $t8, $t9',
        'blez $a3, x_none', 'nop',
        'x_go:',
        f'j {BITBLT:#x}', 'nop',
        'x_none:',
        'jr $ra', 'nop',
    ]
    code4, lab5 = assemble(CAVE4[0], L4)
    lab4.update(lab5)
    ext1 = {'f24_post': lab4['f24_post'], 'f24_blit': lab4['f24_blit']}
    # first pass for the labels, then the placeholders: mask loads and the f24_tick address
    _, lab = assemble(base, L, ext1)
    mk = lab['f24_mask']
    L2 = [
        # ---- f24_info: in place of item_view_draw's DrawText(hdc, text, -1, &rc) for the row text (format 0x24);
        # the row view is the caller's 0x84($fp)
        'f24_info:',
        'lui $t0, %#x' % 0, 'nop',                                           # placeholder (mask), patched below
        'i_m:',
        f'andi $t0, $t0, {MASK_INFO}', 'bnez $t0, i_go', 'nop',
        f'j {DRAWTEXT:#x}', 'nop',
        'i_go:',
        'addiu $sp, $sp, -0x58', 'sw $ra, 0x54($sp)',
        'sw $s0, 0x40($sp)', 'sw $s1, 0x44($sp)', 'sw $s2, 0x48($sp)', 'sw $s3, 0x4c($sp)', 'sw $s4, 0x50($sp)',
        'move $s0, $a0', 'move $s1, $a1', 'move $s2, $a3', 'lw $s3, 0x84($fp)',
        f'jal {TEXT_W:#x}', 'nop',                                          # a0 hdc, a1 text (font selected)
        'lw $t0, 8($s2)', 'lw $t1, 0($s2)', 'subu $t0, $t0, $t1',
        'subu $s4, $v0, $t0',                                               # overflow
        'move $a0, $s3', 'move $a1, $s1',
        'blez $s4, i_fit', 'li $a2, 1',
        'jal f24_find', 'nop',
        'beqz $v0, i_plain', 'nop',
        'sw $s4, 0xc($v0)', 'lw $t2, 0x10($v0)',                            # offset, kept in [-O, 0]
        'subu $t3, $zero, $s4', 'slt $t4, $t2, $t3', 'beqz $t4, i_o', 'nop', 'move $t2, $t3',
        'i_o:',
        'sw $t2, 0x38($sp)',
        'move $a0, $s0', f'jal {CLIPRECT:#x}', 'move $a1, $s2',
        'lw $t2, 0x38($sp)',
        'lw $t0, 0($s2)', 'addu $t0, $t0, $t2', 'sw $t0, 0x20($sp)',        # rc2: left + offset
        'lw $t1, 4($s2)', 'sw $t1, 0x24($sp)',
        'addu $t0, $t0, $s4', 'lw $t1, 8($s2)', 'addu $t0, $t0, $t1', 'lw $t1, 0($s2)', 'subu $t0, $t0, $t1',
        'addiu $t0, $t0, 8', 'sw $t0, 0x28($sp)',                           # right: left + offset + width + 8
        'lw $t1, 0xc($s2)', 'sw $t1, 0x2c($sp)',
        'sw $zero, 0x10($sp)', 'li $t0, 0x24', 'sw $t0, 0x14($sp)', 'sw $zero, 0x18($sp)',
        'move $a0, $s0', 'move $a1, $s1', 'li $a2, -1',
        f'jal {DRAWTEXT:#x}', 'addiu $a3, $sp, 0x20',
        'sw $v0, 0x3c($sp)',
        'sw $zero, 0x20($sp)', 'sw $zero, 0x24($sp)',                       # the whole row again
        'lw $t0, 8($s3)', 'lw $t1, 0($s3)', 'subu $t0, $t0, $t1', 'sw $t0, 0x28($sp)',
        'lw $t0, 0xc($s3)', 'lw $t1, 4($s3)', 'subu $t0, $t0, $t1', 'sw $t0, 0x2c($sp)',
        'move $a0, $s0', f'jal {CLIPRECT:#x}', 'addiu $a1, $sp, 0x20',
        'b i_ret', 'lw $v0, 0x3c($sp)',
        'i_fit:',                                                           # fits: forget an old overflow
        'jal f24_find', 'move $a2, $zero',
        'beqz $v0, i_plain', 'nop', 'sw $zero, 0xc($v0)', 'sw $zero, 0x10($v0)',
        'i_plain:',
        'sw $zero, 0x10($sp)', 'li $t0, 0x24', 'sw $t0, 0x14($sp)', 'sw $zero, 0x18($sp)',
        'move $a0, $s0', 'move $a1, $s1', 'li $a2, -1',
        f'jal {DRAWTEXT:#x}', 'move $a3, $s2',
        'i_ret:',
        'lw $s0, 0x40($sp)', 'lw $s1, 0x44($sp)', 'lw $s2, 0x48($sp)', 'lw $s3, 0x4c($sp)', 'lw $s4, 0x50($sp)',
        'lw $ra, 0x54($sp)', 'jr $ra', 'addiu $sp, $sp, 0x58',

    ]
    ext = {'f24_find': lab['f24_find']}
    def rep(label_after, new):
        i = L.index(label_after + ':')
        L[i - 2:i] = new
    rep('w_m', [f'lui $t0, {hi(mk):#x}', f'lw $s2, {lo(mk)}($t0)'])
    rep('w_c', [f'lui $a3, {hi(lab["f24_tick"]):#x}', f'addiu $a3, $a3, {lo(lab["f24_tick"])}'])
    i = L2.index('i_m:'); L2[i - 2:i] = [f'lui $t0, {hi(mk):#x}', f'lw $t0, {lo(mk)}($t0)']
    code, lab2 = assemble(base, L, ext1)
    assert lab2 == lab
    code = code[:-4] + (mask & 0xffffffff).to_bytes(4, 'little')
    code2, lab3 = assemble(CAVE2[0], L2, ext)
    lab.update(lab3)
    lab.update(lab4)
    return code, code2, code3, code4, lab


# Now Playing layout (written with MASK_NP only): a 12 px margin at both screen edges, so a long line is drawn from
# its start 12 px from the edge and its box is the visible width (the scroll can start); a line that fits stays centred
NP_LAYOUT = [
    (0x5935c4, ['addiu $a1, $zero, 12'], ['move $a1, $zero'],
     'title_view_on_layout: set_scroll_text_marge(title, 0, 0, 0, 0) -> left margin 12'),
    (0x5935cc, ['addiu $a3, $zero, 12'], ['move $a3, $zero'],
     'title_view_on_layout: right margin 12 (the title box is 12..328)'),
    (0x5939a4, ['addiu $a3, $zero, 0x13c'], ['addiu $a3, $zero, 0x14a'],
     'on_title_view_measure: first pass 316 wide (was 330): the artist line is at most 316 and centred'),
    (0x58aae0, ['addiu $a0, $zero, 0x13c'], ['addiu $a0, $zero, -1'],
     'create_play_code_info: the codec/album layout 316 wide (was wrap): the album line is at most 316, centred at x 12'),
    (0x58aae4, ['addiu $a1, $zero, 72'], ['addiu $a1, $zero, -1'],
     'create_play_code_info: and 72 high (was wrap): with a fixed width and a wrap height, linear_layout_on_measure '
     'writes 0x7fffffff into the width (a stock slip at 0x691570), which put the codec and album lines off the screen'),
]


def np_edits():
    return [(va, assemble(va, L)[0], want, note) for va, L, want, note in NP_LAYOUT]


# File browser rows (written with MASK_FILES only): the name's box ends at x 312 instead of 328, before the alphabet
# bar (x 320, with F9 315), so a long name scrolls to its end left of the bar instead of under its letters
FILES_LAYOUT = [
    (0x69eaf8, ['addiu $v0, $v0, -0x1c'], ['addiu $v0, $v0, -0xc'],
     'file_item_draw: the name box of a row without an action icon ends 28 px (was 12) before the row\'s right edge'),
]


def files_edits():
    return [(va, assemble(va, L)[0], want, note) for va, L, want, note in FILES_LAYOUT]


def edits(mask=MASK_ALL):
    """[(va, new bytes, expected stock disassembly, note)]; the cave last"""
    code, code2, code3, code4, lab = cave_code(CAVE[0], mask)
    assert CAVE4[0] + len(code4) <= CAVE4[1], len(code4)
    assert CAVE[0] + len(code) <= CAVE[1], len(code)
    assert CAVE3[0] + len(code3) <= CAVE3[1], len(code3)
    np_ = (np_edits() if mask & MASK_NP else []) + (files_edits() if mask & MASK_FILES else [])
    assert CAVE2[0] + len(code2) <= CAVE2[1], len(code2)
    A = lambda va, L: assemble(va, L)[0]
    return np_ + [
        (SITE_WALK, A(SITE_WALK, [f'jal {lab["f24_walk"]:#x}', 'lw $a0, 0x30($fp)']),
         ['lw $v0, 0x30($fp)', 'lw $v0, ($v0)'],
         'win_msg_handler, message 0xb1: lw v0,0x30(fp); lw v0,0(v0) -> jal f24_walk; lw a0,0x30(fp) (moves the '
         'overflowing texts of the window, returns v0 = *(win) as before)'),
        (SITE_INFO, A(SITE_INFO, [f'jal {lab["f24_info"]:#x}']), ['jal 0xac7030'],
         'item_view_draw (Song info): jal DrawText -> jal f24_info (the row text at its scroll offset, clipped to '
         'its box, when it is wider; else DrawText as stock)'),
    ] + [
        (site, A(site, [f'jal {lab["f24_blit"]:#x}']), [f'jal {BITBLT:#x}'],
         'file_item_draw: jal BitBlt -> jal f24_blit (a row F24 moved, while the list stands still, is blitted only '
         'up to the alphabet bar column; else the stock blit)')
        for site in SITE_BLIT
    ] + [
        (CAVE3[0], code3, None, f'cave (the rest of query_all_table, after F27, F28, F29): f24_post, {len(code3)} bytes'),
        (CAVE4[0], code4, None, f'cave (the dead rest of print_db_list, after F26): f24_blit, {len(code4)} bytes'),
        (CAVE2[0], code2, None, f'cave (dead rest of print_m3u_list): f24_info, {len(code2)} bytes'),
        (CAVE[0], code, None, f'cave (dead rest of delete_all_song_list): f24 code, {len(code)} bytes; the last word '
         'is the mask (1 Now Playing, 2 Song info, 4 file browser, 8 other texts)'),
    ]


def labels():
    return cave_code(CAVE[0])[4]


def li_t8(v):
    return int.from_bytes(assemble(0, [f'li $t8, {v}'])[0], 'little')


def blit_column_va():
    """the f24_blit word `li $t8, BAR_X` (m3pfix writes SLIDER_X there with the letter bar off)"""
    code4 = cave_code(CAVE[0])[3]
    hits = [CAVE4[0] + k for k in range(0, len(code4), 4) if int.from_bytes(code4[k:k + 4], 'little') == li_t8(BAR_X)]
    assert len(hits) == 1, hits
    return hits[0]


def letterbar_off_words():
    """{name: (va, word with the letter bar, word without it)}: the two words m3pfix changes with the letter bar off"""
    nb = FILES_LAYOUT[0][0]
    return {'name_box': (nb, assemble(nb, ['addiu $v0, $v0, -0x1c'])[0], assemble(nb, [f'addiu $v0, $v0, {NAME_END_NOBAR}'])[0]),
            'blit_column': (blit_column_va(), li_t8(BAR_X).to_bytes(4, 'little'), li_t8(SLIDER_X).to_bytes(4, 'little'))}


def apply(m, mask=MASK_ALL):
    """write the edits into a mipsemu.Machine"""
    for va, b, _, _ in edits(mask):
        m.write(va, b)
