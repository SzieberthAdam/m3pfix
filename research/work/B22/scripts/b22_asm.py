"""B22 code and edits (version 2): the new track's cover comes quickly, a black cover stands in while it loads, the
same cover is not decoded again, and a decode still running at a track change is cancelled (imported by gen_b22.py
and b22_emu.py).

1. read_jpeg: libjpeg decodes at M/8 of the size (scale_num = M, scale_denom = 8), with the smallest M that still
   gives at least the size asked for (314 x 314 or 68 x 68), so the IDCT, upsampling and colour work shrink; the
   stock nearest-neighbour sampling then works on the smaller picture.
2. load_image_action, before a decode (an embedded picture, or a folder picture was found): a key of the picture
   (embedded: kind 1, a djb2 hash of the song's directory and the picture's size in bytes; folder picture: kind 2,
   the hash of its path) is compared with the saved key.  Same key, the previous load ended with a cover shown
   (+0x98 = 1) and the 314 px bitmap has pixels: no black, no decode, straight to the stock success path (which
   redraws the cover DCs from the unchanged bitmaps).  Otherwise the key is saved and the cover pictures (314 and
   68 px) are drawn black at once and shown; the decoded cover replaces them.  A track without any cover gets the
   default cover at once, as in stock.
3. load_image_callback (track change): the picture data are replaced only when the loading thread is idle with an
   empty queue (both branches; stock waited only while a cover view was open, with a racy wait), so a load of an
   earlier track can never finish after the new track's data are in place; the previous data are freed there.
   While the thread is busy, b22_cancel = 1: load_image (in the loading thread only) passes &b22_cancel as the
   decoders' cancel pointer (read_jpeg, small_scale for PNG and scale for BMP stop at the next row) and fails at
   once while it is 1; the end of load_image_action draws nothing for a cancelled load and forgets the saved key.
   When the thread is idle, b22_cancel = 0 again (under the worker mutex).
Version 1 also skipped PNGs over 1500 x 1500 (b22_png); version 2 decodes every PNG as stock.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

CAVE = (0x522304, 0x522304 + 1460)  # print_m3u_list: a debug print of the M3U parser, dead (checked in gen_b22.py)
DATA = 0xb29a58                      # .bss page tail (zero at start): 16 bytes
CANCEL, KIND, HASH, SIZE = DATA, DATA + 4, DATA + 8, DATA + 12   # b22_cancel; the saved key (kind 0 = none)
POLL_US = 10000                      # b22_wait: poll period while the loading thread is busy

# player functions and PLT stubs
START_DEC = 0x70c0e0
PTHREAD_SELF = 0xac8520
PIS_LOCK, PIS_UNLOCK = 0x4d2ff8, 0x4d303c
MEMSET, FREE, USLEEP, LOCK, UNLOCK = 0xac7100, 0xac7450, 0xac73e0, 0xac7cc0, 0xac7630
CLEAR, DRAW_RR, FILL_CIRCLE, GET_COLOR = 0x42fca4, 0x4314b8, 0x431024, 0x42fd80
SEND_MSG, REFRESH, WAIT_IDLE = 0x424b38, 0x424760, 0x47318c
INIT_BITMAP = 0x645bb0               # init_bitmap(bitmap, w, h): RGB565, (re)allocates bmBits
SHARE_INFO = 0xaf1450

# sites
SITE_JPEG = 0x646b84        # read_jpeg: jal jpeg_start_decompress
SITE_LIMG = 0x6462ac        # load_image: sw zero,0x18(sp); lw a0,0x30(fp) (cancel pointer 0, first argument)
LIMG_RET = 0x6462c8         # load_image's epilogue (returns $v0)
SITE_BLACK_IN = 0x4d1344    # load_image_action, embedded picture: lw v0,0xf8(fp); addiu a1,v0,0x50
SITE_BLACK_OUT = 0x4d1d6c   # load_image_action, folder picture found: the same two words
SITE_WAIT = 0x4cff70        # load_image_callback, cover view open: jal wait_worker_idle
SITE_WAIT2 = 0x4d05b4       # load_image_callback, no cover view: start of the "watcher count is" log block
WAIT2_NEXT = 0x4d0770       # after that log block
SITE_END = 0x4d2310         # load_image_action, end: lw v0,0xf8(fp); lw v0,0x98(v0) (then beqz v0 -> no drawing)
LIA_RET = 0x4d2e6c          # load_image_action's epilogue (move v0, zero; ...)
OK_IN = 0x4d18dc            # embedded picture decoded: 0x98 = 1, release the copy, on to the drawing
OK_OUT = 0x4d2140           # folder picture decoded: 0x98 = 1, on to the drawing
RA_IN = SITE_BLACK_IN + 8   # b22_black's return address from the embedded site


def cave_code(base):
    L = [
        # ---- b22_scale ($a0 = cinfo, from read_jpeg between jpeg_read_header and jpeg_start_decompress):
        # the smallest M of 1..7 with W * M >= 8 * w and H * M >= 8 * h -> scale_num = M, scale_denom = 8
        'b22_scale:',
        'lw $t0, 0x360($a0)', 'lw $t1, 0x364($a0)',           # read_jpeg's wanted width, height (0x3c8/0x3cc(fp))
        'blez $t0, sc_go', 'nop', 'blez $t1, sc_go', 'nop',
        'lw $t2, 0x1c($a0)', 'lw $t3, 0x20($a0)',             # image_width, image_height
        'sll $t0, $t0, 3', 'sll $t1, $t1, 3',                 # 8 w, 8 h
        'li $t4, 1',
        'sc_loop:',
        'mul $t5, $t2, $t4', 'sltu $t5, $t5, $t0',            # W * M < 8 w ?
        'mul $t6, $t3, $t4', 'sltu $t6, $t6, $t1',            # H * M < 8 h ?
        'or $t5, $t5, $t6',
        'beqz $t5, sc_set', 'nop',
        'addiu $t4, $t4, 1', 'li $t7, 8',
        'bne $t4, $t7, sc_loop', 'nop',
        f'j {START_DEC:#x}', 'nop',                          # M = 8: full size, as stock
        'sc_set:',
        'sw $t4, 0x30($a0)', 'li $t5, 8', 'sw $t5, 0x34($a0)',  # scale_num = M, scale_denom = 8
        'sc_go:',
        f'j {START_DEC:#x}', 'nop',

        # ---- b22_limg (load_image, $fp its frame, at its 'sw zero,0x18(sp); lw a0,0x30(fp)'): in the loading thread
        # (share_info's worker) the decoders get &b22_cancel as their cancel pointer, and while b22_cancel is set
        # load_image fails at once (-1); in any other thread (theme, wallpaper, icons) the pointer stays 0, as stock
        'b22_limg:',
        'addiu $sp, $sp, -24', 'sw $ra, 20($sp)',
        'sw $zero, 0x18($fp)',                                # the stock word: no cancel pointer
        f'lui $t0, {hi(SHARE_INFO):#x}', f'lw $t0, {lo(SHARE_INFO)}($t0)',
        'beqz $t0, li_ret', 'nop',
        'lw $t0, 0x94($t0)',                                  # the worker
        'beqz $t0, li_ret', 'nop',
        f'jal {PTHREAD_SELF:#x}', 'nop',
        f'lui $t0, {hi(SHARE_INFO):#x}', f'lw $t0, {lo(SHARE_INFO)}($t0)',
        'lw $t0, 0x94($t0)', 'lw $t0, 0x98($t0)',             # its thread (pthread_create's first argument)
        'bne $v0, $t0, li_ret', 'nop',
        f'lui $t1, {hi(DATA):#x}', f'lw $t2, {lo(CANCEL)}($t1)',
        'bnez $t2, li_fail', f'addiu $t1, $t1, {lo(CANCEL)}',
        'sw $t1, 0x18($fp)',                                  # cancel pointer = &b22_cancel
        'li_ret:',
        'lw $a0, 0x30($fp)',                                  # the stock word: the first argument
        'lw $ra, 20($sp)',
        'jr $ra', 'addiu $sp, $sp, 24',
        'li_fail:',
        'addiu $sp, $sp, 24', 'li $v0, -1',
        f'j {LIMG_RET:#x}', 'nop',                           # load_image returns -1 without decoding

        # ---- b22_end (load_image_action's end, $fp its frame): a cancelled load draws nothing, sends nothing and
        # forgets the saved key; otherwise the two stock words ($v0 = +0x98, for the stock beqz)
        'b22_end:',
        f'lui $t0, {hi(DATA):#x}', f'lw $t1, {lo(CANCEL)}($t0)',
        'bnez $t1, e_cancel', 'lw $v0, 0xf8($fp)',
        'jr $ra', 'lw $v0, 0x98($v0)',
        'e_cancel:',
        f'sw $zero, {lo(KIND)}($t0)',
        f'j {LIA_RET:#x}', 'nop',                            # load_image_action returns (its epilogue)

        # ---- b22_black (load_image_action, $fp its frame): black covers, shown at once; then the two stock words
        # Version 2: first the key of the picture; the same picture still on show -> the stock success path at once.
        # While b22_cancel is set (a track change is waiting for this load to end) it does nothing.
        'b22_black:',
        'addiu $sp, $sp, -64', 'sw $ra, 60($sp)', 'sw $s0, 56($sp)',
        f'lui $s0, {hi(SHARE_INFO):#x}', f'lw $s0, {lo(SHARE_INFO)}($s0)',
        f'lui $t9, {hi(DATA):#x}', f'lw $t0, {lo(CANCEL)}($t9)',
        'bnez $t0, bk_out', 'nop',
        f'lui $t0, {RA_IN >> 16:#x}', f'ori $t0, $t0, {RA_IN & 0xffff:#x}',
        'bne $ra, $t0, bk_k2', 'nop',
        'li $t1, 1', 'lw $t3, 0x88($s0)',                     # embedded: kind 1, the song path **(+0x88)
        'beqz $t3, bk_hash', 'lw $t7, 0xa8($s0)',             # size: the embedded picture's bytes
        'b bk_hash', 'lw $t3, 0($t3)',
        'bk_k2:',
        'li $t1, 2', 'lw $t3, 0x70($fp)',                     # folder picture: kind 2, its path; size 0
        'move $t7, $zero',
        'bk_hash:',                                           # djb2: $t4 over the whole string, $t5 up to the last '/'
        'li $t4, 5381', 'li $t5, 5381',
        'beqz $t3, bk_hd', 'nop',
        'bk_hl:',
        'lbu $t6, 0($t3)',
        'beqz $t6, bk_hd', 'addiu $t3, $t3, 1',
        'li $t8, 0x2f',
        'bne $t6, $t8, bk_hn', 'nop',
        'move $t5, $t4',                                      # the hash of the bytes before this '/'
        'bk_hn:',
        'sll $t8, $t4, 5', 'addu $t4, $t8, $t4',
        'b bk_hl', 'addu $t4, $t4, $t6',                      # h = h * 33 + c
        'bk_hd:',
        'li $t8, 1',
        'bne $t1, $t8, bk_cmp', 'move $t2, $t4',              # kind 2: the whole path
        'move $t2, $t5',                                      # kind 1: the directory
        'bk_cmp:',
        f'lw $t0, {lo(KIND)}($t9)', 'bne $t0, $t1, bk_new', 'nop',
        f'lw $t0, {lo(HASH)}($t9)', 'bne $t0, $t2, bk_new', 'nop',
        f'lw $t0, {lo(SIZE)}($t9)', 'bne $t0, $t7, bk_new', 'nop',
        'lw $t0, 0x98($s0)', 'li $t8, 1',                     # the previous load ended with a cover shown
        'bne $t0, $t8, bk_new', 'nop',
        'lw $t0, 0x64($s0)',                                  # and the 314 px bitmap has pixels
        'beqz $t0, bk_new', 'nop',
        # the same picture is on show: no black, no decode; the stock success path redraws the unchanged bitmaps
        'lw $ra, 60($sp)', 'lw $s0, 56($sp)', 'addiu $sp, $sp, 64',
        f'lui $t0, {RA_IN >> 16:#x}', f'ori $t0, $t0, {RA_IN & 0xffff:#x}',
        'bne $ra, $t0, bk_skip2', 'nop',
        f'j {OK_IN:#x}', 'nop',
        'bk_skip2:',
        f'j {OK_OUT:#x}', 'nop',
        'bk_new:',
        f'sw $t1, {lo(KIND)}($t9)', f'sw $t2, {lo(HASH)}($t9)', f'sw $t7, {lo(SIZE)}($t9)',
        # version 1 from here
        'lw $t0, 0x64($s0)',                                  # 314 px bitmap's bmBits: none yet (the first cover
        'bnez $t0, bk_has', 'nop',                            # since the start) -> make it, as the decoders do
        'addiu $a0, $s0, 0x50', 'li $a1, 0x13a',
        f'jal {INIT_BITMAP:#x}', 'li $a2, 0x13a',
        'lw $t0, 0x64($s0)',
        'beqz $t0, bk_out', 'nop',                            # no memory: leave as is
        'bk_has:',
        f'jal {PIS_LOCK:#x}', 'nop',
        'lw $a0, 0x64($s0)', 'move $a1, $zero', 'lw $a2, 0x60($s0)', 'lw $t1, 0x5c($s0)',
        f'jal {MEMSET:#x}', 'mul $a2, $a2, $t1',              # bmBits = 0 (pitch x height): black
        'lw $a0, 0x74($s0)', 'lw $a1, 0x8c($s0)',
        f'jal {CLEAR:#x}', 'lw $a2, 0x90($s0)',               # as stock before a cover is drawn
        'sw $zero, 32($sp)', 'sw $zero, 36($sp)', 'li $t0, 0x13a', 'sw $t0, 40($sp)', 'sw $t0, 44($sp)',
        'sw $zero, 16($sp)',
        'lw $a0, 0x74($s0)', 'addiu $a1, $s0, 0x50', 'addiu $a2, $sp, 32',
        f'jal {DRAW_RR:#x}', 'li $a3, 15',                    # the stock rounded cover, now black
        'lw $t0, 0xf0($s0)',                                  # 68 px bitmap's bmBits (none yet: make it)
        'bnez $t0, bk_has68', 'nop',
        'addiu $a0, $s0, 0xdc', 'li $a1, 0x44',
        f'jal {INIT_BITMAP:#x}', 'li $a2, 0x44',
        'lw $t0, 0xf0($s0)',
        'beqz $t0, bk_flag', 'nop',
        'bk_has68:',
        'lw $a0, 0xf0($s0)', 'move $a1, $zero', 'lw $a2, 0xec($s0)', 'lw $t1, 0xe8($s0)',
        f'jal {MEMSET:#x}', 'mul $a2, $a2, $t1',
        'li $a0, 0x2a', 'li $a1, 0x2a',
        f'jal {GET_COLOR:#x}', 'li $a2, 0x2a',
        'li $t0, 0x22', 'sw $t0, 16($sp)', 'sw $v0, 20($sp)',
        'lw $a0, 0xfc($s0)', 'addiu $a1, $s0, 0xdc', 'li $a2, 0x22',
        f'jal {FILL_CIRCLE:#x}', 'li $a3, 0x22',              # the stock 68 px circle, now black
        'bk_flag:',
        'li $t0, 1', 'sw $t0, 0x98($s0)',                     # show the song cover pictures (now black)
        f'jal {PIS_UNLOCK:#x}', 'nop',
        'lui $a0, 1', 'ori $a0, $a0, 0x86ad', 'move $a1, $zero',
        f'jal {SEND_MSG:#x}', 'move $a2, $zero',              # the stock "cover changed" message
        'lw $t0, 0xa0($s0)',
        'blez $t0, bk_out', 'nop',
        f'jal {REFRESH:#x}', 'nop',
        'bk_out:',
        'lw $v0, 0xf8($fp)', 'addiu $a1, $v0, 0x50',          # the two stock words this call replaced
        'lw $ra, 60($sp)', 'lw $s0, 56($sp)',
        'jr $ra', 'addiu $sp, $sp, 64',

        # ---- b22_wait ($a0 = worker): until the loading thread waits for work with an empty queue (b22_cancel = 1
        # meanwhile); then b22_cancel = 0 and free the previous picture data (no job can use them; the caller copies
        # the new ones)
        'b22_wait:',
        'addiu $sp, $sp, -32', 'sw $ra, 28($sp)', 'sw $s0, 24($sp)',
        'beqz $a0, w_ret', 'move $s0, $a0',
        'w_loop:',
        f'jal {LOCK:#x}', 'move $a0, $s0',                    # the worker's mutex (offset 0)
        'lw $t0, 0x9c($s0)',                                  # stopping: do not wait, free nothing
        'bnez $t0, w_unl', 'nop',
        'lw $t0, 0xa0($s0)',                                  # idle: set only while it waits for work
        'beqz $t0, w_busy', 'nop',
        'lw $t0, 0x90($s0)',                                  # queue head
        'beqz $t0, w_free', 'nop',
        'w_busy:',
        f'lui $t0, {hi(DATA):#x}', 'li $t1, 1',
        f'sw $t1, {lo(CANCEL)}($t0)',                         # b22_cancel = 1: the running load stops
        f'jal {UNLOCK:#x}', 'move $a0, $s0',
        f'jal {USLEEP:#x}', f'li $a0, {POLL_US}',
        'b w_loop', 'nop',
        'w_free:',
        f'lui $t0, {hi(DATA):#x}',
        f'sw $zero, {lo(CANCEL)}($t0)',                       # b22_cancel = 0 (under the worker mutex)
        f'lui $t0, {hi(SHARE_INFO):#x}', f'lw $t0, {lo(SHARE_INFO)}($t0)',
        'lw $a0, 0xa4($t0)',
        f'jal {FREE:#x}', 'sw $zero, 0xa4($t0)',
        'w_unl:',
        f'jal {UNLOCK:#x}', 'move $a0, $s0',
        'w_ret:',
        'lw $ra, 28($sp)', 'lw $s0, 24($sp)',
        'jr $ra', 'addiu $sp, $sp, 32',
    ]
    return assemble(base, L)


def edits():
    """[(va, new bytes, expected stock disassembly, note)]"""
    code, lab = cave_code(CAVE[0])
    assert CAVE[0] + len(code) <= CAVE[1], len(code)
    A = lambda va, L: assemble(va, L)[0]
    two = ['lw $v0, 0xf8($fp)', 'addiu $a1, $v0, 0x50']
    return [
        (SITE_JPEG, A(SITE_JPEG, [f'jal {lab["b22_scale"]:#x}']), ['jal 0x70c0e0'],
         'read_jpeg: jal jpeg_start_decompress -> jal b22_scale (scale M/8 with the smallest M whose picture still '
         'covers the wanted size, then j jpeg_start_decompress)'),
        (SITE_LIMG, A(SITE_LIMG, [f'jal {lab["b22_limg"]:#x}', 'nop']), ['sw $zero, 0x18($sp)', 'lw $a0, 0x30($fp)'],
         'load_image: sw zero,0x18(sp); lw a0,0x30(fp) -> jal b22_limg; nop (in the loading thread the cancel pointer '
         'is &b22_cancel, and load_image fails at once while b22_cancel is set; elsewhere as stock; b22_limg does '
         'the two words)'),
        (SITE_BLACK_IN, A(SITE_BLACK_IN, [f'jal {lab["b22_black"]:#x}', 'nop']), two,
         'load_image_action, embedded picture about to be decoded: lw/addiu -> jal b22_black (same picture still '
         'shown: j 0x4d18dc, the stock success path; else save the key, black covers at once, the two words)'),
        (SITE_BLACK_OUT, A(SITE_BLACK_OUT, [f'jal {lab["b22_black"]:#x}', 'nop']), two,
         'load_image_action, folder picture found and about to be decoded: lw/addiu -> jal b22_black (same picture '
         'still shown: j 0x4d2140, the stock success path)'),
        (SITE_WAIT, A(SITE_WAIT, [f'jal {lab["b22_wait"]:#x}']), [f'jal {WAIT_IDLE:#x}'],
         'load_image_callback, cover view open: jal wait_worker_idle -> jal b22_wait (idle and empty queue, under '
         'the worker mutex; frees the previous picture data)'),
        (SITE_WAIT2, A(SITE_WAIT2, ['lw $v0, 0x40($fp)', f'jal {lab["b22_wait"]:#x}', 'lw $a0, 0x94($v0)',
                                    f'b {WAIT2_NEXT:#x}', 'nop']),
         ['jal 0x531c04', 'nop', 'sw $v0, 0x5c($fp)', 'lui $v0, 0xaf', 'lw $s2, 0xfb0($v0)'],
         'load_image_callback, no cover view: the "watcher count is" log -> b22_wait, then on at 0x4d0770 '
         '(the rest of the log block, 0x4d05c8-0x4d076f, is no longer reached)'),
        (SITE_END, A(SITE_END, [f'jal {lab["b22_end"]:#x}', 'nop']), ['lw $v0, 0xf8($fp)', 'lw $v0, 0x98($v0)'],
         'load_image_action, end: lw v0,0xf8(fp); lw v0,0x98(v0) -> jal b22_end; nop (cancelled: forget the key, '
         'return without drawing, message or 0x9c/0x124; else the two words)'),
        (CAVE[0], code, None, 'cave in the dead print_m3u_list: b22_scale, b22_limg, b22_end, b22_black, b22_wait'),
    ]


def labels():
    return cave_code(CAVE[0])[1]


def apply(m):
    """write the edits into a mipsemu.Machine"""
    for va, b, _, _ in edits():
        m.write(va, b)
