"""AAC (M4A/MP4) part of the Gapless switch's lossy trimming: code and edits (imported by gen_gapless.py).

Measured in the emulator (aac_check.py): after the codec's start set(1), FAAD outputs nothing for the first frame
and 1024 samples per channel for every later frame; its output starts exactly 1024 samples into the encoded
stream.  So a file with priming P and V valid samples plays right when the decoder drops P - 1024 more samples at
the start and stops after V samples.

Splitter (mov):
  mov_read_elst      -> j aac_elst: reads the entries; one non-empty edit (media time, segment duration) is kept in
                        the stream context (+0x170 .. +0x178); empty edits (-1) are skipped; more, or a 64-bit value
                        that does not fit, mark the edit list unusable.
  mov_read_trak      stream context 0x170 -> 0x180 bytes (both the av_mallocz size and the memset size).
  mov_read_udta_string, iTunSMPB parsed (sscanf "%*X %X %X %X" = 3): j aac_smpb stores priming and valid count
                        in the splitter context (+0xf28 flag, +0xf2c, +0xf30); the context grows 0xf28 -> 0xf38.
  mov_read_esds      extradata av_mallocz(len + 1) -> av_mallocz(len + 17) (16 spare bytes, zeroed), and j aac_esds
                        records the buffer in the stream context (+0x17c): only this buffer has the room.
  mov_read_header    AAC branch (codec 0x116, 0x8d21c8) -> j aac_tail: for the stream whose extradata is the
                        decoder's (ctx+0x6d4) and has the room, take iTunSMPB, else the edit list, check them and
                        write 'GPLS', P, V into the spare bytes (4-aligned, after the extradata's size).
  mov_seek           j aac_unseek: a seek clears 'GPLS' (a resume or cue start before the decoder's first frame).
Decoder (aac):
  obj_aac_decoder    0x70 -> 0x80 bytes (trim state, zeroed by av_create_object_by_templet).
  aac_create         proc = aac_trim instead of aac_proc.
  aac_trim           first call: read 'GPLS', P, V after the extradata (mono or stereo only): skip = P - 1024,
                     left = V.  Calls aac_proc; while on, drops the first skip samples and stops after left samples.
                     Off for the rest of the stream when FAAD's frame counter is 0 before a later call (a set(1):
                     seek, B8 resume, cue start) or after any call (the first call decoded nothing), and when a
                     block is not 1024 samples per channel (SBR, HE-AAC: untouched).  A block dropped whole while the
                     packet has input left is followed by another aac_proc call at once.
"""
import struct
from masm import assemble, hi, lo

CAVE = (0x493948, 0x4943a0)        # rest of drop_song_list_table + delete_all_song_list (dead; gen_gapless checks)
AAC_PROC = 0x8f0024
MAGIC = struct.unpack('<I', b'GPLS')[0]
# splitter context / stream context / decoder object fields
C_SMPB_F, C_SMPB_P, C_SMPB_V = 0xf28, 0xf2c, 0xf30
CTX_SIZE_VA, CTX_SIZE_OLD, CTX_SIZE_NEW = 0xada134, 0xf28, 0xf38
S_MT, S_DUR, S_ST, S_BUF = 0x170, 0x174, 0x178, 0x17c
ST_OLD, ST_NEW = 0x170, 0x180
D_SKIP, D_LEFT, D_ON, D_INIT = 0x70, 0x74, 0x78, 0x7c
DEC_SIZE_VA, DEC_SIZE_OLD, DEC_SIZE_NEW = 0xadaaa4, 0x70, 0x80
MAX_PRIMING = 16384
ELST_SITE, ELST_BACK = 0x8c8510, None
SMPB_SITE, SMPB_BACK = 0x8d0984, 0x8cfdd0
ESDS_ALLOC, ESDS_SITE, ESDS_BACK = 0x8cc280, 0x8cc2a0, 0x8cbf60
TAIL_SITE, TAIL_BACK = 0x8d21c8, 0x8d21d0
SEEK_SITE, SEEK_BACK = 0x8d352c, 0x8d3534
TRAK_SITES = (0x8cb714, 0x8cb728)
CREATE_SITE = 0x8efcbc


def rd32_code():
    return ['rd32:', 'addiu $sp, $sp, -32', 'sw $ra, 28($sp)', 'sw $zero, 16($sp)', 'lw $t9, 0x24($a0)',
            'addiu $a1, $sp, 16', 'jalr $t9', 'li $a2, 4',
            'lbu $t0, 16($sp)', 'lbu $t1, 17($sp)', 'sll $t0, $t0, 24', 'sll $t1, $t1, 16', 'or $t0, $t0, $t1',
            'lbu $t1, 18($sp)', 'sll $t1, $t1, 8', 'or $t0, $t0, $t1', 'lbu $t1, 19($sp)', 'or $v0, $t0, $t1',
            'lw $ra, 28($sp)', 'jr $ra', 'addiu $sp, $sp, 32']


def elst_code():
    """aac_elst(a0 = ctx, a1 = io): replaces mov_read_elst (its first word jumps here)."""
    return ['aac_elst:',
            'addiu $sp, $sp, -48', 'sw $ra, 44($sp)', 'sw $s0, 16($sp)', 'sw $s1, 20($sp)', 'sw $s2, 24($sp)',
            'sw $s3, 28($sp)', 'sw $s4, 32($sp)', 'sw $s5, 36($sp)', 'move $s0, $a1',
            'lw $t0, 0xd90($a0)', 'addiu $t0, $t0, 0x235', 'sll $t0, $t0, 2', 'addu $t0, $a0, $t0', 'lw $s1, 4($t0)',
            'jal rd32', 'move $a0, $s0', 'srl $s2, $v0, 24',              # version
            'jal rd32', 'move $a0, $s0', 'sw $v0, 0x58($s1)',            # entry count, as stock
            'move $s3, $v0', 'sltiu $t0, $s3, 17', 'beqz $t0, ebad', 'nop',
            'eloop:', 'beqz $s3, edone', 'nop', 'addiu $s3, $s3, -1',
            'jal rd32', 'move $a0, $s0', 'move $s4, $v0',                 # duration (v1: high word)
            'beqz $s2, e32', 'nop',
            'jal rd32', 'move $a0, $s0', 'bnez $s4, ebad', 'move $s4, $v0',
            'jal rd32', 'move $a0, $s0', 'move $s5, $v0',                 # media time, high word
            'jal rd32', 'move $a0, $s0', 'b emt', 'nop',
            'e32:', 'jal rd32', 'move $a0, $s0', 'sra $s5, $v0, 31',
            'emt:', 'sw $v0, 40($sp)',
            'jal rd32', 'move $a0, $s0',                                  # media rate: not used
            'lw $t0, 40($sp)', 'li $t1, -1', 'bne $s5, $t1, efull', 'nop', 'beq $t0, $t1, eloop', 'nop',
            'efull:', 'bnez $s5, ebad', 'nop', f'lw $t1, {S_ST}($s1)', 'bnez $t1, ebad', 'nop',
            f'sw $t0, {S_MT}($s1)', f'sw $s4, {S_DUR}($s1)', 'li $t1, 1', 'b eloop', f'sw $t1, {S_ST}($s1)',
            'ebad:', 'li $t1, 2', f'sw $t1, {S_ST}($s1)',
            'edone:', 'lw $ra, 44($sp)', 'lw $s0, 16($sp)', 'lw $s1, 20($sp)', 'lw $s2, 24($sp)', 'lw $s3, 28($sp)',
            'lw $s4, 32($sp)', 'lw $s5, 36($sp)', 'move $v0, $zero', 'jr $ra', 'addiu $sp, $sp, 48']


def smpb_code():
    """after a successful sscanf of iTunSMPB (s2 = ctx; sp+0x828 priming, sp+0x820 valid count)"""
    return ['aac_smpb:', 'lw $t0, 0x828($sp)', f'sw $t0, {C_SMPB_P}($s2)', 'lw $t0, 0x820($sp)', f'sw $t0, {C_SMPB_V}($s2)',
            'li $t0, 1', f'j {SMPB_BACK:#x}', f'sw $t0, {C_SMPB_F}($s2)']


def esds_code():
    return ['aac_esds:', 'lw $t0, 0x128($s7)', f'j {ESDS_BACK:#x}', f'sw $t0, {S_BUF}($s7)']


def check(p, v, fail):
    """P in t7, V in t8, total in t6 (frames x 1024): 1024 <= P < MAX_PRIMING, 1 <= V <= total, P + V <= total"""
    return ['sltiu $t5, $t7, 1024', f'bnez $t5, {fail}', f'sltiu $t5, $t7, {MAX_PRIMING}', f'beqz $t5, {fail}', 'nop',
            f'beqz $t8, {fail}', 'sltu $t5, $t6, $t8', f'bnez $t5, {fail}', 'addu $t5, $t7, $t8',
            'sltu $t5, $t6, $t5', f'bnez $t5, {fail}', 'nop']


def tail_code():
    """mov_read_header, AAC branch (s0 = ctx; t9, a0-a3, v0 live: only t0-t8 used; v1 loaded at the end)"""
    return (['aac_tail:',
             'lw $t0, 0x6d4($s0)', 'beqz $t0, tout', 'lw $t1, 0x6d8($s0)',
             'lw $t2, 0xd90($s0)', 'sltiu $t3, $t2, 9', 'beqz $t3, tout', 'addiu $t3, $s0, 0x8dc',
             'tfind:', 'beqz $t2, tout', 'nop', 'lw $t4, 0($t3)', 'addiu $t3, $t3, 4', 'beqz $t4, tfind', 'addiu $t2, $t2, -1',
             'lw $t5, 0x128($t4)', 'bne $t5, $t0, tfind', 'nop',
             f'lw $t5, {S_BUF}($t4)', 'bne $t5, $t0, tout', 'nop',                 # not our buffer: no room
             'lw $t6, 0x6c($t4)', 'srl $t5, $t6, 22', 'bnez $t5, tout', 'sll $t6, $t6, 10',   # frames x 1024
             f'lw $t5, {C_SMPB_F}($s0)', 'beqz $t5, telst', 'nop',
             f'lw $t7, {C_SMPB_P}($s0)', f'lw $t8, {C_SMPB_V}($s0)']
            + check('t7', 't8', 'telst') + ['b twrite', 'nop',
             'telst:', f'lw $t5, {S_ST}($t4)', 'li $t2, 1', 'bne $t5, $t2, tout', 'nop',
             'lw $t2, 0x94($t4)', 'lw $t3, 0xd58($s0)', 'bne $t2, $t3, tout', 'nop',   # media time scale = sample rate
             f'lw $t7, {S_MT}($t4)', f'lw $t8, {S_DUR}($t4)',
             'lw $t3, 0x8b4($s0)', 'beq $t3, $t2, tconv', 'nop', 'beqz $t3, tout', 'nop',   # movie time scale
             # V = (dur / mv) * md + (dur % mv) * md / mv, every product checked for 32 bits
             'divu $t8, $t3', 'mflo $t5', 'mfhi $t4',
             'multu $t5, $t2', 'mfhi $t5', 'bnez $t5, tout', 'mflo $t5',
             'multu $t4, $t2', 'mfhi $t4', 'bnez $t4, tout', 'mflo $t4',
             'divu $t4, $t3', 'mflo $t4', 'addu $t8, $t5, $t4',
             'tconv:']
            + check('t7', 't8', 'tout') +
            ['twrite:', 'addu $t5, $t0, $t1', 'addiu $t5, $t5, 3', 'li $t4, -4', 'and $t5, $t5, $t4',
             f'lui $t4, {hi(MAGIC)}', f'addiu $t4, $t4, {lo(MAGIC)}', 'sw $t4, 0($t5)', 'sw $t7, 4($t5)', 'sw $t8, 8($t5)',
             'tout:', f'j {TAIL_BACK:#x}', 'lw $v1, 0xd5c($s0)'])


def unseek_code():
    """mov_seek after its gp set-up (a0 = ctx, the frame already made in the delay slot)"""
    return ['aac_unseek:', 'sw $s1, 0x2c($sp)', 'lw $t0, 0x6d4($a0)', 'beqz $t0, uout', 'lw $t1, 0x6d8($a0)',
            'addu $t0, $t0, $t1', 'addiu $t0, $t0, 3', 'li $t1, -4', 'and $t0, $t0, $t1',
            'lw $t1, 0($t0)', f'lui $t2, {hi(MAGIC)}', f'addiu $t2, $t2, {lo(MAGIC)}', 'bne $t1, $t2, uout', 'nop',
            'sw $zero, 0($t0)',
            'uout:', f'j {SEEK_BACK:#x}', 'nop']


def trim_code():
    """aac_trim(a0 = decoder, a1 = out, a2 = in) around aac_proc"""
    call = [f'lui $t9, {hi(AAC_PROC)}', f'addiu $t9, $t9, {lo(AAC_PROC)}', 'move $a0, $s0', 'move $a1, $s1',
            'jalr $t9', 'move $a2, $s2', 'move $s3, $v0']
    return (['aac_trim:',
             'addiu $sp, $sp, -40', 'sw $ra, 36($sp)', 'sw $s0, 16($sp)', 'sw $s1, 20($sp)', 'sw $s2, 24($sp)',
             'sw $s3, 28($sp)', 'move $s0, $a0', 'move $s1, $a1', 'move $s2, $a2',
             f'lw $t0, {D_INIT}($s0)', 'bnez $t0, later', 'li $t0, 1',
             f'sw $t0, {D_INIT}($s0)',
             'lw $t0, 0x6c($s0)', 'beqz $t0, again', 'lw $t1, 0x68($s0)',      # extradata, its size
             'addu $t0, $t0, $t1', 'addiu $t0, $t0, 3', 'li $t1, -4', 'and $t0, $t0, $t1',
             'lw $t1, 0($t0)', f'lui $t2, {hi(MAGIC)}', f'addiu $t2, $t2, {lo(MAGIC)}', 'bne $t1, $t2, again', 'nop',
             'lw $t1, 0x40($s0)', 'sltiu $t2, $t1, 3', 'beqz $t2, again', 'nop',   # mono or stereo only
             'lw $t1, 4($t0)', 'addiu $t1, $t1, -1024', f'sw $t1, {D_SKIP}($s0)',
             'lw $t1, 8($t0)', f'sw $t1, {D_LEFT}($s0)', 'li $t1, 1', 'b again', f'sw $t1, {D_ON}($s0)',
             'later:',                                                          # set(1) since: a seek
             'lw $t0, 0x34($s0)', 'beqz $t0, off0', 'nop', 'lw $t0, 0x10($t0)', 'bnez $t0, again', 'nop',
             'off0:', f'sw $zero, {D_ON}($s0)',
             'again:'] + call + [
             'lw $t0, 0x34($s0)', 'beqz $t0, off', 'nop', 'lw $t0, 0x10($t0)', 'beqz $t0, off', 'nop',   # nothing decoded
             f'lw $t0, {D_ON}($s0)', 'beqz $t0, done', 'lw $t1, 0x3c($s1)', 'beqz $t1, done', 'nop',
             'lw $t2, 0($s1)', 'lw $t2, 0x20($t2)', 'lw $t3, 0x38($s0)', 'mul $t4, $t2, $t3',   # k = bytes per sample
             'sll $t5, $t4, 10', 'bne $t5, $t1, off', 'li $t6, 1024',                           # not 1024 samples: off
             f'lw $t5, {D_SKIP}($s0)', 'sltu $t7, $t5, $t6', 'move $t8, $t6', 'movn $t8, $t5, $t7',   # d = min(skip, n)
             'subu $t5, $t5, $t8', f'sw $t5, {D_SKIP}($s0)', 'beqz $t8, clamp', 'subu $t6, $t6, $t8',
             'lw $a0, 0xc($s1)', 'mul $t7, $t8, $t4', 'addu $a1, $a0, $t7', 'mul $t7, $t6, $t4', 'addu $t7, $a0, $t7',
             'mv:', 'beq $a0, $t7, clamp', 'nop', 'lbu $t9, 0($a1)', 'addiu $a1, $a1, 1', 'sb $t9, 0($a0)',
             'b mv', 'addiu $a0, $a0, 1',
             'clamp:',
             f'lw $t5, {D_LEFT}($s0)', 'sltu $t7, $t5, $t6', 'movn $t6, $t5, $t7', 'subu $t5, $t5, $t6',
             f'sw $t5, {D_LEFT}($s0)', 'mul $t1, $t6, $t4', 'sw $t1, 0x3c($s1)',
             'bnez $t1, done', 'lw $t0, 0x3c($s2)', 'bnez $t0, again', 'nop', 'b done', 'nop',   # all dropped, input left
             'off:', f'sw $zero, {D_ON}($s0)',
             'done:', 'move $v0, $s3', 'lw $ra, 36($sp)', 'lw $s0, 16($sp)', 'lw $s1, 20($sp)', 'lw $s2, 24($sp)',
             'lw $s3, 28($sp)', 'jr $ra', 'addiu $sp, $sp, 40'])


def functions():
    """[(name, lines)] in cave order"""
    return [('aac_trim', trim_code()), ('aac_elst', elst_code() + rd32_code()), ('aac_tail', tail_code()),
            ('aac_smpb', smpb_code()), ('aac_esds', esds_code()), ('aac_unseek', unseek_code())]


def layout():
    at = CAVE[0]; out = {}
    for name, L in functions():
        b, labels = assemble(at, L)
        out[name] = (at, len(b)); at += len(b)
    assert at <= CAVE[1], hex(at)
    return out


def edits():
    """[(va, new bytes, expected stock disassembly or None, note)]"""
    lay = layout(); ext = {k: v[0] for k, v in lay.items()}
    E = []
    notes = {'aac_trim': 'aac_trim: around aac_proc; drop priming - 1024 at the start, stop after the valid samples; off after a seek, for SBR or more than 2 channels',
             'aac_elst': 'aac_elst (+ rd32): the edit list: one non-empty edit kept in the stream context',
             'aac_tail': "aac_tail: iTunSMPB or the edit list checked and written as 'GPLS', priming, valid after the extradata",
             'aac_smpb': 'aac_smpb: iTunSMPB priming and valid count kept in the splitter context',
             'aac_esds': 'aac_esds: the extradata buffer with the spare bytes recorded in the stream context',
             'aac_unseek': "aac_unseek: a seek clears 'GPLS'"}
    for name, L in functions():
        at = lay[name][0]
        E.append((at, assemble(at, L, ext)[0], None, notes[name]))
    j = lambda site, name: assemble(site, [f'j {lay[name][0]:#x}'])[0]
    E.append((ELST_SITE, j(ELST_SITE, 'aac_elst'), ['addiu $sp, $sp, -0x38'], 'mov_read_elst: j aac_elst (the stock body after it is dead)'))
    for va in TRAK_SITES:
        reg = 'a0' if va == TRAK_SITES[0] else 'a2'
        E.append((va, assemble(va, [f'addiu ${reg}, $zero, {ST_NEW:#x}'])[0], [f'addiu ${reg}, $zero, 0x170'],
                  'mov_read_trak: stream context 0x170 -> 0x180 bytes (edit list and buffer fields)'))
    E.append((SMPB_SITE, j(SMPB_SITE, 'aac_smpb'), ['b 0x8cfdd0'], 'mov_read_udta_string: iTunSMPB parsed: j aac_smpb (was b 0x8cfdd0)'))
    E.append((ESDS_ALLOC, assemble(ESDS_ALLOC, ['addiu $a0, $s3, 16'])[0], ['move $a0, $s3'],
              'mov_read_esds: extradata av_mallocz(len + 17): 16 spare bytes'))
    E.append((ESDS_SITE, j(ESDS_SITE, 'aac_esds'), ['b 0x8cbf60'], 'mov_read_esds: j aac_esds (was b 0x8cbf60)'))
    E.append((TAIL_SITE, j(TAIL_SITE, 'aac_tail'), ['lw $v1, 0xd5c($s0)'], 'mov_read_header, AAC: j aac_tail (was lw v1,0xd5c(s0), done there)'))
    E.append((SEEK_SITE, j(SEEK_SITE, 'aac_unseek') + assemble(SEEK_SITE + 4, ['addiu $sp, $sp, -0x50'])[0],
              ['addiu $sp, $sp, -0x50', 'sw $s1, 0x2c($sp)'], 'mov_seek: j aac_unseek; (delay) the frame as before'))
    E.append((CREATE_SITE, assemble(CREATE_SITE, [f'lui $v0, {hi(lay["aac_trim"][0])}', f'addiu $v0, $v0, {lo(lay["aac_trim"][0])}'])[0],
              ['lw $v0, -0x7720($gp)', 'addiu $v0, $v0, 0x24'], 'aac_create (decoder): proc = aac_trim instead of aac_proc'))
    E.append((CTX_SIZE_VA, struct.pack('<I', CTX_SIZE_NEW), None, 'obj_mov_splitter size 0xf28 -> 0xf38 (iTunSMPB values; zeroed at creation)'))
    E.append((DEC_SIZE_VA, struct.pack('<I', DEC_SIZE_NEW), None, 'obj_aac_decoder size 0x70 -> 0x80 (trim state; zeroed at creation)'))
    return E


def emulate(player_path, log=print):
    """aac_trim on the patched image with a model of aac_proc and FAAD's frame counter (no test files needed).

    The model behaves like aac_proc as measured in aac_check.py: one frame per call, nothing for the first frame
    after the start (FAAD's frame counter 0), 1024 samples per channel afterwards; a call without input returns
    nothing.  The real splitter and decoder run in aac_check.py."""
    from mipsemu import Machine
    m = Machine(player_path)
    lay = layout()
    for va, b, _, _ in edits():
        if CAVE[0] <= va < CAVE[1]: m.write(va, b)
    trim = lay['aac_trim'][0]

    def run(P, V, ch=2, bps=2, frames=30, per=1, magic=True, seek=None, spf=1024, dch=None, early_seek=False):
        dec = m.malloc(DEC_SIZE_NEW); h = m.malloc(0x20); m.sw(dec + 0x34, h); m.sw(dec + 0x38, bps)
        m.sw(dec + 0x40, ch if dch is None else dch)
        ext = m.malloc(32); m.write(ext, b'\x12\x10\x56'); m.sw(dec + 0x6c, ext); m.sw(dec + 0x68, 3)
        if magic: m.sw(ext + 4, MAGIC); m.sw(ext + 8, P); m.sw(ext + 12, V)
        fmt = m.malloc(0x40); m.sw(fmt + 0x20, ch)
        outb = m.malloc(0x10000); out = m.malloc(0x40); m.sw(out, fmt); m.sw(out + 0xc, outb)
        inb = m.malloc(0x100); ind = m.malloc(0x40); m.sw(ind + 0xc, inb)
        st = {'k': 0}
        def proc():
            d, o, i = m.r[4], m.r[5], m.r[6]
            m.sw(o + 0x3c, 0); m.r[2] = 0
            left = m.lw(i + 0x3c)
            if left == 0: return
            m.sw(i + 0x3c, left - 1)                       # one frame of input used
            f = m.lw(h + 0x10); m.sw(h + 0x10, f + 1)
            k = st['k']; st['k'] += 1
            if f == 0: return                              # FAAD: no output for the first frame after set(1)
            n = spf
            blk = bytearray()
            for s in range(n):
                v = (k * 1024 + s) & 0xffff                # sample s of frame k: timeline position k*1024+s
                for c in range(ch):
                    blk += (v if c == 0 else v ^ 0x5555).to_bytes(2, 'little') + bytes(bps - 2)
            m.write(outb, bytes(blk)); m.sw(o + 0x3c, len(blk))
        m.stubs[AAC_PROC] = proc
        got = []; k = 0
        if early_seek: m.call(trim, dec, out, ind); m.sw(h + 0x10, 0)     # a call without input, then set(1)
        while k < frames:
            if seek is not None and k == seek: m.sw(h + 0x10, 0)        # set(1): FAAD frame counter back to 0
            n = min(per, frames - k); m.sw(ind + 0x3c, n); k += n
            while True:
                m.call(trim, dec, out, ind)
                nb = m.lw(out + 0x3c)
                for s in range(nb // (ch * bps)):
                    got.append(m.lh(outb + s * ch * bps))
                if m.lw(ind + 0x3c) == 0 and nb == 0: break
        return got

    def stock(frames, seek=None, ch=2, spf=1024):
        out = []
        for k in range(frames):
            if k == 0 or k == seek: continue
            out += [(k * 1024 + s) & 0xffff for s in range(spf)]
        return out

    ok = True
    def want(P, V, frames):
        n = min(V, (frames - 1) * 1024 - (P - 1024))
        return [(P + j) & 0xffff for j in range(n)]
    for P, V, ch, bps, per in ((1024, 20003, 2, 2, 1), (2112, 20003, 2, 2, 1), (2112, 20003, 1, 2, 1), (1024, 30 * 1024 - 1024, 2, 2, 1),
                               (5000, 12345, 2, 2, 3), (2112, 25000, 2, 4, 1), (16383, 5000, 1, 2, 2), (1024, 1, 2, 2, 1)):
        got = run(P, V, ch, bps, per=per)
        good = got == want(P, V, 30); ok &= good
        log(f'  priming {P}, valid {V}, {ch} ch, {8 * bps}-bit, {per} frame(s) per packet: {len(got)} samples, exact: {good}')
    for kw, name in ((dict(magic=False), 'no values'), (dict(spf=2048), 'blocks of 2048 (SBR)'), (dict(dch=6, ch=2), 'six channels'),
                     (dict(early_seek=True), 'first call decodes nothing (set(1) before the first frame)')):
        got = run(2112, 20003, **kw)
        good = got == stock(30, spf=kw.get('spf', 1024)); ok &= good
        log(f'  {name}: untouched (stock output, {len(got)} samples): {good}')
    got = run(2112, 20003, seek=12)
    exp = want(2112, 20003, 30)[:11 * 1024 - 1088] + stock(30, seek=12)[11 * 1024:]
    good = got == exp; ok &= good
    log(f'  seek after 12 frames: trimmed start, stock output after the seek: {good}')
    return ok
