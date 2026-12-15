"""Build the B1 round-2 patch: same-format gapless transitions without silence (FW1.1.1 player).

Usage: python -E -P gen_gapless.py <stock player> <out patch.json>

Cause (research/investigations/B1.md, "Round 2"): with Gapless on, decoding() pre-opens the next file
5 s before the end but starts it (av_ioctl 0x203, PLAY) only after the old stream has reported STOP
and has been closed.  The new pipeline then has to create its codec and fill its 2.4 MB pcm_buf
(pcm_play_task waits up to 101 x 30 ms for "pcm_buf_full") before its first byte reaches the
0.9 s PCM ring, which has meanwhile run dry; audio_alsa_loop then writes zeros to ALSA, which is
the audible gap.  Besides, pcm_play_task throws away the last (< 16 KB) chunk of every track when
the ring is full at that moment ("pcm near data end").

The AV layer was built for overlapping streams: alsa_av_wo_create queues a second same-format
stream (av_wo_index_stack is a FIFO), alsa_av_wo_write accepts data only from the head, and the
old stream's av_wo_destroy pops it, so the queued stream continues sample-continuously in the ring.
The patch uses that:

A  decoding (0x4bb6f8, in place, over the success log of the pre-open): after av_open(next) set the
   user pointer (0x202) and the notify callback (0x201) as before, then PLAY (0x203) the next handle
   at once, unless the current or the next file is DSD (codec 0x16-0x18, set_dsd_output_format
   would run too late) or the current song is a cue-sheet entry.  The PLAY in the swap path later
   finds the handle playing and returns (av_task_play: state 2 -> return 0).
B  pcm_play_task (0x8a7508): a short write at EOS no longer ends the stream and drops the rest;
   it is retried like any other short write, and the stream ends through the empty-buffer path.
C  alsa_av_wo_create (0x8a1418 -> cave): before closing and reopening ALSA for a new sample rate or
   channel count, wait (10 ms steps, at most 3 s, only while the PCM is open) until the ring has
   played out, so the old track's last second is not discarded with the ring.
D  eight call sites that release the current handle while the pre-started next one would live on
   (next/prev, new song, sleep, stop-short, output device change): jal release_cur_and_next, which
   releases ps->handle1 first (and clears it), then the current handle; otherwise the queued next
   stream would become the head and be heard for a moment.

Code cave: the dead get_ss_power_supply + get_ss_usb_charge (0x56dfb0-0x56e09f; no jal/j/b, no
lui/addiu address, no stored pointer; checked below).  Used: 0x56dfb0-0x56e047 (152 bytes).
"""
import hashlib, json, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, a2=6, a3=7, t0=8, s1=17, s3=19, t9=25, gp=28, sp=29, fp=30, ra=31)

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
    a.emit(I(0x23, 'fp', 'v0', 0x54))          # lw v0,0x54(fp)        ps
    a.emit(I(0x23, 'v0', 'a0', 4))             # lw a0,4(v0)           next handle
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
        self.r = [0] * 32; self.w = {}; self.h = {}; self.calls = []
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
            elif op == 0x2b: self.w[u(r[rs] + simm)] = r[rt]
            elif op in (4, 5):
                if (r[rs] == r[rt]) == (op == 4): nxt = u(npc + (simm << 2))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


def emulate_a(code_a, cur_codec, next_codec, cue4=0, cue8=0, obj=True):
    m = Mips({A_SITE: code_a})
    FP, P, H1, OBJ, ENT = 0x7fff0000, 0x00c10000, 0x00c20000, 0x00c30000, 0x00c40000
    m.r[30], m.r[29] = FP, FP
    m.w[FP + 0x54] = P; m.w[P + 4] = H1; m.w[P + 0x750] = ENT
    m.h[P + 0x5a] = cur_codec; m.w[ENT + 4] = cue4; m.w[ENT + 8] = cue8
    m.w[H1] = OBJ if obj else 0; m.h[OBJ + 0x5e] = next_codec
    m.stubs[AV_IOCTL] = lambda s: s.calls.append((s.r[4], s.r[5], s.r[6], s.r[7]))
    assert m.run(A_SITE, {A_OUT}) == A_OUT
    base = [(H1, 0x202, P, 0), (H1, 0x201, NOTIFY, 0)]
    assert m.calls[:2] == base, m.calls
    assert m.calls[2:] in ([], [(H1, 0x203, 0, 0)]), m.calls
    return len(m.calls) == 3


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


def check_no_refs(img, ins, lo, hi, what):
    """No branch/jump into [lo,hi) from outside, no lui+addiu/ori address, no stored pointer."""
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
    assert not bad, (what, bad)
    print(f'{what}: no branch, address or pointer into {lo:#x}-{hi:#x}')


def mods_ranges(path):
    out = []
    for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', open(path).read()):
        out.append((int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2))))
    return out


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
    assert A_SITE + len(code_a) <= A_LIMIT and CAVE_LO + len(cave) <= CAVE_HI

    # stock expectations at every site
    s = lambda va, n: img[va - BASE:va - BASE + n]
    assert dis(s(0x4bb6f0, 8), 0x4bb6f0) == ['beqz $v0, 0x4bb920', 'nop']
    assert dis(s(0x4bb914, 12), 0x4bb914)[:2] == ['nop', 'b 0x4bbc94']
    assert dis(s(B_SITE - 4, 12), B_SITE - 4) == ['lh $v0, 0x1a8($v0)', 'beqz $v0, 0x8a7610', 'nop']
    assert dis(s(C_SITE, 12), C_SITE) == ['sw $s3, 0x48($s1)', 'sw $a2, 0x4c($s1)', 'sw $v0, 0x60($s1)']
    for va in D_SITES:
        d = dis(s(va - 8, 20), va - 8)
        assert d[0] == 'lw $v0, ($v0)' and d[1] == 'move $a0, $v0' and d[2] == 'jal 0x4ab7f0' and d[3] == 'nop', (hex(va), d)
        assert not re.search(r'\$v0', d[4].split(',', 1)[1] if ',' in d[4] else '') or d[4].startswith(('lui $v0', 'lw $v0', 'jal')), (hex(va), d)
    print('stock bytes at every site as expected')

    # dead code and branch-target checks
    check_no_refs(img, ins, CAVE_LO, CAVE_HI, 'cave get_ss_power_supply+get_ss_usb_charge')
    check_no_refs(img, ins, A_SITE, A_LIMIT, 'decoding pre-open log block (rewritten + now dead)')
    check_no_refs(img, ins, B_SITE + 8, B_TARGET, 'pcm_play_task early-EOS block (now dead)')
    check_no_refs(img, ins, C_SITE + 4, C_SITE + 8, 'alsa_av_wo_create delay slot word')

    # emulation
    FLAC, MP3, DSF, DFF, ISO = 0x0b, 0x01, 0x16, 0x17, 0x18
    assert emulate_a(code_a, FLAC, FLAC)
    assert emulate_a(code_a, MP3, 0x19) and emulate_a(code_a, 0x15, FLAC)
    for cur, nxt, kw in ((DSF, FLAC, {}), (FLAC, DSF, {}), (FLAC, DFF, {}), (FLAC, ISO, {}), (ISO, ISO, {}),
                         (FLAC, FLAC, {'cue4': 1}), (FLAC, FLAC, {'cue8': 1}), (FLAC, FLAC, {'obj': False})):
        assert not emulate_a(code_a, cur, nxt, **kw), (cur, nxt, kw)
    print('A emulation OK: 0x202, 0x201, then PLAY 0x203 for PCM; no PLAY for DSD now/next, cue entries, no object')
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

    # edits
    edits, new = [], bytearray(img)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': img[off:off + len(b)].hex(), 'new': b.hex(), 'note': note})
        new[off:off + len(b)] = b
    add(A_SITE, code_a, 'decoding pre-open: 0x202/0x201 as before, then PLAY (0x203) the next handle at once unless DSD or cue entry (over the success log)')
    add(B_SITE, code_b, 'pcm_play_task: short write at EOS is retried (b 0x8a7610), the last < 16 KB is no longer dropped')
    add(C_SITE, c_site, 'alsa_av_wo_create, format change: j ring_wait; (delay) sw a2,0x18(sp)')
    add(CAVE_C, ring, f'ring_wait in dead get_ss_power_supply: wait until the PCM ring is empty (<= {WAIT_STEPS} x 10 ms) before close/reopen')
    add(rel_at, rel, 'release_cur_and_next in dead get_ss_power_supply/get_ss_usb_charge: release ps->handle1 first, then the current handle')
    for va in D_SITES:
        add(va, le(J(3, rel_at)), f'jal release_cur_and_next (was jal release_decoder_handler on ps->handle0)')

    # overlaps: with each other, with all research/work/*/patch.json and src/mods.c
    mine = sorted((int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2, e['va']) for e in edits)
    for a, b in zip(mine, mine[1:]):
        assert a[1] <= b[0], (a, b)
    import glob, os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(out))))
    others = []
    for p in glob.glob(os.path.join(root, 'work', '*', 'patch.json')):
        if os.path.abspath(p) == os.path.abspath(out): continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, p))
    mods = os.path.join(os.path.dirname(root), 'src', 'mods.c')
    if os.path.exists(mods):
        others += [(a, b, 'src/mods.c') for a, b in mods_ranges(mods)]
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    clash = [(hex(a), hex(b), p, v) for a, b, v in mine for c, d, p in others if a < d and c < b]
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges of other patches (research/work/*/patch.json, src/mods.c, B11)')

    print()
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        for k in range(max(len(before), len(after))):
            print(f'  {va + 4 * k:x}: {before[k] if k < len(before) else "":32} -> {after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'B1',
               'description': 'Gapless: start the pre-opened next track at once (same-format transitions continue sample by sample), '
                              'keep the last chunk of each track, let the ring play out before a format change',
               'cave': f'{CAVE_LO:#x}-{CAVE_LO + len(cave) - 1:#x} ({len(cave)} bytes of dead get_ss_power_supply + get_ss_usb_charge)',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, 'patched md5', hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
