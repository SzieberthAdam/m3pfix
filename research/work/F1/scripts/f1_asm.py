"""F1 code cave: the assembler additions and the f1_* routines (used by gen_f1.py; research/investigations/F1.md)."""
import os
import struct
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
import gen_cue_folder as g                                   # Asm, Mem, dead-code checks

CAVE = (0x4af2e0, 0x4b00d4)            # dead gapless.c group: gapless_thread, start_gapless, end_gapless
G = 0xb29a30                           # .bss page tail: +0 float slot[4], +0x10 float factor[3][2]
SLOT, TAB, G_END = G, G + 0x10, G + 0x28
KEYS = 0xa1fba8                        # album_peak, album_gain, track_peak, track_gain, 24 bytes apart (rodata)
D10 = 0xa12d28                         # double 10.0 (rodata)
UNSET = 0x447a                         # high half of 1000.0f: no value seen
PS, P_CONFIG, WO_STACK = 0xaf1424, 0xaf1130, 0xaf481c

AV_OPEN, GET_EQ_HANDLER = 0x870378, 0x4aeae8
RG_GET, RG_SET = 0x4369c4, 0x436a0c
GET_TEXT, NOTIFY, REFRESH = 0x51fad0, 0x5587c8, 0x4247bc
DRAW_TEXT_ROW, STOCK_DRAW, STOCK_CLICK = 0x62a9f4, 0x558410, 0x557fb0
PLT = dict(fopen64=0xac8570, fread=0xac8280, fseek=0xac7620, ftell=0xac7980, fclose=0xac7780, malloc=0xac7c70,
           free=0xac7450, atof=0xac7b40, pow=0xac7070, strncasecmp=0xac7ec0, strncmp=0xac81b0, strlen=0xac7800,
           memcpy=0xac77b0, calloc=0xac6fb0)
BUFSZ = 0x10000


class Asm(g.Asm):
    """g.Asm plus the integer and FPU instructions F1 needs (all of them used by the stock code too)."""
    def or_(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x25)
    def and_(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x24)
    def movn(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x0b)
    def movz(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x0a)
    def slti(self, rt, rs, imm): self.I(0xa, rs, rt, imm)
    def lh(self, rt, off, rs): self.I(0x21, rs, rt, off)
    def lwl(self, rt, off, rs): self.I(0x22, rs, rt, off)
    def lwr(self, rt, off, rs): self.I(0x26, rs, rt, off)
    def bltz(self, rs, l): self.br(1, rs, 'zero', l)
    def wsbh(self, rd, rt): self.w.append(0x1f << 26 | g.R[rt] << 16 | g.R[rd] << 11 | 2 << 6 | 0x20)
    def rotr16(self, rd, rt): self.w.append(1 << 21 | g.R[rt] << 16 | g.R[rd] << 11 | 16 << 6 | 2)
    def lwc1(self, ft, off, rs): self.w.append(0x31 << 26 | g.R[rs] << 21 | ft << 16 | off & 0xffff)
    def swc1(self, ft, off, rs): self.w.append(0x39 << 26 | g.R[rs] << 21 | ft << 16 | off & 0xffff)
    def ldc1(self, ft, off, rs): self.w.append(0x35 << 26 | g.R[rs] << 21 | ft << 16 | off & 0xffff)
    def mtc1(self, rt, fs): self.w.append(0x11 << 26 | 4 << 21 | g.R[rt] << 16 | fs << 11)
    def mfc1(self, rt, fs): self.w.append(0x11 << 26 | g.R[rt] << 16 | fs << 11)
    def fp(self, fmt, fn, fd, fs, ft=0): self.w.append(0x11 << 26 | fmt << 21 | ft << 16 | fs << 11 | fd << 6 | fn)
    def mul_s(self, d, s, t): self.fp(16, 2, d, s, t)
    def div_s(self, d, s, t): self.fp(16, 3, d, s, t)
    def mov_s(self, d, s): self.fp(16, 6, d, s)
    def trunc_w_s(self, d, s): self.fp(16, 0xd, d, s)
    def cvt_s_w(self, d, s): self.fp(20, 0x20, d, s)
    def cvt_d_s(self, d, s): self.fp(16, 0x21, d, s)
    def cvt_s_d(self, d, s): self.fp(17, 0x20, d, s)
    def c_lt_s(self, s, t): self.fp(16, 0x3c, 0, s, t); self.nop()
    def c_le_s(self, s, t): self.fp(16, 0x3e, 0, s, t); self.nop()
    def bc1f(self, l): self.fix.append((len(self.w), l, 'b')); self.w.append(0x11 << 26 | 8 << 21)
    def j_l(self, label): self.fix.append((len(self.w), label, 'j')); self.w.append(2 << 26)
    def le32(self, rt, off, rs): self.lwr(rt, off, rs); self.lwl(rt, off + 3, rs)
    def be32(self, rt, off, rs): self.le32(rt, off, rs); self.wsbh(rt, rt); self.rotr16(rt, rt)
    def call(self, name): self.jal(PLT[name])

    def text(self, label, s):
        self.L(label)
        b = s.encode() + b'\0'
        b += b'\0' * (-len(b) % 4)
        self.w += struct.unpack(f'<{len(b) // 4}I', b)

    def desync(self, r, t1, t2):
        """r = the ID3v2 syncsafe value (4 x 7 bits) of the big-endian word r; uses $at."""
        self.andi(t1, r, 0x7f)
        self.srl(t2, r, 1); self.andi(t2, t2, 0x3f80); self.or_(t1, t1, t2)
        self.srl(t2, r, 2); self.lui('at', 0x1f); self.ori('at', 'at', 0xc000); self.and_(t2, t2, 'at')
        self.or_(t1, t1, t2)
        self.srl(t2, r, 3); self.lui('at', 0xfe0); self.and_(t2, t2, 'at'); self.or_(r, t1, t2)


def gen_cave():
    """The cave: returns (bytes, labels)."""
    a = Asm(CAVE[0])
    R4 = ['s0', 's1', 's2', 's3']

    # ---- f1_apply: from deal_pcm_proc, in place of get_eq_handler; $fp = its frame -------------------------------
    a.L('f1_apply')
    a.lui('t0', g.hi(P_CONFIG)); a.lw('t0', g.lo(P_CONFIG), 't0')
    a.beqz('t0', 'ap_out'); a.lui('t1', g.hi(WO_STACK))
    a.lw('t0', 0x34, 't0')                      # 0 off, 1 album, 2 track
    a.addiu('t0', 't0', -1)
    a.sltiu('t2', 't0', 2)
    a.beqz('t2', 'ap_out'); a.lw('t1', g.lo(WO_STACK), 't1')    # the stream that is writing
    a.sltiu('t2', 't1', 3)
    a.beqz('t2', 'ap_out'); a.sll('t1', 't1', 1)
    a.addu('t0', 't0', 't1'); a.sll('t0', 't0', 2)
    a.la('t1', TAB); a.addu('t0', 't0', 't1')
    a.lw('t0', 0, 't0')
    a.beqz('t0', 'ap_out'); a.lui('t1', 0x3f80)
    a.beq('t0', 't1', 'ap_out')                 # 1.0: the samples stay as they are
    a.lw('t2', 0x58, 'fp')                      # bytes
    a.mtc1('t0', 2)
    a.lw('t1', 0x50, 'fp')                      # dst: 24-bit samples in 32-bit words
    a.srl('t2', 't2', 2); a.sll('t2', 't2', 2)
    a.addu('t2', 't1', 't2')
    a.lui('t3', 0x80); a.addiu('t3', 't3', -1)  # 8388607
    a.lui('t4', 0xff80)                         # -8388608
    a.beq('t1', 't2', 'ap_out'); a.nop()
    a.L('ap_loop')
    a.lw('t0', 0, 't1')
    a.mtc1('t0', 0)
    a.cvt_s_w(0, 0)
    a.mul_s(0, 0, 2)
    a.trunc_w_s(0, 0)
    a.mfc1('t0', 0)
    a.slt('t5', 't3', 't0'); a.movn('t0', 't3', 't5')
    a.slt('t5', 't0', 't4'); a.movn('t0', 't4', 't5')
    a.addiu('t1', 't1', 4)
    a.bne('t1', 't2', 'ap_loop')
    a.sw('t0', -4, 't1')
    a.L('ap_out')
    a.j(GET_EQ_HANDLER); a.nop()

    # ---- f1_open(url, "file", flags) -> handle --------------------------------------------------------------------
    a.L('f1_open')
    a.enter(40, R4)
    a.move('s0', 'a0')
    a.la('t0', SLOT); a.lui('t1', UNSET)
    for k in range(4): a.sw('t1', 4 * k, 't0')
    a.jal(AV_OPEN); a.nop()
    a.move('s1', 'v0')
    a.beqz('v0', 'op_ret'); a.lui('t0', 4)
    a.addu('t0', 't0', 'v0')
    a.lw('s2', 0x4b4, 't0')                     # play file index, -1 for an info-only open
    a.sltiu('t1', 's2', 3)
    a.beqz('t1', 'op_ret'); a.lui('s3', 0x3f80)
    a.lw('t2', 0, 's1')
    a.beqz('t2', 'op_one'); a.nop()
    a.lh('t3', 0x5e, 't2')                      # codec type: DSD is 0x16..0x18
    a.addiu('t3', 't3', -0x16)
    a.sltiu('t3', 't3', 3)
    a.bnez('t3', 'op_one'); a.nop()
    a.jal('f1_file'); a.move('a0', 's0')
    for flag, off, slot in ((18, 0x29c, 1), (19, 0x2a0, 3)):    # the strings the stock splitter kept
        lab = f'op_s{slot}'
        a.lw('t2', 0, 's1')
        a.lw('t0', 0x28, 't2'); a.srl('t0', 't0', flag); a.andi('t0', 't0', 1)
        a.beqz('t0', lab); a.lw('a0', off, 't2')
        a.beqz('a0', lab); a.nop()
        a.jal('f1_val'); a.addiu('a1', 'zero', slot)
        a.L(lab)
    a.jal('f1_fac'); a.addiu('a0', 'zero', 4)
    a.move('s0', 'v0')                          # album factor bits or 0
    a.jal('f1_fac'); a.addiu('a0', 'zero', 12)
    a.movz('v0', 's0', 'v0')                    # track <- album
    a.movz('v0', 's3', 'v0')                    # nothing: 1.0
    a.movz('s0', 'v0', 's0')                    # album <- track (or 1.0)
    a.b('op_store'); a.nop()
    a.L('op_one')
    a.move('s0', 's3'); a.move('v0', 's3')
    a.L('op_store')
    a.la('t0', TAB); a.sll('t1', 's2', 3); a.addu('t0', 't0', 't1')
    a.sw('s0', 0, 't0'); a.sw('v0', 4, 't0')
    a.L('op_ret')
    a.move('v0', 's1')
    a.leave(40, R4)

    # ---- f1_fac(4 * slot of a gain) -> factor as float bits, 0 = no usable gain -----------------------------------
    a.L('f1_fac')
    a.enter(32, [])
    a.la('t0', SLOT); a.addu('t0', 't0', 'a0')
    a.lwc1(0, 0, 't0')                          # gain, dB
    a.lw('t2', -4, 't0'); a.sw('t2', 16, 'sp')  # its peak
    a.lui('t1', 0x424c); a.mtc1('t1', 2)        # 51.0
    a.c_le_s(0, 2); a.bc1f('fa_no'); a.move('v0', 'zero')
    a.lui('t1', 0xc24c); a.mtc1('t1', 2)        # -51.0
    a.c_le_s(2, 0); a.bc1f('fa_no'); a.move('v0', 'zero')
    a.lui('t1', 0x41a0); a.mtc1('t1', 2)        # 20.0
    a.div_s(0, 0, 2)
    a.cvt_d_s(14, 0)
    a.lui('t0', g.hi(D10))
    a.ldc1(12, g.lo(D10), 't0')
    a.call('pow'); a.nop()                      # 10 ^ (dB / 20)
    a.cvt_s_d(0, 0)
    a.lui('t1', 0x3f80); a.mtc1('t1', 2)        # 1.0
    a.c_lt_s(2, 0); a.bc1f('fa_ok'); a.lw('t2', 16, 'sp')
    a.mtc1('t2', 4)                             # a positive gain: limit it with the peak
    a.mtc1('zero', 6)
    a.c_lt_s(6, 4); a.bc1f('fa_cap'); a.lui('t1', 0x42c8)
    a.mtc1('t1', 6)                             # a peak over 100 (also: none seen) is not a peak
    a.c_le_s(4, 6); a.bc1f('fa_cap'); a.nop()
    a.div_s(6, 2, 4)                            # 1 / peak
    a.c_lt_s(6, 0); a.bc1f('fa_cap'); a.nop()
    a.mov_s(0, 6)
    a.c_lt_s(0, 2); a.bc1f('fa_cap'); a.nop()
    a.mov_s(0, 2)                               # never below 0 dB
    a.L('fa_cap')
    a.lui('t1', 0x4348); a.mtc1('t1', 6)        # 200.0: the product stays inside 32 bits
    a.c_lt_s(6, 0); a.bc1f('fa_ok'); a.nop()
    a.mov_s(0, 6)
    a.L('fa_ok')
    a.mfc1('v0', 0)
    a.L('fa_no')
    a.leave(32, [])

    # ---- f1_val(text, slot): the first value for a slot wins ------------------------------------------------------
    a.L('f1_val')
    a.lbu('t0', 0, 'a0')
    a.addiu('t1', 'zero', 0x20)
    a.beq('t0', 't1', 'f1_val'); a.addiu('a0', 'a0', 1)
    a.sltiu('t1', 't0', 0xfe)                   # what is left of a UTF-16 byte order mark
    a.beqz('t1', 'f1_val'); a.addiu('t0', 't0', -0x2b)
    a.sltiu('t1', 't0', 15)                     # + , - . / 0..9
    a.beqz('t1', 'va_ret'); a.sll('a1', 'a1', 2)
    a.la('t0', SLOT); a.addu('t0', 't0', 'a1')
    a.lw('t1', 0, 't0'); a.lui('t2', UNSET)
    a.bne('t1', 't2', 'va_ret'); a.nop()
    a.enter(24, ['s0'])
    a.move('s0', 't0')
    a.call('atof'); a.addiu('a0', 'a0', -1)
    a.cvt_s_d(0, 0)
    a.swc1(0, 0, 's0')
    a.leave(24, ['s0'])
    a.L('va_ret')
    a.jr('ra'); a.nop()

    # ---- f1_kv(key, value) ----------------------------------------------------------------------------------------
    a.L('f1_kv')
    a.enter(40, R4)
    a.move('s0', 'a0'); a.move('s1', 'a1'); a.move('s2', 'zero')
    a.la('s3', KEYS)
    a.L('kv_next')
    a.move('a0', 's0'); a.move('a1', 's3')
    a.call('strncasecmp'); a.addiu('a2', 'zero', 21)
    a.beqz('v0', 'kv_hit'); a.addiu('s2', 's2', 1)
    a.sltiu('t0', 's2', 4)
    a.bnez('t0', 'kv_next'); a.addiu('s3', 's3', 24)
    a.b('kv_ret'); a.nop()
    a.L('kv_hit')
    a.lbu('t0', 21, 's0')                       # the key must end here: NUL or '='
    a.beqz('t0', 'kv_val'); a.addiu('t1', 'zero', 0x3d)
    a.bne('t0', 't1', 'kv_ret'); a.nop()
    a.L('kv_val')
    a.move('a0', 's1')
    a.jal('f1_val'); a.addiu('a1', 's2', -1)
    a.L('kv_ret')
    a.leave(40, R4)

    # ---- hooks in the M4A and WMA tag readers (PIC callers: they reload $gp after the call) -----------------------
    for lab, key, val, nxt in (('f1_mov', 'a0', 's3', 'strncasecmp'), ('f1_wma', 'a1', 's4', 'strncmp')):
        a.L(lab)
        a.enter(40, [])
        a.sw('a0', 16, 'sp'); a.sw('a1', 20, 'sp'); a.sw('a2', 24, 'sp')
        if key != 'a0': a.move('a0', key)
        a.jal('f1_kv'); a.move('a1', val)
        a.lw('a0', 16, 'sp'); a.lw('a1', 20, 'sp'); a.lw('a2', 24, 'sp')
        a.lw('ra', 36, 'sp')
        a.j(PLT[nxt]); a.addiu('sp', 'sp', 40)

    # ---- f1_rd(pos, len): s0 = FILE, s1 = buffer -> bytes read, NUL after them ------------------------------------
    a.L('f1_rd')
    a.enter(24, [])
    a.sw('a1', 16, 'sp')
    a.move('a1', 'a0'); a.move('a0', 's0')
    a.call('fseek'); a.move('a2', 'zero')
    a.move('a0', 's1'); a.addiu('a1', 'zero', 1); a.lw('a2', 16, 'sp')
    a.call('fread'); a.move('a3', 's0')
    a.addu('t0', 's1', 'v0'); a.sb('zero', 0, 't0')
    a.leave(24, [])

    # ---- f1_vc(p, end): a Vorbis comment block --------------------------------------------------------------------
    R5 = ['s2', 's3', 's4', 's5', 's6']
    a.L('f1_vc')
    a.enter(40, R5)
    a.move('s2', 'a0'); a.move('s3', 'a1')
    a.subu('t1', 's3', 's2')
    a.slti('t0', 't1', 8)
    a.bnez('t0', 'vc_ret'); a.addiu('t1', 't1', -8)
    a.le32('t2', 0, 's2')                       # vendor
    a.sltu('t0', 't1', 't2')
    a.bnez('t0', 'vc_ret'); a.addu('s2', 's2', 't2')
    a.le32('s4', 4, 's2')                       # count
    a.addiu('s2', 's2', 8)
    a.sltiu('t0', 's4', 1024); a.addiu('t1', 'zero', 1024); a.movz('s4', 't1', 't0')
    a.L('vc_next')
    a.beqz('s4', 'vc_ret'); a.subu('t1', 's3', 's2')
    a.slti('t0', 't1', 4)
    a.bnez('t0', 'vc_ret'); a.addiu('t1', 't1', -4)
    a.le32('t2', 0, 's2')
    a.addiu('s2', 's2', 4)
    a.sltu('t0', 't1', 't2')
    a.bnez('t0', 'vc_ret'); a.addu('s5', 's2', 't2')
    a.sltiu('t0', 't2', 23)
    a.bnez('t0', 'vc_skip'); a.addiu('s4', 's4', -1)
    a.lbu('s6', 0, 's5'); a.sb('zero', 0, 's5')
    a.move('a0', 's2')
    a.jal('f1_kv'); a.addiu('a1', 's2', 22)
    a.sb('s6', 0, 's5')
    a.L('vc_skip')
    a.b('vc_next'); a.move('s2', 's5')
    a.L('vc_ret')
    a.leave(40, R5)

    # ---- f1_txxx(n): the TXXX frame body is in the buffer s1 ------------------------------------------------------
    a.L('f1_txxx')
    a.lbu('t0', 0, 's1')                        # 0 Latin-1, 1 UTF-16 with mark, 2 UTF-16BE, 3 UTF-8
    a.addu('t1', 's1', 'a0')                    # end
    a.addiu('a0', 's1', 1)
    a.addiu('t2', 't0', -1); a.sltiu('t2', 't2', 2)
    a.beqz('t2', 'tx_go'); a.lbu('t3', 0, 'a0')
    a.addiu('t4', 'a0', 2)
    a.addiu('t5', 'zero', 0xff)
    a.beq('t3', 't5', 'tx_nar'); a.addiu('t5', 'zero', 0xfe)
    a.beq('t3', 't5', 'tx_nar'); a.addiu('t4', 'a0', 3)
    a.addu('t4', 'a0', 't0'); a.addiu('t4', 't4', -1)     # no mark: 1 -> low byte first, 2 -> high byte first
    a.L('tx_nar')
    a.move('t5', 'a0')
    a.L('tx_loop')
    a.sltu('t2', 't4', 't1')
    a.beqz('t2', 'tx_end'); a.lbu('t3', 0, 't4')
    a.sb('t3', 0, 't5')
    a.addiu('t5', 't5', 1)
    a.b('tx_loop'); a.addiu('t4', 't4', 2)
    a.L('tx_end')
    a.sb('zero', 0, 't5')
    a.L('tx_go')
    a.j_l('f1_kv'); a.addiu('a1', 'a0', 22)

    # ---- f1_file(path): reads the tags of a file itself -----------------------------------------------------------
    R8 = ['s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7']
    a.L('f1_file')
    a.enter(56, R8)
    a.la_l('a1', 'str_rb')
    a.call('fopen64'); a.nop()
    a.beqz('v0', 'fi_ret'); a.move('s0', 'v0')
    a.lui('a0', BUFSZ >> 16)
    a.call('malloc'); a.ori('a0', 'a0', 16)
    a.beqz('v0', 'fi_close'); a.move('s1', 'v0')
    a.move('s2', 'zero')                        # position
    a.addiu('s7', 'zero', 4)                    # at most 4 nested containers
    a.L('fi_disp')
    a.beqz('s7', 'fi_tail'); a.addiu('s7', 's7', -1)
    a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 12)
    a.sltiu('t0', 'v0', 12)
    a.bnez('t0', 'fi_tail'); a.lw('t0', 0, 's1')
    a.sll('t1', 't0', 8); a.li('t2', 0x33444900)          # ID3
    a.beq('t1', 't2', 'fi_id3'); a.li('t2', 0x43614c66)   # fLaC (the delay slot is only the lui of a li)
    a.beq('t0', 't2', 'fi_flac'); a.li('t2', 0x5367674f)  # OggS
    a.beq('t0', 't2', 'fi_ogg'); a.li('t2', 0x46464952)   # RIFF
    a.beq('t0', 't2', 'fi_iff'); a.move('s3', 'zero')
    a.li('t2', 0x4d524f46)                                # FORM
    a.bne('t0', 't2', 'fi_tail'); a.addiu('s3', 'zero', 1)

    a.L('fi_iff')                               # chunks; the ID3v2 tag is in 'id3 ' (or 'ID3 ')
    a.addiu('s2', 's2', 12)
    a.addiu('s5', 'zero', 64)
    a.L('if_next')
    a.beqz('s5', 'fi_tail'); a.addiu('s5', 's5', -1)
    a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 8)
    a.sltiu('t0', 'v0', 8)
    a.bnez('t0', 'fi_tail'); a.lw('t0', 0, 's1')
    a.li('t1', 0x20202020); a.or_('t0', 't0', 't1')
    a.li('t1', 0x20336469)
    a.beq('t0', 't1', 'fi_disp'); a.addiu('s2', 's2', 8)
    a.lw('t0', 4, 's1')
    a.beqz('s3', 'if_le'); a.wsbh('t1', 't0')
    a.rotr16('t0', 't1')
    a.L('if_le')
    a.bltz('t0', 'fi_tail'); a.andi('t1', 't0', 1)
    a.addu('s2', 's2', 't0'); a.addu('s2', 's2', 't1')
    a.bltz('s2', 'fi_tail'); a.nop()
    a.b('if_next'); a.nop()

    a.L('fi_id3')
    a.be32('t0', 6, 's1'); a.desync('t0', 't1', 't2')
    a.lbu('s4', 3, 's1')                        # version
    a.lbu('s6', 5, 's1')                        # flags
    a.addiu('s2', 's2', 10)
    a.addu('s3', 's2', 't0')                    # end of the tag
    a.addiu('t0', 's4', -3); a.sltiu('t0', 't0', 2)
    a.beqz('t0', 'id_end'); a.andi('t0', 's6', 0x40)
    a.beqz('t0', 'id_next'); a.addiu('s5', 'zero', 256)
    a.move('a0', 's2')                          # extended header: size + 4 bytes in v2.3, size bytes in v2.4
    a.jal('f1_rd'); a.addiu('a1', 'zero', 4)
    a.be32('t0', 0, 's1')
    a.addiu('t1', 'zero', 4)
    a.beq('s4', 't1', 'id_x4'); a.nop()
    a.b('id_x'); a.addiu('t0', 't0', 4)
    a.L('id_x4')
    a.desync('t0', 't1', 't2')
    a.L('id_x')
    a.srl('t1', 't0', 28)
    a.bnez('t1', 'id_end'); a.addu('s2', 's2', 't0')
    a.L('id_next')
    a.beqz('s5', 'id_end'); a.addiu('s5', 's5', -1)
    a.addiu('t0', 's2', 10); a.slt('t0', 's3', 't0')
    a.bnez('t0', 'id_end'); a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 10)
    a.sltiu('t0', 'v0', 10)
    a.bnez('t0', 'id_end'); a.lbu('t0', 0, 's1')
    a.beqz('t0', 'id_end'); a.addiu('s2', 's2', 10)       # padding
    a.be32('t0', 4, 's1')
    a.addiu('t1', 'zero', 4)
    a.bne('s4', 't1', 'id_size'); a.li('t1', 0x80808080)
    a.and_('t1', 't1', 't0')
    a.bnez('t1', 'id_size'); a.nop()            # v2.4 with plain sizes (a known writer bug)
    a.desync('t0', 't1', 't2')
    a.L('id_size')
    a.addu('s6', 's2', 't0')                    # next frame
    a.slt('t1', 's3', 's6')
    a.bnez('t1', 'id_end'); a.slt('t1', 's6', 's2')
    a.bnez('t1', 'id_end'); a.lw('t1', 0, 's1')
    a.li('t2', 0x58585854)                      # TXXX
    a.bne('t1', 't2', 'id_step'); a.sltiu('t1', 't0', 24)
    a.bnez('t1', 'id_step'); a.addiu('t1', 'zero', 1024)
    a.sltu('t2', 't1', 't0'); a.movn('t0', 't1', 't2')
    a.move('a0', 's2')
    a.jal('f1_rd'); a.move('a1', 't0')
    a.sltiu('t0', 'v0', 24)
    a.bnez('t0', 'id_step'); a.nop()
    a.jal('f1_txxx'); a.move('a0', 'v0')
    a.L('id_step')
    a.b('id_next'); a.move('s2', 's6')
    a.L('id_end')
    a.b('fi_disp'); a.move('s2', 's3')

    a.L('fi_flac')
    a.addiu('s2', 's2', 4)
    a.addiu('s5', 'zero', 64)
    a.L('fl_next')
    a.beqz('s5', 'fi_tail'); a.addiu('s5', 's5', -1)
    a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 4)
    a.sltiu('t0', 'v0', 4)
    a.bnez('t0', 'fi_tail'); a.lbu('s3', 0, 's1')         # last flag and type
    a.be32('t0', 0, 's1')
    a.sll('t0', 't0', 8); a.srl('t0', 't0', 8)
    a.addiu('s2', 's2', 4)
    a.andi('t1', 's3', 0x7f); a.addiu('t2', 'zero', 4)
    a.beq('t1', 't2', 'fl_vc'); a.lui('a1', BUFSZ >> 16)
    a.sltiu('t1', 's3', 0x80)
    a.bnez('t1', 'fl_next'); a.addu('s2', 's2', 't0')
    a.b('fi_tail'); a.nop()
    a.L('fl_vc')
    a.sltu('t1', 't0', 'a1'); a.movn('a1', 't0', 't1')
    a.jal('f1_rd'); a.move('a0', 's2')
    a.move('a0', 's1')
    a.jal('f1_vc'); a.addu('a1', 's1', 'v0')
    a.b('fi_tail'); a.nop()

    a.L('fi_ogg')                               # the first 64 KB without the page headers
    a.move('a0', 's2')
    a.jal('f1_rd'); a.lui('a1', BUFSZ >> 16)
    a.addu('t9', 's1', 'v0')                    # end
    a.move('t0', 's1')                          # from
    a.move('t1', 's1')                          # to
    a.L('og_page')
    a.addiu('t2', 't0', 27); a.sltu('t3', 't2', 't9')
    a.beqz('t3', 'og_done'); a.nop()
    a.le32('t3', 0, 't0'); a.li('t4', 0x5367674f)
    a.bne('t3', 't4', 'og_done'); a.lbu('t3', 26, 't0')   # segments
    a.addu('t0', 't2', 't3')                    # page body
    a.sltu('t4', 't0', 't9')
    a.beqz('t4', 'og_done'); a.move('t5', 'zero')
    a.L('og_lace')
    a.beq('t2', 't0', 'og_body'); a.lbu('t4', 0, 't2')
    a.addu('t5', 't5', 't4')
    a.b('og_lace'); a.addiu('t2', 't2', 1)
    a.L('og_body')
    a.addu('t5', 't0', 't5')                    # end of the body
    a.sltu('t4', 't9', 't5'); a.movn('t5', 't9', 't4')
    a.L('og_copy')
    a.sltu('t4', 't0', 't5')
    a.beqz('t4', 'og_page'); a.lbu('t4', 0, 't0')
    a.sb('t4', 0, 't1')
    a.addiu('t0', 't0', 1)
    a.b('og_copy'); a.addiu('t1', 't1', 1)
    a.L('og_done')
    a.subu('t2', 't1', 's1'); a.sltiu('t2', 't2', 45)
    a.bnez('t2', 'fi_tail'); a.lbu('t2', 30, 's1')        # the comment packet follows the 30-byte identification
    a.addiu('t3', 'zero', 3)
    a.bne('t2', 't3', 'fi_tail'); a.lbu('t2', 31, 's1')
    a.addiu('t3', 'zero', 0x76)
    a.bne('t2', 't3', 'fi_tail'); a.addiu('a0', 's1', 37)
    a.jal('f1_vc'); a.move('a1', 't1')

    a.L('fi_tail')                              # an APEv2 tag at the end, when no gain was found yet
    a.la('t0', SLOT); a.lui('t1', UNSET)
    a.lw('t2', 4, 't0')
    a.bne('t2', 't1', 'fi_free'); a.lw('t2', 12, 't0')
    a.bne('t2', 't1', 'fi_free'); a.move('a0', 's0')
    a.move('a1', 'zero')
    a.call('fseek'); a.addiu('a2', 'zero', 2)
    a.call('ftell'); a.move('a0', 's0')
    a.addiu('s2', 'v0', -32)
    a.addiu('s5', 'zero', 2)
    a.L('ta_try')
    a.bltz('s2', 'fi_free'); a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 32)
    a.sltiu('t0', 'v0', 32)
    a.bnez('t0', 'fi_free'); a.lw('t0', 0, 's1')
    a.lw('t1', 4, 's1')
    a.li('t2', 0x54455041)                                # APET
    a.bne('t0', 't2', 'ta_no'); a.li('t2', 0x58454741)    # AGEX
    a.beq('t1', 't2', 'ta_yes'); a.nop()
    a.L('ta_no')
    a.addiu('s5', 's5', -1)
    a.bnez('s5', 'ta_try'); a.addiu('s2', 's2', -128)     # before an ID3v1 tag
    a.b('fi_free'); a.nop()
    a.L('ta_yes')
    a.move('s3', 's2')                          # end of the items
    a.lw('t0', 12, 's1')                        # size with the footer
    a.lw('s5', 16, 's1')                        # items
    a.addiu('s2', 's2', 32); a.subu('s2', 's2', 't0')
    a.bltz('s2', 'fi_free'); a.sltiu('t1', 's5', 256)
    a.addiu('t2', 'zero', 256); a.movz('s5', 't2', 't1')
    a.L('ta_next')
    a.beqz('s5', 'fi_free'); a.addiu('s5', 's5', -1)
    a.addiu('t0', 's2', 11); a.slt('t0', 't0', 's3')
    a.beqz('t0', 'fi_free'); a.move('a0', 's2')
    a.jal('f1_rd'); a.addiu('a1', 'zero', 300)
    a.sltiu('t0', 'v0', 11)
    a.bnez('t0', 'fi_free'); a.move('s4', 'v0')
    a.call('strlen'); a.addiu('a0', 's1', 8)
    a.lw('t0', 0, 's1')                         # value size
    a.srl('t1', 't0', 28)
    a.bnez('t1', 'fi_free'); a.addiu('t1', 'v0', 9)
    a.addu('t1', 't1', 't0')                    # item size
    a.addu('s2', 's2', 't1')
    a.sltu('t2', 't1', 's4')
    a.beqz('t2', 'ta_cut'); a.addu('t1', 's1', 't1')
    a.sb('zero', 0, 't1')
    a.L('ta_cut')
    a.addiu('t2', 'zero', 21)
    a.bne('v0', 't2', 'ta_next'); a.addiu('a0', 's1', 8)
    a.jal('f1_kv'); a.addiu('a1', 's1', 30)
    a.b('ta_next'); a.nop()

    a.L('fi_free')
    a.call('free'); a.move('a0', 's1')
    a.L('fi_close')
    a.call('fclose'); a.move('a0', 's0')
    a.L('fi_ret')
    a.leave(56, R8)

    # ---- the Play settings row (index 9) --------------------------------------------------------------------------
    a.L('f1_click')                             # (view, x, y)
    a.lw('t0', 0x84, 'a0')
    a.addiu('t1', 'zero', 9)
    a.beq('t0', 't1', 'cl_own'); a.nop()
    a.j(STOCK_CLICK); a.nop()
    a.L('cl_own')
    a.enter(24, ['s0'])
    a.jal(RG_GET); a.move('s0', 'a0')
    a.addiu('a0', 'v0', 1)                      # off -> album -> track -> off
    a.sltiu('t0', 'a0', 3)
    a.jal(RG_SET); a.movz('a0', 'zero', 't0')
    a.jal(NOTIFY); a.move('a0', 's0')
    a.jal(REFRESH); a.nop()
    a.leave(24, ['s0'])

    a.L('f1_draw')                              # (dc, view, x, y)
    a.lw('t0', 0x84, 'a1')
    a.addiu('t1', 'zero', 9)
    a.bne('t0', 't1', 'dr_go'); a.lw('t0', 0x8c, 'a1')
    a.beqz('t0', 'dr_go'); a.lw('t2', 0x80, 'a1')
    a.enter(48, [])
    a.sw('a0', 24, 'sp'); a.sw('a1', 28, 'sp'); a.sw('a2', 32, 'sp'); a.sw('a3', 36, 'sp')
    a.sw('zero', 0x8c, 'a1')
    a.lw('a2', 4, 't2')                         # title font
    a.lw('t0', 8, 't2')                         # value font
    a.move('a0', 'a1')
    a.la_l('a1', 'f1_title')
    a.la_l('a3', 'f1_value')
    a.jal(DRAW_TEXT_ROW); a.sw('t0', 16, 'sp')
    a.lw('a0', 24, 'sp'); a.lw('a1', 28, 'sp'); a.lw('a2', 32, 'sp'); a.lw('a3', 36, 'sp')
    a.lw('ra', 44, 'sp'); a.addiu('sp', 'sp', 48)
    a.L('dr_go')
    a.j(STOCK_DRAW); a.nop()

    a.L('f1_title')
    a.la_l('a1', 'str_gain')
    a.L('ti_go')
    a.la_l('a0', 'str_playset')
    a.j(GET_TEXT); a.nop()
    a.L('f1_value')
    a.enter(24, [])
    a.jal(RG_GET); a.nop()
    a.lw('ra', 20, 'sp'); a.addiu('sp', 'sp', 24)
    a.la_l('a1', 'str_off')
    a.addiu('t0', 'zero', 1)
    a.bne('v0', 't0', 'vl_2'); a.addiu('t0', 'zero', 2)
    a.la_l('a1', 'str_album')
    a.L('vl_2')
    a.bne('v0', 't0', 'ti_go'); a.nop()
    a.la_l('a1', 'str_track')
    a.b('ti_go'); a.nop()

    for lab, s in (('str_rb', 'rb'), ('str_playset', 'playset'), ('str_gain', 'gain'), ('str_off', 'off'),
                   ('str_album', 'album'), ('str_track', 'track')):
        a.text(lab, s)
    return a.code(), a.lab
