"""Build the Gapless switch (B1, with its cue-sheet part B1c) for the FW1.1.1 player: research/work/B1/patch.json.

Usage: python -E -P gen_gapless.py <stock player> <out patch.json>

The patch.json lists the switch's bytes exactly as m3pfix writes them (orig = stock bytes); research/work/combined/
scripts/gen_b1c_tables.py prints them as E_GAPLESS for src/mods.c.

Cause (research/investigations/B1.md): with Gapless on, decoding() pre-opens the next file 5 s before the end but
starts it (av_ioctl 0x203, PLAY) only after the old stream has reported STOP and has been closed.  The new pipeline
then has to create its codec and fill its 2.4 MB pcm_buf before its first byte reaches the 0.9 s PCM ring, which has
meanwhile run dry; audio_alsa_loop then writes zeros to ALSA, which is the audible gap.  Besides, pcm_play_task throws
away the last (< 16 KB) chunk of every track when the ring is full at that moment ("pcm near data end").  And the swap
to a pre-opened file never runs the DAC set-up that loop() runs when the sample rate or the PCM/DSD kind changes
(set_dac_mute, open_dac_device, hardware_set_pcm_format -> es9218_init_pcm), so a gapless switch to a file of
another rate can stay silent.

The AV layer was built for overlapping streams: alsa_av_wo_create queues a second same-format stream
(av_wo_index_stack is a FIFO), alsa_av_wo_write accepts data only from the head, and the old stream's av_wo_destroy
pops it, so the queued stream continues sample-continuously in the ring.  The switch uses that:

A  decoding (0x4bb6f8, in place, over the success log of the pre-open; the rest of that block, up to 0x4bb91f, is
   dead and holds E): check the format first (E); then set the user pointer (0x202) and the notify callback (0x201)
   as before, then PLAY (0x203) the next handle at once, unless the current or the next file is DSD (codec
   0x16-0x18, set_dsd_output_format would run too late) or the current song is from an ISO image (cue part).
   The PLAY in the swap path later finds the handle playing and returns (av_task_play: state 2 -> return 0).
E  fmt_check (in A's dead tail): if the pre-opened file differs from the playing one in sample rate, channel count
   or kind (PCM or DSD), release it at once (ps->handle1 = 0); the track end then takes the normal path, which opens
   the same next song with the full DAC set-up.  Same-format files go on to A.
B  pcm_play_task (0x8a7508): a short write at EOS no longer ends the stream and drops the rest;
   it is retried like any other short write, and the stream ends through the empty-buffer path.
C  alsa_av_wo_create (0x8a1418 -> cave): before closing and reopening ALSA for a new sample rate or
   channel count, wait (10 ms steps, at most 3 s, only while the PCM is open) until the ring has
   played out, so the old track's last second is not discarded with the ring.
D  eight call sites that release the current handle while the pre-started next one would live on
   (next/prev, new song, sleep, stop-short, output device change): jal release_cur_and_next, which
   releases ps->handle1 first (and clears it), then the current handle; otherwise the queued next
   stream would become the head and be heard for a moment.
Cue part (research/work/B1c/scripts/gen_cue_gapless.py, imported): two words of A, cue_play_next in the cave, and
   the "reopen the file" call site.
Lossy part: MP3 (lossy_mp3.py, LOSSY) and AAC in M4A/MP4 (lossy_aac.py, AAC) lose the encoder delay and padding;
   their rows are separate and listed with the 'lossy:' and 'aac:' notes.

Code caves: the dead get_ss_power_supply + get_ss_usb_charge (0x56dfb0-0x56e09f; no jal/j/b, no lui/addiu address,
no stored pointer; checked below): 0x56dfb0-0x56e047 (C and D) and 0x56e048-0x56e087 (cue part); and A's own dead
tail 0x4bb78c-0x4bb91f (E).
"""
import hashlib, json, os, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, a2=6, a3=7, t0=8, s1=17, s3=19, t9=25, gp=28, sp=29, fp=30, ra=31)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'B1c', 'scripts'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_cue_gapless as cue  # noqa: E402
import lossy_mp3  # noqa: E402
import lossy_aac  # noqa: E402
LOSSY = True                 # the MP3 trimming (lossy_mp3.py); False leaves it out of the switch
AAC = True                   # the AAC/M4A trimming (lossy_aac.py); False leaves it out of the switch

AV_IOCTL = 0x418d20          # .pic.av_ioctl stub (non-PIC callers use jal, as decoding does)
RELEASE = 0x4ab7f0           # release_decoder_handler
NOTIFY = 0x4bf89c            # player_notify_proc
AV_DELAY = 0x89ec48          # av_delay (PIC; GOT slot -0x7ce0($gp))
PS = 0xaf1424                # global `ps`
A_SITE, A_LIMIT, A_OUT = 0x4bb6f8, 0x4bb920, 0x4bbc94
B_SITE, B_TARGET = 0x8a7508, 0x8a7610
C_SITE, C_BACK = 0x8a1418, 0x8a1420
CAVE_LO, CAVE_HI = 0x56dfb0, 0x56e0a0
CAVE_C = CAVE_LO
D_SITES = [0x4b20d8, 0x4bd188, 0x4bd278, 0x4bf65c, 0x4c88a0, 0x4c7094, 0x4b7f68, 0x4bd3e4]
WAIT_STEPS = 300             # x av_delay(10) = 3 s at most
LOADED = []                  # file ranges of the PT_LOAD segments


def le(w): return w.to_bytes(4, 'little')
def I(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def Rt(rs, rt, rd, f, sa=0): return R[rs] << 21 | R[rt] << 16 | R[rd] << 11 | sa << 6 | f
def J(op, t): return op << 26 | (t >> 2) & 0x03ffffff
def move(d, s): return Rt(s, 'zero', d, 0x21)
NOP = 0


class Asm:
    """Tiny assembler: words with optional branch fix-ups to labels."""
    def __init__(self, base):
        self.base, self.w, self.lab, self.fix = base, [], {}, []
    def here(self, name): self.lab[name] = self.base + 4 * len(self.w)
    def emit(self, w): self.w.append(w)
    def br(self, op, rs, rt, label):
        self.fix.append((len(self.w), label)); self.w.append(I(op, rs, rt, 0))
    def code(self):
        for k, label in self.fix:
            tgt = self.lab[label] if isinstance(label, str) else label
            off = (tgt - (self.base + 4 * k + 4)) >> 2
            assert -0x8000 <= off < 0x8000
            self.w[k] |= off & 0xffff
        return b''.join(le(x) for x in self.w)


def gen_a():
    a = Asm(A_SITE)
    a.br(4, 'zero', 'zero', 'fmt')             # b fmt_check (E) first
    a.emit(I(0x23, 'fp', 'v0', 0x54))          # (delay) lw v0,0x54(fp)  ps
    a.here('same')                             # fmt_check comes back here with v0 = ps, a0 = next handle
    a.emit(move('a2', 'v0'))                   # arg = ps
    a.emit(Rt('zero', 'v0', 'a3', 3, 31))      # sra a3,v0,31
    a.emit(J(3, AV_IOCTL))                     # av_ioctl(next, 0x202, ps)
    a.emit(I(0x09, 'zero', 'a1', 0x202))
    a.emit(I(0x23, 'fp', 'v0', 0x54))
    a.emit(I(0x23, 'v0', 'a0', 4))
    a.emit(I(0x0f, 'zero', 'a2', (NOTIFY + 0x8000) >> 16))
    a.emit(I(0x09, 'a2', 'a2', NOTIFY & 0xffff))
    a.emit(move('a3', 'zero'))
    a.emit(J(3, AV_IOCTL))                     # av_ioctl(next, 0x201, player_notify_proc)
    a.emit(I(0x09, 'zero', 'a1', 0x201))
    a.emit(I(0x23, 'fp', 'v0', 0x54))          # ps
    a.emit(I(0x21, 'v0', 'v1', 0x5a))          # lh v1,0x5a(v0)        current codec type
    a.emit(I(0x09, 'v1', 'v1', -0x16))
    a.emit(I(0x0b, 'v1', 'v1', 3))             # sltiu: DSD 0x16..0x18
    a.br(5, 'v1', 'zero', 'out')               # bnez v1,out
    a.emit(I(0x23, 'v0', 'v1', 0x750))         # (delay) lw v1,0x750(v0)  current list entry
    a.emit(I(0x23, 'v1', 'a0', 4))             # cue start flag
    a.emit(I(0x23, 'v1', 'v1', 8))             # cue end flag
    a.emit(Rt('v1', 'a0', 'v1', 0x25))         # or v1,v1,a0
    a.br(5, 'v1', 'zero', 'out')               # bnez v1,out          cue entry
    a.emit(I(0x23, 'v0', 'a0', 4))             # (delay) lw a0,4(v0)  next handle
    a.emit(I(0x23, 'a0', 'v1', 0))             # lw v1,0(a0)          its media object
    a.br(4, 'v1', 'zero', 'out')               # beqz v1,out
    a.emit(NOP)
    a.emit(I(0x21, 'v1', 'v1', 0x5e))          # lh v1,0x5e(v1)       next codec type (= info+0x3a)
    a.emit(I(0x09, 'v1', 'v1', -0x16))
    a.emit(I(0x0b, 'v1', 'v1', 3))
    a.br(5, 'v1', 'zero', 'out')               # bnez v1,out          next is DSD
    a.emit(move('a2', 'zero'))                 # (delay)
    a.emit(move('a3', 'zero'))
    a.emit(J(3, AV_IOCTL))                     # av_ioctl(next, 0x203, 0)  PLAY
    a.emit(I(0x09, 'zero', 'a1', 0x203))
    a.here('out')
    a.br(4, 'zero', 'zero', A_OUT)             # b 0x4bbc94 (end of the pre-open block, as before)
    a.emit(NOP)
    # E fmt_check, in the dead rest of the old log block (v0 = ps)
    a.here('fmt')
    a.emit(I(0x23, 'v0', 'a0', 4))             # lw a0,4(v0)           next handle (not 0: checked before A)
    a.emit(I(0x23, 'a0', 'v1', 0))             # lw v1,0(a0)           its media object (info = object + 0x24)
    a.br(4, 'v1', 'zero', 'keep')              # none: no data to compare, go on as before
    a.emit(NOP)
    a.emit(I(0x23, 'v0', 'a1', 0x48))          # current sample rate   (ps+0x20 info, +0x28 dwSampleRate)
    a.emit(I(0x23, 'v1', 'a2', 0x4c))          # next sample rate      (object+0x24 info, +0x28)
    a.br(5, 'a1', 'a2', 'drop')
    a.emit(I(0x24, 'v0', 'a1', 0x4d))          # (delay) lbu: current channels (info +0x2d bChannels)
    a.emit(I(0x24, 'v1', 'a2', 0x51))          # lbu: next channels
    a.br(5, 'a1', 'a2', 'drop')
    a.emit(I(0x21, 'v0', 'a1', 0x5a))          # (delay) lh: current codec type (info +0x3a nMediaType)
    a.emit(I(0x09, 'a1', 'a1', -0x16))
    a.emit(I(0x0b, 'a1', 'a1', 3))             # current is DSD (0x16..0x18)
    a.emit(I(0x21, 'v1', 'a2', 0x5e))          # lh: next codec type
    a.emit(I(0x09, 'a2', 'a2', -0x16))
    a.emit(I(0x0b, 'a2', 'a2', 3))             # next is DSD
    a.br(5, 'a1', 'a2', 'drop')
    a.emit(NOP)
    a.here('keep')
    a.br(4, 'zero', 'zero', 'same')            # same format: on to the 0x202/0x201 calls
    a.emit(I(0x23, 'v0', 'a0', 4))             # (delay) lw a0,4(v0)   next handle
    a.here('drop')
    a.emit(J(3, RELEASE))                      # release_decoder_handler(next), not started yet
    a.emit(I(0x2b, 'v0', 'zero', 4))           # (delay) ps->handle1 = 0: the track end takes the normal path
    a.br(4, 'zero', 'zero', A_OUT)             # b 0x4bbc94
    a.emit(NOP)
    return a.code()


def gen_b():
    off = (B_TARGET - (B_SITE + 4)) >> 2
    return le(I(4, 'zero', 'zero', off))       # b 0x8a7610 (was beqz v0(is_eos),0x8a7610)


def gen_c_site():
    return le(J(2, CAVE_C)) + le(I(0x2b, 'sp', 'a2', 0x18))   # j ring_wait ; (delay) sw a2,0x18(sp)


def gen_cave():
    a = Asm(CAVE_C)
    # ring_wait: s1 = audio_alsa_iis, s3 = new channel count, rate saved at 0x18(sp), gp valid
    a.emit(I(0x09, 'zero', 'v0', WAIT_STEPS))
    a.emit(I(0x2b, 'sp', 'v0', 0x1c))
    a.here('loop')
    a.emit(I(0x23, 's1', 'v0', 0))             # pcm handle
    a.br(4, 'v0', 'zero', 'done')              # not open: nothing drains the ring
    a.emit(I(0x23, 's1', 'v1', 0x78))          # (delay) write index
    a.emit(I(0x23, 's1', 'v0', 0x74))          # read index
    a.br(4, 'v0', 'v1', 'done')                # ring empty
    a.emit(I(0x23, 'sp', 'v0', 0x1c))          # (delay) steps left
    a.br(4, 'v0', 'zero', 'done')              # 3 s are up
    a.emit(I(0x09, 'v0', 'v0', -1))            # (delay)
    a.emit(I(0x2b, 'sp', 'v0', 0x1c))
    a.emit(I(0x23, 'gp', 't9', -0x7ce0))       # lw t9,%got(av_delay)(gp)
    a.emit(Rt('t9', 'zero', 'ra', 9))          # jalr t9
    a.emit(I(0x09, 'zero', 'a0', 10))          # (delay) 10 ms
    a.emit(I(0x23, 'sp', 'gp', 0x10))          # lw gp,0x10(sp)
    a.br(4, 'zero', 'zero', 'loop')
    a.emit(NOP)
    a.here('done')
    a.emit(I(0x23, 'sp', 'a2', 0x18))          # rate
    a.emit(I(0x09, 'zero', 'v0', 2))           # command 2 (close), as the stock path
    a.emit(I(0x2b, 's1', 's3', 0x48))          # the two stores the jump replaced
    a.emit(J(2, C_BACK))
    a.emit(I(0x2b, 's1', 'a2', 0x4c))          # (delay)
    ring = a.code()
    rel_at = CAVE_C + len(ring)
    a = Asm(rel_at)
    # release_cur_and_next(a0 = current handle)
    a.emit(I(0x09, 'sp', 'sp', -24))
    a.emit(I(0x2b, 'sp', 'ra', 20))
    a.emit(I(0x2b, 'sp', 'a0', 16))
    a.emit(I(0x0f, 'zero', 'v0', (PS + 0x8000) >> 16))
    a.emit(I(0x23, 'v0', 'v0', PS & 0xffff))   # ps
    a.emit(I(0x23, 'v0', 'a0', 4))             # next handle
    a.br(4, 'a0', 'zero', 'cur')
    a.emit(NOP)
    a.emit(J(3, RELEASE))                      # release_decoder_handler(next)
    a.emit(I(0x2b, 'v0', 'zero', 4))           # (delay) ps->handle1 = 0
    a.here('cur')
    a.emit(I(0x23, 'sp', 'a0', 16))
    a.emit(J(3, RELEASE))                      # release_decoder_handler(current)
    a.emit(NOP)
    a.emit(I(0x23, 'sp', 'ra', 20))
    a.emit(Rt('ra', 'zero', 'zero', 8))        # jr ra
    a.emit(I(0x09, 'sp', 'sp', 24))
    return ring, rel_at, a.code()


# ---------------------------------------------------------------- emulation

class Mips:
    def __init__(self, code_at):
        self.code = code_at                      # {base: bytes}
        self.r = [0] * 32; self.w = {}; self.h = {}; self.b = {}; self.calls = []
        self.stubs = {}
    def fetch(self, pc):
        for b, c in self.code.items():
            if b <= pc < b + len(c):
                return int.from_bytes(c[pc - b:pc - b + 4], 'little')
        raise KeyError(hex(pc))
    def run(self, pc, stop, limit=100000):
        r = self.r; npc = pc + 4
        u = lambda x: x & 0xffffffff
        for _ in range(limit):
            r[0] = 0
            if pc in stop:
                return pc
            if pc in self.stubs:
                self.stubs[pc](self); pc, npc = r[31], r[31] + 4; continue
            w = self.fetch(pc)
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if w == 0: pass
            elif op == 0 and f == 0x21: r[rd] = u(r[rs] + r[rt])
            elif op == 0 and f == 0x25: r[rd] = r[rs] | r[rt]
            elif op == 0 and f == 0x03: r[rd] = u((r[rt] - (1 << 32) if r[rt] >> 31 else r[rt]) >> sa)
            elif op == 0 and f == 0x08: nxt = r[rs]
            elif op == 0 and f == 0x09: tgt = r[rs]; r[rd] = pc + 8; nxt = tgt
            elif op == 0x09: r[rt] = u(r[rs] + simm)
            elif op == 0x0b: r[rt] = int(r[rs] < u(simm))
            elif op == 0x0f: r[rt] = imm << 16
            elif op == 0x23: r[rt] = self.w.get(u(r[rs] + simm), 0)
            elif op == 0x21:
                v = self.h.get(u(r[rs] + simm), 0); r[rt] = u(v - 0x10000 if v & 0x8000 else v)
            elif op == 0x24: r[rt] = self.b.get(u(r[rs] + simm), 0)
            elif op == 0x2b: self.w[u(r[rs] + simm)] = r[rt]
            elif op in (4, 5):
                if (r[rs] == r[rt]) == (op == 4): nxt = u(npc + (simm << 2))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


def emulate_a(code_a, cur_codec, next_codec, cue4=0, cue8=0, obj=True, cur_rate=44100, nx_rate=44100, cur_ch=2, nx_ch=2):
    """Edit A without the cue part: 'play', 'none' (0x202/0x201 only) or 'skip' (next released, no ioctl)."""
    m = Mips({A_SITE: code_a})
    FP, P, H1, OBJ, ENT = 0x7fff0000, 0x00c10000, 0x00c20000, 0x00c30000, 0x00c40000
    m.r[30], m.r[29] = FP, FP
    m.w[FP + 0x54] = P; m.w[P + 4] = H1; m.w[P + 0x750] = ENT
    m.h[P + 0x5a] = cur_codec; m.w[ENT + 4] = cue4; m.w[ENT + 8] = cue8
    m.w[P + 0x48] = cur_rate; m.b[P + 0x4d] = cur_ch
    m.w[H1] = OBJ if obj else 0; m.h[OBJ + 0x5e] = next_codec
    m.w[OBJ + 0x4c] = nx_rate; m.b[OBJ + 0x51] = nx_ch
    m.stubs[AV_IOCTL] = lambda s: s.calls.append((s.r[4], s.r[5], s.r[6], s.r[7]))
    m.stubs[RELEASE] = lambda s: s.calls.append(('release', s.r[4], s.w[P + 4]))
    assert m.run(A_SITE, {A_OUT}) == A_OUT and m.r[30] == FP and m.r[29] == FP
    if m.calls == [('release', H1, 0)]:
        assert m.w[P + 4] == 0
        return 'skip'
    base = [(H1, 0x202, P, 0), (H1, 0x201, NOTIFY, 0)]
    assert m.calls[:2] == base, m.calls
    assert m.calls[2:] in ([], [(H1, 0x203, 0, 0)]), m.calls
    assert m.w[P + 4] == H1
    return 'play' if len(m.calls) == 3 else 'none'


def emulate_c(site, ring, drains_after, pcm_open=True):
    m = Mips({C_SITE: site, CAVE_C: ring})
    SP, IIS, GP = 0x7ffe0000, 0x00d00000, 0x00af7180
    m.r[29], m.r[17], m.r[19], m.r[6], m.r[28] = SP, IIS, 2, 44100, GP
    m.w[SP + 0x10] = GP; m.w[GP - 0x7ce0] = AV_DELAY
    m.w[IIS] = 0x1234 if pcm_open else 0; m.w[IIS + 0x74] = 0x100; m.w[IIS + 0x78] = 0x8000
    def delay(s):
        assert s.r[4] == 10 and s.r[25] == AV_DELAY
        s.calls.append(10); s.r[28] = 0xbad; s.r[6] = 0xbad       # callee clobbers gp and a2
        if len(s.calls) == drains_after: s.w[IIS + 0x74] = s.w[IIS + 0x78]
    m.stubs[AV_DELAY] = delay
    assert m.run(C_SITE, {C_BACK}) == C_BACK
    assert m.r[2] == 2 and m.r[6] == 44100 and m.r[28] == GP and m.r[29] == SP
    assert m.w[IIS + 0x48] == 2 and m.w[IIS + 0x4c] == 44100 and m.w[SP + 0x18] == 44100
    return len(m.calls)


def emulate_d(rel_at, rel, has_next):
    m = Mips({rel_at: rel})
    SP, P, H0, H1, RET = 0x7ffd0000, 0x00c10000, 0x00c50000, 0x00c60000, 0x00dead00
    m.r[29], m.r[31], m.r[4] = SP, RET, H0
    m.w[PS] = P; m.w[P] = H0; m.w[P + 4] = H1 if has_next else 0
    m.stubs[RELEASE] = lambda s: s.calls.append((s.r[4], s.w[P + 4]))
    assert m.run(rel_at, {RET}) == RET and m.r[29] == SP
    assert m.w[P + 4] == 0
    return m.calls


# ---------------------------------------------------------------- static safety checks

def text_instrs(elf):
    t = elf.get_section_by_name('.text'); tb = t.data(); ta = t['sh_addr']
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
    return list(md.disasm(tb, ta))


def check_no_refs(img, ins, lo, hi, what, allow=()):
    """No branch/jump into [lo,hi) from outside, no lui+addiu/ori address, no stored pointer (except the file offsets
    in allow, words that are instructions whose encoding only looks like an address)."""
    bad = []
    last_lui = {}
    for x in ins:
        if lo <= x.address < hi:
            continue
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
            if lo <= int(ops[-1], 16) < hi: bad.append(f'{x.address:#x} {x.mnemonic} {x.op_str}')
        if x.mnemonic == 'lui':
            last_lui[ops[0]] = (int(ops[1], 0) << 16, x.address)
        elif x.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last_lui:
            base, at = last_lui[ops[1]]
            v = int(ops[2], 0)
            addr = (base | v) if x.mnemonic == 'ori' else (base + v) & 0xffffffff
            if lo <= addr < hi and x.address - at < 64: bad.append(f'{x.address:#x} address {addr:#x}')
    # loaded segments only (.symtab and .pdr name every function but are not in memory)
    for seg_lo, seg_hi in LOADED:
        for k in range(seg_lo, seg_hi - 3, 4):
            v = int.from_bytes(img[k:k + 4], 'little')
            if lo <= v < hi and v % 4 == 0 and not (lo - BASE <= k < hi - BASE): bad.append(f'pointer at file {k:#x}')
    bad = [b for b in bad if b not in [f'pointer at file {k:#x}' for k in allow]]
    assert not bad, (what, bad)
    print(f'{what}: no branch, address or pointer into {lo:#x}-{hi:#x}' + (f' (words at {", ".join(hex(k) for k in allow)} are instructions)' if allow else ''))


def mods_arrays(path):
    """{array name: [(file offset, orig bytes, new bytes)]} of every `static const ModEdit E_*[]` in src/mods.c."""
    src = open(path, encoding='utf-8').read()
    out = {}
    for m in re.finditer(r'static const ModEdit (E_\w+)\[\] = \{(.*?)\n\};', src, re.S):
        rows = []
        for e in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),\s*"((?:\\x[0-9a-f]{2})*)",\s*"((?:\\x[0-9a-f]{2})*)"\}', m.group(2)):
            o, n = bytes.fromhex(e.group(3).replace('\\x', '')), bytes.fromhex(e.group(4).replace('\\x', ''))
            assert len(o) == len(n) == int(e.group(2)), (m.group(1), e.group(1))
            rows.append((int(e.group(1), 16), o, n))
        assert len(rows) == m.group(2).count('{0x'), m.group(1)
        out[m.group(1)] = rows
    return out


def apply_rows(img, rows):
    img = bytearray(img)
    for off, o, n in rows:
        assert img[off:off + len(o)] == o, hex(off)
        img[off:off + len(n)] = n
    return img


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    assert hashlib.md5(img).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    ins = text_instrs(elf)
    LOADED.extend((p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD')

    code_a, code_b, c_site = gen_a(), gen_b(), gen_c_site()
    ring, rel_at, rel = gen_cave()
    cave = ring + rel
    assert A_SITE + len(code_a) <= A_LIMIT and CAVE_LO + len(cave) <= cue.CAVE_LO

    # stock expectations at every site
    s = lambda va, n: img[va - BASE:va - BASE + n]
    assert dis(s(0x4bb6e8, 16), 0x4bb6e8) == ['lw $v0, 0x54($fp)', 'lw $v0, 4($v0)', 'beqz $v0, 0x4bb920', 'nop']   # open failed: A skipped
    assert dis(s(0x4bb914, 12), 0x4bb914)[:2] == ['nop', 'b 0x4bbc94']
    assert dis(s(B_SITE - 4, 12), B_SITE - 4) == ['lh $v0, 0x1a8($v0)', 'beqz $v0, 0x8a7610', 'nop']
    assert dis(s(C_SITE, 12), C_SITE) == ['sw $s3, 0x48($s1)', 'sw $a2, 0x4c($s1)', 'sw $v0, 0x60($s1)']
    for va in D_SITES:
        d = dis(s(va - 8, 20), va - 8)
        assert d[0] == 'lw $v0, ($v0)' and d[1] == 'move $a0, $v0' and d[2] == 'jal 0x4ab7f0' and d[3] == 'nop', (hex(va), d)
        assert not re.search(r'\$v0', d[4].split(',', 1)[1] if ',' in d[4] else '') or d[4].startswith(('lui $v0', 'lw $v0', 'jal')), (hex(va), d)
    # the fields E compares: av_get_info copies 0x69c bytes from (*hav)+0x24 into the info at ps+0x20
    assert dis(s(0x872b88, 0x14), 0x872b88) == ['lw $v0, 0x18($fp)', 'lw $v0, ($v0)', 'addiu $v0, $v0, 0x24', 'addiu $a2, $zero, 0x69c', 'move $a1, $v0']
    assert dis(s(0x4bc0f4, 0x18), 0x4bc0f4)[3:5] == ['addiu $v0, $v0, 0x20', 'move $a0, $v1']   # swap: av_get_info(handle0, ps+0x20)
    assert dis(s(0x4b8740, 4), 0x4b8740) == ['lw $v1, 0x48($v0)']                                 # loop: ps+0x48 is the rate it compares
    print('stock bytes at every site as expected')

    # dead code and branch-target checks
    check_no_refs(img, ins, CAVE_LO, cue.CAVE_HI, 'cave get_ss_power_supply+get_ss_usb_charge')
    check_no_refs(img, ins, A_SITE, A_LIMIT, 'decoding pre-open log block (rewritten + now dead)')
    check_no_refs(img, ins, B_SITE + 8, B_TARGET, 'pcm_play_task early-EOS block (now dead)')
    check_no_refs(img, ins, C_SITE + 4, C_SITE + 8, 'alsa_av_wo_create delay slot word')

    # emulation of A (without the cue words), C and D
    FLAC, MP3, M4A, DSF, DFF, ISO = 0x0b, 0x01, 0x0e, 0x16, 0x17, 0x18
    t = lambda cur=FLAC, nxt=FLAC, **kw: emulate_a(code_a, cur, nxt, **kw)
    assert t() == 'play' and t(MP3, 0x19) == 'play' and t(0x15, FLAC) == 'play' and t(M4A, MP3) == 'play'
    assert t(MP3, MP3, cur_rate=48000, nx_rate=48000, cur_ch=1, nx_ch=1) == 'play'
    for cur, nxt, kw in ((ISO, ISO, {}), (DSF, DSF, {}), (DFF, DSF, {}), (FLAC, FLAC, {'cue4': 1}), (FLAC, FLAC, {'cue8': 1}),
                         (FLAC, FLAC, {'obj': False}), (FLAC, FLAC, {'obj': False, 'nx_rate': 96000})):
        assert t(cur, nxt, **kw) == 'none', (cur, nxt, kw)
    for cur, nxt, kw in ((M4A, MP3, {'cur_rate': 96000}), (FLAC, FLAC, {'nx_rate': 48000}), (MP3, FLAC, {'cur_rate': 88200, 'nx_rate': 44100}),
                         (FLAC, FLAC, {'nx_ch': 1}), (MP3, MP3, {'cur_ch': 1}), (MP3, MP3, {'nx_rate': 0}),
                         (DSF, FLAC, {}), (FLAC, DSF, {}), (FLAC, DFF, {}), (FLAC, ISO, {}), (DSF, DSF, {'nx_rate': 5644800}),
                         (FLAC, FLAC, {'cue4': 1, 'nx_rate': 96000})):
        assert t(cur, nxt, **kw) == 'skip', (cur, nxt, kw)
    print('A emulation OK: same rate, channels and kind -> 0x202, 0x201, PLAY (none for DSD, ISO, cue, no object); '
          'a different rate, channel count or PCM/DSD kind (or an unknown rate 0) -> next handle released, ps->handle1 = 0, no ioctl')
    assert emulate_c(c_site, ring, 0) == WAIT_STEPS            # never drains: bounded
    assert emulate_c(c_site, ring, 5) == 5
    assert emulate_c(c_site, ring, 1) == 1
    assert emulate_c(c_site, ring, 0, pcm_open=False) == 0
    m = Mips({C_SITE: c_site, CAVE_C: ring}); m.r[29] = 0x7ffe0000; m.r[17] = 0xd00000; m.r[6] = 48000
    m.w[0xd00000] = 1; m.w[0xd00074] = m.w[0xd00078] = 0x40; m.w[0x7ffe0010] = 0
    assert m.run(C_SITE, {C_BACK}) == C_BACK and not m.calls and m.r[2] == 2 and m.w[0xd0004c] == 48000
    print(f'C emulation OK: empty ring -> no wait; drains -> waits until empty; never -> {WAIT_STEPS} x 10 ms; PCM closed -> no wait')
    assert emulate_d(rel_at, rel, True) == [(0x00c60000, 0), (0x00c50000, 0)]
    assert emulate_d(rel_at, rel, False) == [(0x00c50000, 0)]
    print('D emulation OK: next handle released (and cleared) before the current one; none -> current only')
    assert dis(code_b, B_SITE) == ['b 0x8a7610']

    # edits A-D on the stock image
    edits, base = [], bytearray(img)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': img[off:off + len(b)].hex(), 'new': b.hex(), 'note': note})
        base[off:off + len(b)] = b
    add(A_SITE, code_a, 'decoding pre-open: fmt_check first (another rate, channel count or PCM/DSD kind: release the next handle, '
        'normal path at the track end); then 0x202/0x201 as before and PLAY (0x203) the next handle at once unless DSD or '
        'ISO; cue entries via cue_play_next (over the success log and its dead rest)')
    add(B_SITE, code_b, 'pcm_play_task: short write at EOS is retried (b 0x8a7610), the last < 16 KB is no longer dropped')
    add(C_SITE, c_site, 'alsa_av_wo_create, format change: j ring_wait; (delay) sw a2,0x18(sp)')
    add(CAVE_C, ring, f'ring_wait in dead get_ss_power_supply: wait until the PCM ring is empty (<= {WAIT_STEPS} x 10 ms) before close/reopen')
    add(rel_at, rel, 'release_cur_and_next in dead get_ss_power_supply/get_ss_usb_charge: release ps->handle1 first, then the current handle')
    for va in D_SITES:
        add(va, le(J(3, rel_at)), 'jal release_cur_and_next (was jal release_decoder_handler on ps->handle0)')

    # the cue part on top; its two words inside A are merged into A, as m3pfix writes them
    a_hi = A_SITE + len(code_a)
    cue_edits, full = cue.build(img, bytes(base), a_hi, ins)
    for e in edits:
        o = int(e['file_offset'], 16); e['new'] = full[o:o + len(e['new']) // 2].hex()
    for e in cue_edits:
        if e['orig_is'] == 'A':
            o = int(e['file_offset'], 16)
            assert any(int(x['file_offset'], 16) <= o < int(x['file_offset'], 16) + len(x['new']) // 2 for x in edits if x['va'] == hex(A_SITE))
        else:
            edits.append({k: e[k] for k in ('va', 'file_offset', 'orig', 'new', 'note')})
            edits[-1]['note'] = 'cue part: ' + edits[-1]['note']
    new = bytearray(img)
    for e in edits:
        o = int(e['file_offset'], 16); assert img[o:o + len(e['orig']) // 2].hex() == e['orig']
        new[o:o + len(e['new']) // 2] = bytes.fromhex(e['new'])
    assert new == full

    # the whole switch: the format check with the cue words in place
    ft = lambda cur=FLAC, nxt=FLAC, **kw: cue.emulate_a(bytes(new), a_hi, cur, nxt, **kw)
    assert ft() == 'play' and ft(M4A, MP3) == 'play' and ft(cur_cue=1) == 'play'
    assert ft(M4A, MP3, cur_rate=96000) == 'skip' and ft(cur_cue=1, nx_rate=48000) == 'skip' and ft(nx_ch=1) == 'skip'
    assert ft(cur_cue=1, nx_cue=1, nx_start=9000) == 'drop' and ft(nx_iso=1) == 'none' and ft(cur_iso=1) == 'none'
    print('whole-switch emulation OK: the 96 kHz M4A -> 44.1 kHz MP3 case releases the next handle; same-format files and cue entries as before')

    # MP3 encoder delay and padding (lossy_mp3.py): its own edits and functions, separable with LOSSY = False
    if LOSSY:
        segs = [(p['p_vaddr'], p['p_offset'], p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
        v2o = lambda va: next(o + va - v for v, o, n in segs if v <= va < v + n)
        lo_, hi_ = lossy_mp3.CAVE
        check_no_refs(img, ins, lo_, hi_, 'drop_song_list_table (MP3 trimming code)')
        assert dis(img[lo_ - BASE:lo_ - BASE + 4], lo_)[0].startswith('addiu $sp, $sp, -')
        assert int.from_bytes(img[v2o(lossy_mp3.OBJ_SIZE_VA):v2o(lossy_mp3.OBJ_SIZE_VA) + 4], 'little') == lossy_mp3.OBJ_SIZE_OLD
        assert dis(img[0x91c174 - BASE:0x91c18c - BASE], 0x91c174)[2:5] == ['lw $v0, -0x758c($gp)', 'addiu $v0, $v0, -0x3e50', 'sw $v0, 0x24($a0)']
        for va, b, expect, note in lossy_mp3.edits():
            o = v2o(va)
            if expect: assert dis(img[o:o + len(b)], va) == expect, (hex(va), dis(img[o:o + len(b)], va))
            edits.append({'va': hex(va), 'file_offset': hex(o), 'orig': img[o:o + len(b)].hex(), 'new': b.hex(), 'note': 'lossy: ' + note})
            new[o:o + len(b)] = b
        assert lossy_mp3.emulate(player), 'MP3 trimming emulation failed'
        print('MP3 trimming: stock bytes, dead cave and the model emulation OK (end-to-end runs: lossy_check.py)')

    # AAC (M4A/MP4) encoder delay and padding (lossy_aac.py): its own edits and functions, separable with AAC = False
    if AAC:
        segs = [(p['p_vaddr'], p['p_offset'], p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
        v2o = lambda va: next(o + va - v for v, o, n in segs if v <= va < v + n)
        check_no_refs(img, ins, 0x4936c8, 0x493d34, 'drop_song_list_table (MP3 and AAC trimming code)')
        # the word 0x00494024 at 0x9a9cbc is the instruction `and $t0, $v0, $t1` (in .text), not a pointer
        assert dis(img[0x5a9cbc:0x5a9cc0], 0x9a9cbc) == ['and $t0, $v0, $t1']
        check_no_refs(img, ins, 0x493d34, 0x4943a0, 'delete_all_song_list (AAC trimming code)', allow=(0x5a9cbc,))
        for lo_ in (0x4936c8, 0x493d34):
            assert dis(img[lo_ - BASE:lo_ - BASE + 4], lo_)[0].startswith('addiu $sp, $sp, -')
        check_no_refs(img, ins, lossy_aac.ELST_SITE + 8, lossy_aac.ELST_SITE + 340, 'mov_read_elst after j aac_elst and its delay slot (now dead)')
        check_no_refs(img, ins, lossy_aac.SEEK_SITE + 4, lossy_aac.SEEK_SITE + 8, 'mov_seek word in the delay slot')
        assert dis(img[lossy_aac.ELST_SITE + 4 - BASE:lossy_aac.ELST_SITE + 8 - BASE], lossy_aac.ELST_SITE + 4) == ['lw $t9, 0x24($a1)']
        assert dis(img[lossy_aac.SMPB_SITE - 0x2c - BASE:lossy_aac.SMPB_SITE + 8 - BASE], lossy_aac.SMPB_SITE - 0x2c)[5:7] == \
            ['addiu $a1, $a1, -0x29f0', 'jalr $t9']                     # sscanf("%*X %X %X %X") of iTunSMPB
        assert dis(img[0x8d17f8 - BASE:0x8d1804 - BASE], 0x8d17f8) == ['lw $s5, 0xd70($s0)', 'addiu $v0, $zero, 0x116', 'beq $s5, $v0, 0x8d21c8']
        assert dis(img[0x8d21cc - BASE:0x8d21d0 - BASE], 0x8d21cc) == ['addiu $v0, $zero, 3']
        assert dis(img[0x8f0040 - BASE:0x8f0048 - BASE], 0x8f0040) == ['sw $zero, 0x2c($a1)', 'beqz $v1, 0x8f01bc']
        assert dis(img[0x929610 - BASE:0x92962c - BASE], 0x929610)[2:5] == ['sb $v0, 0xc($a0)', 'addiu $v0, $zero, -1', 'beq $a1, $v0, 0x92962c']
        for va, old_, new_ in ((lossy_aac.CTX_SIZE_VA, lossy_aac.CTX_SIZE_OLD, 0), (lossy_aac.DEC_SIZE_VA, lossy_aac.DEC_SIZE_OLD, 0)):
            assert int.from_bytes(img[v2o(va):v2o(va) + 4], 'little') == old_, hex(va)
        for va, b, expect, note in lossy_aac.edits():
            o = v2o(va)
            if expect: assert dis(img[o:o + len(b)], va) == expect, (hex(va), dis(img[o:o + len(b)], va))
            edits.append({'va': hex(va), 'file_offset': hex(o), 'orig': img[o:o + len(b)].hex(), 'new': b.hex(), 'note': 'aac: ' + note})
            new[o:o + len(b)] = b
        assert lossy_aac.emulate(player), 'AAC trimming emulation failed'
        print('AAC trimming: stock bytes, dead caves and the model emulation OK (end-to-end runs: aac_check.py)')

    # overlaps: with each other, with all research/work/*/patch.json and src/mods.c (without the switch's own rows)
    mine = sorted((int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2, e['va']) for e in edits)
    for a, b in zip(mine, mine[1:]):
        assert a[1] <= b[0], (a, b)
    import glob
    root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))   # research/
    others = []
    for p in glob.glob(os.path.join(root, 'work', '*', 'patch.json')):
        if os.path.abspath(p) == os.path.abspath(out) or os.path.basename(os.path.dirname(p)) in ('B1', 'B1c'): continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, p))
    mods = os.path.join(os.path.dirname(root), 'src', 'mods.c')
    arrays = mods_arrays(mods)
    for name, rows in arrays.items():
        if not name.startswith('E_GAPLESS'):
            others += [(o, o + len(n), 'src/mods.c ' + name) for o, _, n in rows]
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    clash = [(hex(a), hex(b), p, v) for a, b, v in mine for c, d, p in others if a < d and c < b]
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges of other patches (research/work/*/patch.json, src/mods.c without E_GAPLESS, B11)')

    # MD5s: the released switch (E_GAPLESS in src/mods.c), the new one, and every E_* mod together
    rel_rows = arrays['E_GAPLESS_1_0'] if 'E_GAPLESS_1_0' in arrays else arrays['E_GAPLESS']
    cur_rows = arrays['E_GAPLESS']
    new_rows = [(int(e['file_offset'], 16), bytes.fromhex(e['orig']), bytes.fromhex(e['new'])) for e in edits]
    md5 = lambda b: hashlib.md5(b).hexdigest()
    released = md5(apply_rows(img, rel_rows))
    others_rows = [r for name, rows in arrays.items() if not name.startswith('E_GAPLESS') for r in rows]
    all_old = md5(apply_rows(apply_rows(img, others_rows), rel_rows))
    all_new = md5(apply_rows(apply_rows(img, others_rows), new_rows))
    print(f'stock + released 1.0 switch (src/mods.c E_GAPLESS_1_0, the ModOld entry): {released}')
    print(f'stock + the switch now in src/mods.c (E_GAPLESS): {md5(apply_rows(img, cur_rows))}')
    cur = {(o, len(n)): n for o, _, n in cur_rows}
    for off, o, n in new_rows:
        k = (off, len(n))
        state = 'unchanged' if cur.get(k) == n else 'changed' if k in cur else 'new'
        print(f'  row {off:#x} ({len(n)} bytes): {state} against src/mods.c E_GAPLESS')
    for k in cur:
        if k not in {(off, len(n)) for off, _, n in new_rows}: print(f'  row {k[0]:#x} ({k[1]} bytes): removed')
    print(f'stock + this switch: {md5(new)}')
    print(f'stock + every other E_* of src/mods.c with the released 1.0 switch: {all_old}; with this switch: {all_new}')
    # m3pfix's update of a released switch: released ranges back to stock, then the new bytes
    upd = bytearray(apply_rows(apply_rows(img, others_rows), rel_rows))
    for off, o, n in rel_rows:
        upd[off:off + len(o)] = o
    upd = apply_rows(upd, new_rows)
    assert md5(upd) == all_new
    print('update from the released switch (restore its ranges, write the new edits) gives the same bytes')

    print()
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        for k in range(max(len(before), len(after))):
            print(f'  {va + 4 * k:x}: {before[k] if k < len(before) else "":32} -> {after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'B1',
               'description': 'Gapless (with its cue-sheet part and the MP3 and AAC trimming): start the pre-opened next track at once when it has the '
                              'same sample rate, channel count and PCM/DSD kind (same-format transitions continue sample by '
                              'sample), otherwise leave it to the normal path; keep the last chunk of each track; let the ring '
                              'play out before a format change; cue entries hand over to the next file; '
                              'MP3 files with a LAME/Info tag and AAC-LC M4A files with iTunSMPB or an edit list play without '
                              'encoder delay and padding',
               'cave': f'{CAVE_LO:#x}-{cue.CAVE_LO + len(cue.gen_cave()) - 1:#x} (dead get_ss_power_supply + get_ss_usb_charge) '
                       f'and {A_SITE + 0x94:#x}-{a_hi - 1:#x} (dead rest of the pre-open log block)'
                       + (f' and {lossy_aac.CAVE[0]:#x}-{lossy_aac.CAVE[0] + sum(n for _, n in lossy_aac.layout().values()) - 1:#x} (dead drop_song_list_table / delete_all_song_list)' if AAC else '')
                       + (f' and {lossy_mp3.CAVE[0]:#x}-{lossy_mp3.CAVE[0] + sum(len(b) for va, b, _, _ in lossy_mp3.edits() if va >= lossy_mp3.CAVE[0] and va < lossy_mp3.CAVE[1]) - 1:#x} (dead drop_song_list_table)' if LOSSY else ''),
               'stock_md5': STOCK_MD5, 'patched_md5': md5(new),
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, 'patched md5', md5(new))


if __name__ == '__main__':
    main()
