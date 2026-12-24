"""F28 code and edit: after a restart the resumed song is loaded at its place but stays paused
(research/investigations/F28.md; imported by gen_f28.py).

One hook in `loop` (new_play.c, the play thread), at the call that starts the freshly opened song:
    0x4b8acc  jal .pic.av_ioctl(handle, 0x203 "play", 0, 0)  ->  jal f28_start   (same arguments, same delay slot)

f28_start runs in the play thread right after the stock resume seek (0x207) and before anything has been played:
- not the boot resume (ps+0x7a5 memory-start flag != 1), or a command already pending (ps+0x6c8 != 0):
  tail-jumps to .pic.av_ioctl, i.e. exactly the stock start;
- the boot resume: the decoder is NOT started; ps+0x18 (current time, absolute ms in the file) is set to the resume
  point (ps+0x7a8 plus the cue offset song+0x30 or the iso offset song+0x38, the same target as the stock seek), and
  the stock pause command is posted the way pause_play does it (ps+0x6d0 = 1, ps+0x6c8 = 2).
  `decoding` takes that command on its first pass (50 ms later) through its own pause case: DAC mute, status 2,
  av pause, notify_status, then waits in pause_play_thread.  The play key (resume_play) wakes it, and the stock
  resume path starts the decoder (0x203) where the seek left it; without headphones the pause case releases the
  decoder and the resume reopens it and seeks to ps+0x18, which is why ps+0x18 is set here.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B21', 'scripts'))
from masm import assemble   # noqa: E402

CAVE = (0x476b68, 0x476ee8)          # the free rest of query_all_table (dead; F27 holds 0x476afc-0x476b63)
FUNC = (0x476afc, 0x476ee8)          # the whole of query_all_table, for the dead check
SITE = 0x4b8acc                      # loop: jal .pic.av_ioctl (0x203, start playing)
AV_IOCTL = 0x418d20                  # .pic.av_ioctl
PS = 0xaf1424                        # the play service pointer


def cave_code():
    L = [
        'f28_start:',
        'lui $t0, 0xaf', 'lw $t0, 0x1424($t0)',          # ps
        'lbu $t1, 0x7a5($t0)', 'li $t2, 1',             # memory-start flag (set by load_mp at power-on only)
        'bne $t1, $t2, f28_play',
        'lw $t1, 0x6c8($t0)',                           # (delay) pending command
        'bnez $t1, f28_play',
        'lw $t1, 0x7a8($t0)',                           # (delay) resume position, ms in the track
        'lw $t3, 0x750($t0)',                           # the song
        'lw $t4, 4($t3)',                               # cue track?
        'beqz $t4, f28_iso',
        'lw $t4, 8($t3)',                               # (delay) iso track?
        'b f28_set',
        'lw $t5, 0x30($t3)',                            # (delay) cue offset
        'f28_iso:',
        'beqz $t4, f28_set',
        'move $t5, $zero',                              # (delay) plain file: no offset
        'lw $t5, 0x38($t3)',                            # iso offset
        'f28_set:',
        'addu $t1, $t1, $t5',
        'sw $t1, 0x18($t0)',                            # current time = the resume point
        'sw $t2, 0x6d0($t0)',                           # as pause_play: command flag 1 ...
        'li $t2, 2',
        'jr $ra',
        'sw $t2, 0x6c8($t0)',                           # (delay) ... command 2 (pause); the decoder is not started
        'f28_play:',
        f'j {AV_IOCTL:#x}',                             # stock: av_ioctl(handle, 0x203, 0, 0)
        'nop',
    ]
    return assemble(CAVE[0], L)


def labels():
    return cave_code()[1]


def edits():
    code, lab = cave_code()
    hook = assemble(SITE, [f'jal {lab["f28_start"]:#x}'])[0]
    return [
        (SITE, hook, ['jal 0x418d20'],
         'loop: jal .pic.av_ioctl(handle, 0x203) -> jal f28_start: at the power-on resume the song stays paused'),
        (CAVE[0], code, None, f'f28_start in the free rest of query_all_table (dead), {len(code)} bytes'),
    ]


def apply(m):
    for va, b, _, _ in edits():
        m.write(va, b)
