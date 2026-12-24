"""B21 code and edits: after an MP3 seek, silence the frames the decoder makes without its bit reservoir, then
fade in (imported by gen_b21.py and b21_emu.py).

The decoder object's word 0x1254 (stock: 1 = "mute the first output", set by dec_set, cleared by the mute) gets
a second meaning: with bit 31 set it is B21's seek state, bits 24-30 = frames silenced so far, bits 0-23 = bytes
of MP3 data the decoder has taken since the seek.  Stock dec_proc and B1's mp3_trim only test it for zero.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from masm import assemble

CAVE = (0x888388, 0x8884e0)        # LAME's id3tag_set_track (the player writes no MP3 tags): dead, see gen_b21.py
SITE_DRAIN = 0x91c2b0               # dec_proc: output of the call that empties hip's buffer (no input taken)
SITE_FEED = 0x91c330                # dec_proc: after the call that takes the input (the stock first-frame mute)
SITE_MARK = 0x91c670                # dec_set: 0x1254 = 1 after hip_decode_exit + hip_decode_init
RESUME_SET = 0x91c678               # dec_set after the store
FEED_NEXT = 0x91c360                # dec_proc after the stock mute block
MIN_BYTES = 1536                    # MP3 bytes taken after the seek before the output is trusted (3 x 511 reservoir)
MIN_FRAMES = 2                      # and at least this many outputs silenced (the reservoir frame + IMDCT overlap)
FADE_SHIFT = 9                      # fade-in over 2^9 = 512 samples (interleaved: 256 stereo frames, 5.8 ms)


def cave_code(base):
    L = [
        # b21_out: $s1 decoder, $s2 output descriptor, $s5 input bytes of this call, $a3 0 drain / 1 feed site.
        # Returns $v0 = 'PS16' (both sites store it as the output format).  Keeps $t2, $gp, $s*.
        'b21_out:',
        'lw $t0, 0x1254($s1)', 'lw $t1, 0x3c($s2)',
        'beqz $t0, ret', 'lw $t5, 0xc($s2)',
        'bltz $t0, seek', 'addu $t3, $t5, $t1',
        # 1 = the stock first-frame mute, only where stock has it (feed site) and only with output
        'beqz $a3, ret', 'nop', 'beqz $t1, ret', 'nop',
        'b zero', 'sw $zero, 0x1254($s1)',
        'seek:',
        'beqz $a3, outp', 'nop',
        'addu $t0, $t0, $s5', 'sw $t0, 0x1254($s1)',          # feed site: count the bytes taken
        'outp:',
        'beqz $t1, ret', 'sll $t4, $t0, 8',
        'srl $t4, $t4, 8', f'sltiu $t4, $t4, {MIN_BYTES}',    # too few bytes since the seek?
        'srl $t6, $t0, 24', 'andi $t6, $t6, 0x7f', f'sltiu $t6, $t6, {MIN_FRAMES}',   # too few frames silenced?
        'or $t4, $t4, $t6',
        'beqz $t4, fade', 'lui $t7, 0x100',
        'addu $t0, $t0, $t7', 'sw $t0, 0x1254($s1)',          # one more silenced frame
        'zero:',
        'sh $zero, 0($t5)', 'addiu $t5, $t5, 2', 'bne $t5, $t3, zero', 'nop',
        'b ret', 'nop',
        'fade:',
        'sw $zero, 0x1254($s1)', 'move $t6, $zero', f'li $t7, {1 << FADE_SHIFT}',
        'floop:',
        'beq $t5, $t3, ret', 'lh $t8, 0($t5)',
        'mul $t8, $t8, $t6', f'sra $t8, $t8, {FADE_SHIFT}', 'sh $t8, 0($t5)',
        'addiu $t6, $t6, 1', 'bne $t6, $t7, floop', 'addiu $t5, $t5, 2',
        'ret:',
        'lui $v0, 0x3631', 'jr $ra', 'addiu $v0, $v0, 0x5350',
        # b21_mark (from dec_set, $s0 decoder, $t0 = its mp3data pointer): a reset of a decoder that has already
        # parsed the stream (a seek) starts B21's seek state, the first one (start of the file) keeps stock's 1
        'b21_mark:',
        'beqz $t0, mk', 'li $v0, 1',
        'lw $t0, 0($t0)', 'beqz $t0, mk', 'nop',
        'lui $v0, 0x8000',
        'mk:',
        'sw $v0, 0x1254($s0)', f'j {RESUME_SET:#x}', 'nop',
    ]
    return assemble(base, L)


def edits():
    """[(va, new bytes, expected stock disassembly, note)]"""
    code, lab = cave_code(CAVE[0])
    assert CAVE[0] + len(code) <= CAVE[1], len(code)
    A = lambda va, L: assemble(va, L)[0]
    return [
        (SITE_DRAIN, A(SITE_DRAIN, [f'jal {lab["b21_out"]:#x}', 'move $a3, $zero']),
         ['lui $v0, 0x3631', 'addiu $v0, $v0, 0x5350'],
         'dec_proc, output of the call that empties hip\'s buffer: lui/addiu $v0 = PS16 -> jal b21_out ($a3 = 0; '
         'silences or fades this output after a seek; returns $v0 = PS16)'),
        (SITE_FEED, A(SITE_FEED, [f'jal {lab["b21_out"]:#x}', 'li $a3, 1', f'b {FEED_NEXT:#x}', 'sw $v0, 0xc($t2)']),
         ['lw $v1, 0x1254($s1)', 'lui $v0, 0x3631', 'addiu $v0, $v0, 0x5350', 'beqz $v1, 0x91c360'],
         'dec_proc, after the call that takes the input (stock first-frame mute) -> jal b21_out ($a3 = 1: stock '
         'mute for 1, counts the bytes taken in the seek state), then the stock format store and on to 0x91c360 '
         '(the old mute words 0x91c340-0x91c35c are no longer reached)'),
        (SITE_MARK, A(SITE_MARK, [f'j {lab["b21_mark"]:#x}', 'lw $t0, 0x38($s0)']),
         ['addiu $v0, $zero, 1', 'sw $v0, 0x1254($s0)'],
         'dec_set (codec set 0/1, sent after every seek): 0x1254 = 1 -> j b21_mark (0x80000000 when the stream '
         'header is already parsed, else 1 as stock)'),
        (CAVE[0], code, None,
         'cave in the dead id3tag_set_track (LAME tag writer): b21_out, b21_mark'),
    ]


def apply(m):
    """write the edits into a mipsemu.Machine"""
    for va, b, _, _ in edits():
        m.write(va, b)
