"""B22 code and edits: the new track's cover comes quickly, and a black cover stands in while it loads
(imported by gen_b22.py and b22_emu.py).

1. read_jpeg: libjpeg decodes at M/8 of the size (scale_num = M, scale_denom = 8), with the smallest M that still
   gives at least the size asked for (314 x 314 or 68 x 68), so the IDCT, upsampling and colour work shrink; the
   stock nearest-neighbour sampling then works on the smaller picture.
2. read_png: for a cover-sized request (both sides 1..PNG_MAXREQ), a PNG over PNG_LIMIT pixels is not decoded
   (libpng cannot decode scaled; 5000 x 5000 took 43 s): read_png frees its structures and returns -1, so the
   player falls back as for any picture that fails to load.  Other PNGs (theme, wallpaper, icons) load as stock.
3. load_image_action: when a cover is about to be decoded (an embedded picture, or a folder picture was found),
   the cover pictures (314 and 68 px) are drawn black at once and shown; the decoded cover replaces them.
   A track without any cover gets the default cover at once, as in stock.
4. load_image_callback (track change): the picture data are replaced only when the loading thread is idle with an
   empty queue (both branches; stock waited only while a cover view was open, with a racy wait), so a load of an
   earlier track can never finish after the new track's data are in place; the previous data are freed there.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble, hi, lo   # noqa: E402

CAVE = (0x522304, 0x522304 + 1460)  # print_m3u_list: a debug print of the M3U parser, dead (checked in gen_b22.py)
PNG_LIMIT = 1500 * 1500              # pixels; about 3.9 s at the owner's measured 1.7 us per pixel
PNG_MAXREQ = 320                     # b22_png acts only when the wanted size is at most this (covers: 314, 68)
POLL_US = 10000                      # b22_wait: poll period while the loading thread is busy

# player functions and PLT stubs
START_DEC, SMALL_SCALE = 0x70c0e0, 0x64714c
PNG_W, PNG_H = 0xac7300, 0xac71b0
PIS_LOCK, PIS_UNLOCK = 0x4d2ff8, 0x4d303c
MEMSET, FREE, USLEEP, LOCK, UNLOCK = 0xac7100, 0xac7450, 0xac73e0, 0xac7cc0, 0xac7630
CLEAR, DRAW_RR, FILL_CIRCLE, GET_COLOR = 0x42fca4, 0x4314b8, 0x431024, 0x42fd80
SEND_MSG, REFRESH, WAIT_IDLE = 0x424b38, 0x424760, 0x47318c
SHARE_INFO = 0xaf1450

# sites
SITE_JPEG = 0x646b84        # read_jpeg: jal jpeg_start_decompress
SITE_PNG = 0x6480f4         # read_png: jal small_scale
SITE_PNGRET = 0x648140      # read_png: move v0, zero (the success return)
SITE_BLACK_IN = 0x4d1344    # load_image_action, embedded picture: lw v0,0xf8(fp); addiu a1,v0,0x50
SITE_BLACK_OUT = 0x4d1d6c   # load_image_action, folder picture found: the same two words
SITE_WAIT = 0x4cff70        # load_image_callback, cover view open: jal wait_worker_idle
SITE_WAIT2 = 0x4d05b4       # load_image_callback, no cover view: start of the "watcher count is" log block
WAIT2_NEXT = 0x4d0770       # after that log block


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

        # ---- b22_png (read_png's call of small_scale: $a0 png, $a1 info, $a2 bitmap, $a3 w, stack h, mode, cancel).
        # Only for a cover-sized request (w and h 1..320): other pictures (theme, wallpaper, icons) load as stock.
        'b22_png:',
        'addiu $sp, $sp, -32', 'sw $ra, 28($sp)',
        'sw $a0, 32($sp)', 'sw $a1, 36($sp)', 'sw $a2, 40($sp)', 'sw $a3, 44($sp)',   # the caller's home slots
        'addiu $t0, $a3, -1', f'sltiu $t0, $t0, {PNG_MAXREQ}',          # 1 <= w <= PNG_MAXREQ
        'lw $t1, 48($sp)', 'addiu $t1, $t1, -1', f'sltiu $t1, $t1, {PNG_MAXREQ}',   # 1 <= h <= PNG_MAXREQ
        'and $t0, $t0, $t1',
        'beqz $t0, png_go', 'nop',
        f'jal {PNG_W:#x}', 'nop',
        'sw $v0, 16($sp)',
        'lw $a0, 32($sp)', f'jal {PNG_H:#x}', 'lw $a1, 36($sp)',
        'lw $t0, 16($sp)',
        'multu $t0, $v0', 'mfhi $t1', 'mflo $t2',
        f'lui $t3, {PNG_LIMIT >> 16:#x}', f'ori $t3, $t3, {PNG_LIMIT & 0xffff:#x}',
        'sltu $t3, $t3, $t2', 'or $t3, $t3, $t1',             # width x height > PNG_LIMIT ?
        'bnez $t3, png_big', 'nop',
        'png_go:',
        'lw $ra, 28($sp)',
        'lw $a0, 32($sp)', 'lw $a1, 36($sp)', 'lw $a2, 40($sp)', 'lw $a3, 44($sp)',
        f'j {SMALL_SCALE:#x}', 'addiu $sp, $sp, 32',
        'png_big:',
        'lw $ra, 28($sp)',
        'li $v0, -1', 'sw $v0, 0x2c($fp)',                    # read_png's unused local 0x2c: its return value
        'jr $ra', 'addiu $sp, $sp, 32',

        # ---- b22_black (load_image_action, $fp its frame): black covers, shown at once; then the two stock words
        'b22_black:',
        'addiu $sp, $sp, -64', 'sw $ra, 60($sp)', 'sw $s0, 56($sp)',
        f'lui $s0, {hi(SHARE_INFO):#x}', f'lw $s0, {lo(SHARE_INFO)}($s0)',
        'lw $t0, 0x64($s0)',                                  # 314 px bitmap's bmBits: none yet -> leave as is
        'beqz $t0, bk_out', 'nop',
        f'jal {PIS_LOCK:#x}', 'nop',
        'lw $a0, 0x64($s0)', 'move $a1, $zero', 'lw $a2, 0x60($s0)', 'lw $t1, 0x5c($s0)',
        f'jal {MEMSET:#x}', 'mul $a2, $a2, $t1',              # bmBits = 0 (pitch x height): black
        'lw $a0, 0x74($s0)', 'lw $a1, 0x8c($s0)',
        f'jal {CLEAR:#x}', 'lw $a2, 0x90($s0)',               # as stock before a cover is drawn
        'sw $zero, 32($sp)', 'sw $zero, 36($sp)', 'li $t0, 0x13a', 'sw $t0, 40($sp)', 'sw $t0, 44($sp)',
        'sw $zero, 16($sp)',
        'lw $a0, 0x74($s0)', 'addiu $a1, $s0, 0x50', 'addiu $a2, $sp, 32',
        f'jal {DRAW_RR:#x}', 'li $a3, 15',                    # the stock rounded cover, now black
        'lw $t0, 0xf0($s0)',                                  # 68 px bitmap's bmBits
        'beqz $t0, bk_flag', 'nop',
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

        # ---- b22_wait ($a0 = worker): until the loading thread waits for work with an empty queue; then free
        # the previous picture data (no job can use them; the caller copies the new ones)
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
        f'jal {UNLOCK:#x}', 'move $a0, $s0',
        f'jal {USLEEP:#x}', f'li $a0, {POLL_US}',
        'b w_loop', 'nop',
        'w_free:',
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
        (SITE_PNG, A(SITE_PNG, [f'jal {lab["b22_png"]:#x}']), ['jal 0x64714c'],
         f'read_png: jal small_scale -> jal b22_png (for a request of at most {PNG_MAXREQ} x {PNG_MAXREQ}, a PNG over '
         f'{PNG_LIMIT} pixels is not decoded: 0x2c($fp) = -1)'),
        (SITE_PNGRET, A(SITE_PNGRET, ['lw $v0, 0x2c($fp)']), ['move $v0, $zero'],
         'read_png: return 0 -> return 0x2c($fp) (0 as stock, set to 0 at entry; -1 from b22_png)'),
        (SITE_BLACK_IN, A(SITE_BLACK_IN, [f'jal {lab["b22_black"]:#x}', 'nop']), two,
         'load_image_action, embedded picture about to be decoded: lw/addiu -> jal b22_black (black covers at once; '
         'b22_black does the two words)'),
        (SITE_BLACK_OUT, A(SITE_BLACK_OUT, [f'jal {lab["b22_black"]:#x}', 'nop']), two,
         'load_image_action, folder picture found and about to be decoded: lw/addiu -> jal b22_black'),
        (SITE_WAIT, A(SITE_WAIT, [f'jal {lab["b22_wait"]:#x}']), [f'jal {WAIT_IDLE:#x}'],
         'load_image_callback, cover view open: jal wait_worker_idle -> jal b22_wait (idle and empty queue, under '
         'the worker mutex; frees the previous picture data)'),
        (SITE_WAIT2, A(SITE_WAIT2, ['lw $v0, 0x40($fp)', f'jal {lab["b22_wait"]:#x}', 'lw $a0, 0x94($v0)',
                                    f'b {WAIT2_NEXT:#x}', 'nop']),
         ['jal 0x531c04', 'nop', 'sw $v0, 0x5c($fp)', 'lui $v0, 0xaf', 'lw $s2, 0xfb0($v0)'],
         'load_image_callback, no cover view: the "watcher count is" log -> b22_wait, then on at 0x4d0770 '
         '(the rest of the log block, 0x4d05c8-0x4d076f, is no longer reached)'),
        (CAVE[0], code, None, 'cave in the dead print_m3u_list: b22_scale, b22_png, b22_black, b22_wait'),
    ]


def labels():
    return cave_code(CAVE[0])[1]


def apply(m):
    """write the edits into a mipsemu.Machine"""
    for va, b, _, _ in edits():
        m.write(va, b)
