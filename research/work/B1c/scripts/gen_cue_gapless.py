"""The cue-sheet part of the Gapless switch (B1c), as a module of research/work/B1/scripts/gen_gapless.py.

gen_gapless.py builds the whole switch (stock player -> research/work/B1/patch.json) and calls build() here for the
four cue-sheet edits; this file has no output of its own.

Findings (research/investigations/B1c.md):
- A cue entry (struct song at ps->0x750: path, is_cue +4, is_iso +8, cue start +0x30, duration +0x34, both ms)
  always names ONE audio file: cue_open takes the FILE of the first track and get_cue_info_list gives every
  entry that path, start = INDEX 01 and duration = next INDEX 01 - this INDEX 01 (last: file length - start).
  A cue sheet with one FILE per track is therefore not played as such by FW1.1.1 (all entries point at the first
  file; on the owner's card the only such sheet names .wav files that do not exist and is rejected).
- Inside one file the next entry is reached by "time pass" (0x4be600) -> "is the same song" (0x4bf150): no
  reopen, no seek, no flush; PLAY on the playing handle returns at once.  Continuous already.
- The pre-open (0x4bb474) compares the FILE position with the FILE length (player+0x18, +0x38), so for a cue
  entry it fires only in the last 5 s of the audio file, i.e. in the last entry, whose end is the file end.
  The early PLAY of the switch is therefore allowed for cue entries (only an ISO image blocks it), because the
  queued next stream can only follow when the current stream reaches the end of its file.
- The swap path (0x4bbe6c) never seeks the next handle: a next cue entry that starts later in its file would be
  played from 0.  A seek on the pre-opened handle is not safe (av_wo_reset, run by the next stream's
  audio_play_task on SEEK, flushes the one shared PCM ring and would cut the current track), so:
    next entry starts at <= 5 s: PLAY from 0 (the pregap plays between the tracks, the clock shows up to 5 s
      too early during it);
    next entry starts later: release the pre-opened handle; the track end then takes the normal path
      (wait_song -> loop opens the file and seeks to INDEX 01), which also fixes the stock swap bug.
- The "reopen the file" path (0x4beb3c, time pass into another file) releases only handle0; with an early
  started handle1 that would become the head.  It calls release_cur_and_next there instead, and clears the
  pre-open flag 0x41($fp) in the delay slot so the reopened file can be pre-opened again.

Edits (orig = the switch's own edit A for the first two, stock for the others):
  1. `or v1,v1,a0` in edit A -> nop: only is_iso (not is_cue) of the current song blocks the early PLAY.
  2. `jal av_ioctl` (PLAY) in edit A -> `jal cue_play_next` (cave), a1=0x203 set in the delay slot.
  3. 0x56e048  cue_play_next in the free tail of dead get_ss_usb_charge (0x56e048-0x56e087, 64 bytes).
  4. 0x4beb3c  `jal release_decoder_handler; nop` -> `jal release_cur_and_next; sb zero,0x41(fp)`.
"""
import re
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, a2=6, a3=7, t0=8, s0=16, s1=17, t9=25, gp=28, sp=29, fp=30, ra=31)

AV_IOCTL = 0x418d20          # .pic.av_ioctl stub (jal-callable, as decoding does)
RELEASE = 0x4ab7f0           # release_decoder_handler
REL_CUR_NEXT = 0x56e008      # the switch's release_cur_and_next
PS = 0xaf1424                # global `ps`
A_LO, A_OUT = 0x4bb6f8, 0x4bbc94                   # the switch's edit A starts here; its exit
CAVE_LO, CAVE_HI = 0x56e048, 0x56e0a0              # free rest of get_ss_usb_charge
REOPEN = 0x4beb3c            # "reopen the file": jal release_decoder_handler on ps->handle0
PREGAP_MAX = 5000            # ms: a next cue entry starting later than this is not started early
# decoding's local `struct song next` at 0x150($fp) (filled by get_gapless_next)
NX_PATH, NX_CUE, NX_ISO, NX_START = 0x150, 0x154, 0x158, 0x180


def le(w): return w.to_bytes(4, 'little')
def I(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)
def Rt(rs, rt, rd, f, sa=0): return R[rs] << 21 | R[rt] << 16 | R[rd] << 11 | sa << 6 | f
def J(op, t): return op << 26 | (t >> 2) & 0x03ffffff
NOP = 0


class Asm:
    def __init__(self, base):
        self.base, self.w, self.lab, self.fix = base, [], {}, []
    def here(self, name): self.lab[name] = self.base + 4 * len(self.w)
    def emit(self, w): self.w.append(w)
    def br(self, op, rs, rt, label):
        self.fix.append((len(self.w), label)); self.w.append(I(op, rs, rt, 0))
    def code(self):
        for k, label in self.fix:
            off = (self.lab[label] - (self.base + 4 * k + 4)) >> 2
            assert -0x8000 <= off < 0x8000
            self.w[k] |= off & 0xffff
        return b''.join(le(x) for x in self.w)


def gen_cave():
    """cue_play_next(a0 = next handle, a1 = 0x203, a2 = a3 = 0); $fp = decoding's frame; returns to edit A."""
    a = Asm(CAVE_LO)
    a.emit(I(0x23, 'fp', 'v0', NX_ISO))          # lw v0,0x158(fp)    next is_iso
    a.br(5, 'v0', 'zero', 'ret')                 # bnez -> no PLAY (stock)
    a.emit(I(0x23, 'fp', 'v0', NX_CUE))          # (delay) lw v0,0x154(fp)  next is_cue
    a.br(4, 'v0', 'zero', 'play')                # not a cue entry: PLAY
    a.emit(I(0x23, 'fp', 'v1', NX_START))        # (delay) lw v1,0x180(fp)  next INDEX 01 in ms
    a.emit(I(0x0b, 'v1', 'v1', PREGAP_MAX + 1))  # sltiu v1,v1,5001
    a.br(5, 'v1', 'zero', 'play')                # starts within 5 s: PLAY from 0
    a.emit(NOP)
    a.emit(I(0x0f, 'zero', 'v0', (PS + 0x8000) >> 16))
    a.emit(I(0x23, 'v0', 'v0', PS & 0xffff))     # ps
    a.emit(J(2, RELEASE))                        # tail call release_decoder_handler(next)
    a.emit(I(0x2b, 'v0', 'zero', 4))             # (delay) ps->handle1 = 0
    a.here('play')
    a.emit(J(2, AV_IOCTL))                       # tail call av_ioctl(next, 0x203, 0)
    a.emit(NOP)
    a.here('ret')
    a.emit(Rt('ra', 'zero', 'zero', 8))          # jr ra
    a.emit(NOP)
    return a.code()


# ---------------------------------------------------------------- emulation

class Mips:
    def __init__(self, code_at):
        self.code = code_at
        self.r = [0] * 32; self.w = {}; self.h = {}; self.b = {}; self.calls = []; self.stubs = {}
    def fetch(self, pc):
        for base, c in self.code.items():
            if base <= pc < base + len(c):
                return int.from_bytes(c[pc - base:pc - base + 4], 'little')
        raise KeyError(hex(pc))
    def run(self, pc, stop, limit=10000):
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
            elif op == 0x09: r[rt] = u(r[rs] + simm)
            elif op == 0x0b: r[rt] = int(r[rs] < u(simm))
            elif op == 0x0f: r[rt] = imm << 16
            elif op == 0x23: r[rt] = self.w.get(u(r[rs] + simm), 0)
            elif op == 0x21:
                v = self.h.get(u(r[rs] + simm), 0); r[rt] = u(v - 0x10000 if v & 0x8000 else v)
            elif op == 0x24: r[rt] = self.b.get(u(r[rs] + simm), 0)
            elif op == 0x2b: self.w[u(r[rs] + simm)] = r[rt]
            elif op == 0x28: self.b[u(r[rs] + simm)] = r[rt] & 0xff
            elif op in (4, 5):
                if (r[rs] == r[rt]) == (op == 4): nxt = u(npc + (simm << 2))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


FP, P, H0, H1, OBJ, ENT = 0x7fff0000, 0x00c10000, 0x00c50000, 0x00c20000, 0x00c30000, 0x00c40000


def emulate_a(img, a_hi, cur_codec, next_codec, cur_cue=0, cur_iso=0, nx_cue=0, nx_iso=0, nx_start=0, obj=True,
              cur_rate=44100, nx_rate=44100, cur_ch=2, nx_ch=2):
    """Run the switch's edit A (with the cave) from 0x4bb6f8 to 0x4bbc94 on the given image.

    Returns 'play' (0x202, 0x201, PLAY), 'none' (0x202, 0x201, no PLAY), 'drop' (0x202, 0x201, then the next handle
    released: a later cue entry) or 'skip' (the next handle released at once, before any ioctl: format differs)."""
    m = Mips({A_LO: img[A_LO - BASE:a_hi - BASE], CAVE_LO: img[CAVE_LO - BASE:CAVE_HI - BASE]})
    m.r[30] = m.r[29] = FP
    m.w[FP + 0x54] = P; m.w[PS] = P; m.w[P + 4] = H1; m.w[P + 0x750] = ENT
    m.h[P + 0x5a] = cur_codec; m.w[ENT + 4] = cur_cue; m.w[ENT + 8] = cur_iso
    m.w[P + 0x48] = cur_rate; m.b[P + 0x4d] = cur_ch
    m.w[H1] = OBJ if obj else 0; m.h[OBJ + 0x5e] = next_codec
    m.w[OBJ + 0x4c] = nx_rate; m.b[OBJ + 0x51] = nx_ch
    m.w[FP + NX_CUE] = nx_cue; m.w[FP + NX_ISO] = nx_iso; m.w[FP + NX_START] = nx_start
    m.stubs[AV_IOCTL] = lambda s: s.calls.append(('ioctl', s.r[4], s.r[5], s.r[6], s.r[7]))
    m.stubs[RELEASE] = lambda s: s.calls.append(('release', s.r[4], s.w[P + 4]))
    end = m.run(A_LO, {A_OUT})
    assert end == A_OUT and m.r[30] == FP and m.r[29] == FP
    if m.calls == [('release', H1, 0)]:
        assert m.w[P + 4] == 0
        return 'skip'
    assert m.calls[:2] == [('ioctl', H1, 0x202, P, 0), ('ioctl', H1, 0x201, 0x4bf89c, 0)], m.calls
    rest = m.calls[2:]
    if rest == []:
        return 'none'
    if rest == [('ioctl', H1, 0x203, 0, 0)]:
        return 'play'
    if rest == [('release', H1, 0)]:
        assert m.w[P + 4] == 0
        return 'drop'
    raise AssertionError(rest)


def emulate_reopen(img):
    """0x4beb3c..: jal release_cur_and_next with sb zero,0x41(fp) in the delay slot."""
    m = Mips({REOPEN: img[REOPEN - BASE:REOPEN + 8 - BASE],
              REL_CUR_NEXT: img[REL_CUR_NEXT - BASE:REL_CUR_NEXT + 0x40 - BASE]})
    SP = 0x7ffd0000
    out = []
    for has_next in (True, False):
        m.r = [0] * 32; m.w = {}; m.b = {}; m.calls = []
        m.r[29], m.r[30], m.r[4] = SP, FP, H0
        m.b[FP + 0x41] = 1
        m.w[PS] = P; m.w[P] = H0; m.w[P + 4] = H1 if has_next else 0
        m.stubs[RELEASE] = lambda s: s.calls.append((s.r[4], s.w[P + 4]))
        assert m.run(REOPEN, {REOPEN + 8}) == REOPEN + 8 and m.r[29] == SP and m.r[30] == FP
        assert m.b[FP + 0x41] == 0 and m.w[P + 4] == 0
        out.append(m.calls)
    assert out[0] == [(H1, 0), (H0, 0)] and out[1] == [(H0, 0)], out
    print('reopen emulation OK: pre-started next handle released (and cleared) before handle0; flag 0x41($fp) cleared')


# ---------------------------------------------------------------- checks

def branch_targets(ins, lo, hi):
    out = []
    for x in ins:
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
            t = int(ops[-1], 16)
            if lo <= t < hi and not (lo <= x.address < hi):
                out.append((x.address, x.mnemonic, t))
    return out


def build(stock, base, a_hi, ins):
    """base = stock + the switch's other edits.  Returns the four cue-sheet edits (dicts with orig taken from base,
    'orig_is' = 'A' for the two words inside edit A, 'stock' otherwise) and the image with them applied."""
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    w = lambda buf, va: int.from_bytes(buf[va - BASE:va - BASE + 4], 'little')

    # locate the two words of edit A
    OR_W = Rt('v1', 'a0', 'v1', 0x25)
    ors = [va for va in range(A_LO, a_hi, 4) if w(base, va) == OR_W]
    plays = [va for va in range(A_LO, a_hi, 4) if w(base, va) == J(3, AV_IOCTL) and w(base, va + 4) == I(0x09, 'zero', 'a1', 0x203)]
    assert len(ors) == 1 and len(plays) == 1, (ors, plays)
    OR_SITE, PLAY_SITE = ors[0], plays[0]
    ctx = dis(base[OR_SITE - 12 - BASE:OR_SITE + 8 - BASE], OR_SITE - 12)
    assert ctx[:4] == ['lw $v1, 0x750($v0)', 'lw $a0, 4($v1)', 'lw $v1, 8($v1)', 'or $v1, $v1, $a0'] and ctx[4].startswith('bnez $v1, '), ctx
    assert dis(base[PLAY_SITE + 8 - BASE:PLAY_SITE + 16 - BASE], PLAY_SITE + 8) == ['b 0x4bbc94', 'nop']
    print(f'edit A words: cue/iso test `or` at {OR_SITE:#x}, PLAY call at {PLAY_SITE:#x}')

    # stock expectations
    assert dis(stock[REOPEN - BASE:REOPEN + 8 - BASE], REOPEN) == ['jal 0x4ab7f0', 'nop']
    assert dis(stock[REOPEN - 0xc - BASE:REOPEN - BASE], REOPEN - 0xc) == ['lw $v0, 0x1424($v0)', 'lw $v0, ($v0)', 'move $a0, $v0']
    assert not branch_targets(ins, REOPEN + 4, REOPEN + 8), 'branch into the reopen delay slot'
    assert base[CAVE_LO - BASE:CAVE_HI - BASE] == stock[CAVE_LO - BASE:CAVE_HI - BASE]   # still stock
    assert dis(base[REL_CUR_NEXT - BASE:REL_CUR_NEXT + 4 - BASE], REL_CUR_NEXT) == ['addiu $sp, $sp, -0x18']
    print('cue part: stock bytes and edit A words as expected')

    cave = gen_cave()
    assert CAVE_LO + len(cave) <= CAVE_HI
    edits, new = [], bytearray(base)
    def add(va, b, note, on):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': base[off:off + len(b)].hex(), 'new': b.hex(),
                      'orig_is': on, 'note': note})
        new[off:off + len(b)] = b
    add(OR_SITE, le(NOP), 'cue/iso test: `or v1,v1,a0` -> nop, so only is_iso (not is_cue) of the current song '
        'blocks the early PLAY', 'A')
    add(PLAY_SITE, le(J(3, CAVE_LO)), 'PLAY: `jal av_ioctl` -> `jal cue_play_next` (a1=0x203, a2=a3=0 as before)', 'A')
    add(CAVE_LO, cave, f'cue_play_next in dead get_ss_usb_charge: next ISO -> no PLAY; next cue entry starting after '
        f'{PREGAP_MAX} ms -> release the pre-opened handle (normal end path opens and seeks it); else PLAY (0x203)', 'stock')
    add(REOPEN, le(J(3, REL_CUR_NEXT)) + le(I(0x28, 'fp', 'zero', 0x41)),
        '"reopen the file": jal release_cur_and_next (releases a pre-started next handle first); '
        '(delay) sb zero,0x41(fp) re-arms the pre-open for the reopened file', 'stock')

    # emulation of the cue control flow (same-format files)
    FLAC, MP3, DSF, DFF, ISO = 0x0b, 0x01, 0x16, 0x17, 0x18
    img = bytes(new)
    t = lambda **kw: emulate_a(img, a_hi, kw.pop('cur', FLAC), kw.pop('nxt', FLAC), **kw)
    assert t() == 'play' and t(cur=MP3, nxt=0x19) == 'play'
    assert t(cur_cue=1) == 'play'                                                # last entry of a one-file cue -> next file
    assert t(cur_cue=1, nx_cue=1, nx_start=0) == 'play'                          # -> first track of the next cue album
    assert t(cur_cue=1, nx_cue=1, nx_start=2000) == 'play'                       # INDEX 01 after a 2 s pregap: from 0
    assert t(cur_cue=1, nx_cue=1, nx_start=PREGAP_MAX) == 'play'
    assert t(cur_cue=1, nx_cue=1, nx_start=PREGAP_MAX + 1) == 'drop'             # later track: normal path seeks it
    assert t(nx_cue=1, nx_start=180000) == 'drop'
    assert t(nx_cue=1, nx_start=1000) == 'play'
    for kw in (dict(cur_iso=1), dict(cur_iso=1, cur_cue=1), dict(nx_iso=1), dict(cur=DSF, nxt=DSF), dict(cur=DFF, nxt=DSF),
               dict(cur=ISO, nxt=ISO), dict(obj=False), dict(cur_cue=1, obj=False)):
        assert t(**kw) == 'none', kw
    for kw in (dict(nxt=DSF), dict(nxt=DFF), dict(nxt=ISO), dict(cur=DSF), dict(cur_cue=1, nxt=DSF),
               dict(cur_cue=1, nx_cue=1, nx_rate=96000), dict(cur_cue=1, nx_cue=1, nx_start=PREGAP_MAX + 1, nx_ch=1)):
        assert t(**kw) == 'skip', kw
    print('cue emulation OK: cue entries PLAY early (start <= 5 s), drop the next handle when it starts later; '
          'ISO, DSD and no-object cases without PLAY; a format change (PCM/DSD, rate, channels) releases the next handle first')
    emulate_reopen(img)
    return edits, new
