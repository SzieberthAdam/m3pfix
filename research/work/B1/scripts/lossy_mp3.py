"""MP3 part of the Gapless switch's lossy trimming: code and edits (imported by gen_gapless.py)."""
import struct
from masm import assemble, hi, lo

DEC_PROC = 0x91c1b0
CAVE = (0x4936c8, 0x493d34)          # drop_song_list_table: dead (no call, address or pointer; checked by gen_gapless.py)
ST_SKIP, ST_LEFT, ST_ON = 0x1258, 0x125c, 0x1260   # new decoder state (object grows 0x1258 -> 0x1268)
OBJ_SIZE_VA, OBJ_SIZE_OLD, OBJ_SIZE_NEW = 0xadac34, 0x1258, 0x1268
DECODER_DELAY = 529
TAG_OFFS = (0x24, 0x15, 0x0d)         # Xing/Info position: MPEG-1 stereo, MPEG-1 mono or MPEG-2 stereo, MPEG-2 mono


def tag_code(base):
    """mp3_tag_ok(a0 = first packet) -> v0 = 1 if a Xing/Info tag with an encoder name (LAME-style tag) is there."""
    X = struct.unpack('<I', b'Xing')[0]; N = struct.unpack('<I', b'Info')[0]
    L = [f'lui $t2, {hi(X)}', f'addiu $t2, $t2, {lo(X)}', f'lui $t4, {hi(N)}', f'addiu $t4, $t4, {lo(N)}',
         'li $t5, 3', f'addiu $t3, $a0, {TAG_OFFS[0]}',
         'next:',
         'lbu $t0, 0($t3)', 'lbu $t1, 1($t3)', 'sll $t1, $t1, 8', 'or $t0, $t0, $t1',
         'lbu $t1, 2($t3)', 'sll $t1, $t1, 16', 'or $t0, $t0, $t1',
         'lbu $t1, 3($t3)', 'sll $t1, $t1, 24', 'or $t0, $t0, $t1',
         'beq $t0, $t2, found', 'nop', 'beq $t0, $t4, found', 'nop',
         'addiu $t5, $t5, -1', 'beqz $t5, no', 'li $t1, 0x15',          # next offset: 0x24 -> 0x15 -> 0x0d
         'li $t0, 2', 'beq $t5, $t0, step', 'nop', 'li $t1, 0x0d',
         'step:', 'b next', f'addu $t3, $a0, $t1',
         'found:',
         'lbu $t0, 0x78($t3)', 'ori $t0, $t0, 0x20', 'addiu $t0, $t0, -0x61', 'jr $ra', 'sltiu $v0, $t0, 26',
         'no:', 'jr $ra', 'move $v0, $zero']
    return assemble(base, L)[0]


def main_code(base, tag_fn):
    call = [f'lui $t9, {hi(DEC_PROC)}', f'addiu $t9, $t9, {lo(DEC_PROC)}', 'move $a0, $s0', 'move $a1, $s1',
            'jalr $t9', 'move $a2, $s2', 'move $s3, $v0']
    L = ['addiu $sp, $sp, -48', 'sw $ra, 44($sp)', 'sw $s0, 16($sp)', 'sw $s1, 20($sp)', 'sw $s2, 24($sp)',
         'sw $s3, 28($sp)', 'sw $s4, 32($sp)', 'move $s0, $a0', 'move $s1, $a1', 'move $s2, $a2',
         'lw $t0, 0x38($s0)', 'lw $t0, 0($t0)',                     # mp3data.header_parsed
         'bnez $t0, parsed', 'li $t1, -1',
         # first packets of the stream (header not parsed yet): hip_decode1_headersB looks for the Xing/Info tag;
         # the tag frame is the first packet, the values arrive with the next one
         'sw $t1, 0x4c($s0)', 'sw $t1, 0x50($s0)',
         f'lw $t5, {ST_ON}($s0)', 'li $t6, 2', 'bne $t5, $t6, chk', 'lw $t1, 0x1254($s0)',
         'beqz $t1, chk', 'nop', f'sw $zero, {ST_ON}($s0)',            # codec set(1) after the tag packet: a seek
         'chk:',
         'lw $a0, 0xc($s2)', 'lw $t1, 0x2c($s2)', f'jal {tag_fn}', 'addu $a0, $a0, $t1',
         'beqz $v0, nottag', 'li $t0, 2', f'sw $t0, {ST_ON}($s0)',          # 2: tag seen, values pending;
         'sw $zero, 0x1254($s0)',                                            # the stock first-frame mute is ours now
         'nottag:'] + call + [
         'lw $t0, 0x38($s0)', 'lw $t1, 0($t0)', 'beqz $t1, done', f'lw $t5, {ST_ON}($s0)',
         f'sw $zero, {ST_ON}($s0)', 'li $t6, 2', 'bne $t5, $t6, done', 'lw $t2, 0x4c($s0)',
         'bltz $t2, restore', 'lw $t3, 0x50($s0)', 'bltz $t3, restore', 'lw $t1, 0x1c($t0)',   # nsamp
         'subu $t1, $t1, $t2', 'subu $t1, $t1, $t3', 'blez $t1, restore', f'addiu $t2, $t2, {DECODER_DELAY}',
         f'sw $t2, {ST_SKIP}($s0)', f'sw $t1, {ST_LEFT}($s0)', 'li $t0, 1',
         'b done', f'sw $t0, {ST_ON}($s0)',                          # trimming on; no muted first frame
         'restore:', 'li $t0, 1', 'b done', 'sw $t0, 0x1254($s0)',    # no usable values: stock behaviour
         'parsed:',
         'lw $t1, 0x1254($s0)', 'beqz $t1, again', 'nop', f'sw $zero, {ST_ON}($s0)',   # a seek: no trimming
         'again:'] + call + [
         f'lw $t0, {ST_ON}($s0)', 'beqz $t0, done', 'lw $t1, 0x3c($s1)', 'beqz $t1, done',
         'lw $t2, 0($s1)', 'lw $t2, 0x20($t2)', 'xori $t2, $t2, 1', 'li $t3, 2', 'li $t6, 1', 'movz $t3, $t6, $t2',
         'srlv $t4, $t1, $t3',                                     # n = new samples
         f'lw $t5, {ST_SKIP}($s0)', 'sltu $t6, $t5, $t4', 'move $t7, $t4', 'movn $t7, $t5, $t6',   # d = min(skip, n)
         'subu $t5, $t5, $t7', f'sw $t5, {ST_SKIP}($s0)', 'beqz $t7, clamp', 'subu $t4, $t4, $t7',
         'lw $a0, 0xc($s1)', 'sllv $t8, $t7, $t3', 'addu $a1, $a0, $t8', 'sllv $t8, $t4, $t3', 'addu $t8, $a0, $t8',
         'mv:', 'beq $a0, $t8, clamp', 'nop', 'lhu $t9, 0($a1)', 'addiu $a1, $a1, 2', 'sh $t9, 0($a0)',
         'b mv', 'addiu $a0, $a0, 2',
         'clamp:',
         f'lw $t5, {ST_LEFT}($s0)', 'sltu $t6, $t5, $t4', 'movn $t4, $t5, $t6', 'subu $t5, $t5, $t4',
         f'sw $t5, {ST_LEFT}($s0)', 'sllv $t1, $t4, $t3', 'sw $t1, 0x3c($s1)',
         'bnez $t1, done', 'lw $t0, 0x3c($s2)', 'bnez $t0, again', 'nop',          # all dropped, input left: on
         'done:',
         'move $v0, $s3', 'lw $ra, 44($sp)', 'lw $s0, 16($sp)', 'lw $s1, 20($sp)', 'lw $s2, 24($sp)',
         'lw $s3, 28($sp)', 'lw $s4, 32($sp)', 'jr $ra', 'addiu $sp, $sp, 48']
    return assemble(base, L)[0]


def edits():
    """[(va, new bytes, expected stock disassembly or None, note)]"""
    main_at = CAVE[0]
    tag_at = main_at + len(main_code(main_at, main_at))
    main = main_code(main_at, tag_at)
    tag = tag_code(tag_at)
    assert tag_at + len(tag) <= CAVE[1]
    E = []
    E.append((0x8ba784, assemble(0x8ba784, ['move $a2, $v1'])[0], ['addu $a2, $v0, $v1'],
              'MP3 splitter (fmt_read_header): start reading at the Xing/Info frame instead of after it, so the decoder sees the LAME tag'))
    E.append((0x91c17c, assemble(0x91c17c, [f'lui $v0, {hi(main_at)}', f'addiu $v0, $v0, {lo(main_at)}'])[0],
              ['lw $v0, -0x758c($gp)', 'addiu $v0, $v0, -0x3e50'], 'MP3 decoder (dec_create): proc = mp3_trim instead of dec_proc'))
    E.append((OBJ_SIZE_VA, struct.pack('<I', OBJ_SIZE_NEW), None, 'obj_mp3_decoder size 0x1258 -> 0x1268 (room for the trimming state, zeroed by av_create_object_by_templet)'))
    E.append((main_at, main, None, 'mp3_trim: around dec_proc; skip encoder delay + 529 at the start, cut at the true end; off after a seek'))
    E.append((tag_at, tag, None, 'mp3_tag_ok: the first packet holds a Xing/Info tag with an encoder name'))
    return E


def emulate(player_path, log=print):
    """mp3_trim and mp3_tag_ok on the patched image with a model of dec_proc (no test files needed).

    The model behaves like dec_proc as traced in lossy_check.py: the first packets go through the header path
    (no output; the second one sets header_parsed, enc_delay/enc_padding and nsamp), later calls return one frame
    each, either from the buffer (input left) or consuming the packet."""
    from mipsemu import Machine
    m = Machine(player_path)
    for va, b, _, _ in edits():
        m.write(va, b)
    main_at = CAVE[0]

    def run(frames, fs, ch, delay, pad, tag=True, seek_after=None, set_at_start=True, tagname=b'Info', enc=b'LAME'):
        nsamp = frames * fs
        dec = m.malloc(OBJ_SIZE_NEW); mp3d = m.malloc(0x28); m.sw(dec + 0x38, mp3d)
        fmt = m.malloc(0x40); m.sw(fmt + 0x20, ch)
        outb = m.malloc(0x20000); out = m.malloc(0x40); m.sw(out, fmt); m.sw(out + 0xc, outb)
        inb = m.malloc(0x1000); ind = m.malloc(0x40); m.sw(ind + 0xc, inb)
        st = {'pk': 0, 'next': 0, 'buffered': 0}
        def proc():
            d, o, i = m.r[4], m.r[5], m.r[6]
            assert d == dec and o == out and i == ind
            m.sw(o + 0x3c, 0)
            if m.lw(mp3d) == 0:                       # header path: consumes, no output
                st['pk'] += 1
                if st['pk'] == 2:
                    m.sw(mp3d, 1); m.sw(mp3d + 0x1c, nsamp)
                    if tag: m.sw(dec + 0x4c, delay); m.sw(dec + 0x50, pad)
                m.sw(i + 0x3c, 0); m.r[2] = 0; return
            if st['next'] >= frames or (st['buffered'] == 0 and m.lw(i + 0x3c) == 0):
                m.sw(i + 0x3c, 0); m.r[2] = 0; return
            if st['buffered']: st['buffered'] -= 1
            else: m.sw(i + 0x3c, 0); st['buffered'] = 1          # a consumed packet brings two frames
            k = st['next']; st['next'] += 1
            for s in range(fs):
                for c in range(ch):
                    v = (k * fs + s) & 0x7fff
                    m.sh(outb + 2 * (s * ch + c), v if c == 0 else v ^ 0x5555)
            if m.lw(dec + 0x1254): m.write(outb, bytes(2 * fs * ch)); m.sw(dec + 0x1254, 0)   # stock first-frame mute
            m.sw(o + 0x3c, 2 * fs * ch); m.r[2] = 0
        m.stubs[DEC_PROC] = proc
        if set_at_start: m.sw(dec + 0x1254, 1)
        got = []
        # packet 1: the tag frame
        pkt = bytearray(0x200); pkt[0:4] = b'\xff\xfb\x90\x64'
        off = 0x24 if ch == 2 and fs == 1152 else 0x15 if ch == 1 and fs == 1152 or ch == 2 and fs == 576 else 0x0d
        if tag: pkt[off:off + 4] = tagname; pkt[off + 0x78:off + 0x7c] = enc
        npk = 0
        if seek_after == 'early':                     # a seek between the tag packet and the next one
            m.write(inb, bytes(pkt)); m.sw(ind + 0x2c, 0); m.sw(ind + 0x3c, 0x200)
            m.call(main_at, dec, out, ind); m.sw(dec + 0x1254, 1); npk = 1; seek_after = None
        while st['next'] < frames:
            m.write(inb, bytes(pkt) if npk == 0 else bytes(0x200)); m.sw(ind + 0x2c, 0); m.sw(ind + 0x3c, 0x200)
            if seek_after is not None and npk == seek_after: m.sw(dec + 0x1254, 1)
            while True:
                m.call(main_at, dec, out, ind)
                n = m.lw(out + 0x3c)
                for s in range(n // (2 * ch)):
                    got.append(m.lh(outb + 2 * s * ch))
                if m.lw(ind + 0x3c) == 0 and n == 0: break
            npk += 1
        return got

    def expect(frames, fs, delay, pad):
        n = min(frames * fs - delay - pad, frames * fs - delay - DECODER_DELAY)   # the decoder ends where it ends
        return [(delay + DECODER_DELAY + j) & 0x7fff for j in range(n)]

    ok = True
    for frames, fs, ch, delay, pad in ((20, 1152, 2, 576, 797), (20, 1152, 1, 576, 1500), (30, 576, 2, 576, 700),
                                       (30, 576, 1, 1105, 1600), (5, 1152, 2, 0, 0), (12, 1152, 2, 2000, 2100)):
        got = run(frames, fs, ch, delay, pad)
        good = got == expect(frames, fs, delay, pad)
        ok &= good
        log(f'  {frames} frames of {fs}, {ch} ch, delay {delay}, padding {pad}: {len(got)} samples, exact: {good}')
    # no tag, a non-LAME Xing (no encoder name), and a seek: the stock output (first frame muted, nothing trimmed)
    stock = lambda frames, fs: [0] * fs + [(j) & 0x7fff for j in range(fs, frames * fs)]
    for kw, name in ((dict(tag=False), 'no tag'), (dict(enc=b'\0\0\0\0'), 'Xing without encoder name'),
                     (dict(tagname=b'Xinf'), 'no Xing/Info id')):
        got = run(20, 1152, 2, 576, 797, **kw)
        good = got == stock(20, 1152); ok &= good
        log(f'  {name}: untouched (first frame muted as in stock, all {len(got)} samples): {good}')
    got = run(20, 1152, 2, 576, 797, seek_after=6)
    exp = expect(20, 1152, 576, 797)
    good = got[:len(got)] and got[:5 * 1152 - 1105] == exp[:5 * 1152 - 1105] and len(got) > len(exp)
    ok &= bool(good)
    log(f'  seek after 6 packets: trimmed start kept, trimming off after the seek (stock end): {bool(good)}')
    got = run(20, 1152, 2, 576, 797, seek_after='early')
    good = got == stock(20, 1152); ok &= good
    log(f'  seek between the tag packet and the next: untouched (stock output): {good}')
    got = run(20, 1152, 2, -1, -1)
    good = got == stock(20, 1152); ok &= good
    log(f'  tag found but no delay/padding (hip gives -1): untouched (stock output): {good}')
    return ok
