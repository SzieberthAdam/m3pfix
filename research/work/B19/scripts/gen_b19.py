"""Build B19 for the FW1.1.1 player (research/investigations/B19.md): seeks land where the clock says.

Usage (repository root): python -E -P research/work/B19/scripts/gen_b19.py [<stock player>] [<out dir>]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/B19.  Writes <out dir>/patch.json; needs the
synthetic files of make_files.py (made here if missing).

MP3 (fmt_seek 0x8b7ed4, the MP3 splitter's seek):
  Stock scales the Xing/Info TOC by the whole file size (ctx+0x38) and uses the result as an absolute offset; the
  VBRI table result is relative to the audio too, and neither adds the audio start (ctx+0x8c0).
  1. 0x8b7fc8 `lw $t9,-0x7e54($gp)` -> `jal b19_mp3_scale` (the cave loads $t9 itself and sets
     $s3 = ctx+0x38 - ctx+0x8c0, the bytes from the first audio frame on); 0x8b7fe8 `lw $s3,0x38($v0)` -> nop.
  2. 0x8b80b8 `b 0x8b8124` (the exit of every TOC result) -> `j b19_mp3_toc`: $v0 += ctx+0x8c0.
  3. 0x8b84fc `bnez $a3,0x8b8518` (where every VBRI result meets) -> `j b19_mp3_vbri`: $v0 += ctx+0x8c0, then the
     stock branch.
FLAC (flac_read_header 0x8c4550, flac_seek 0x8c3548):
  Stock makes the SEEKTABLE offsets absolute by adding ctx+0x93c (only the size of an ID3v2 tag before "fLaC"),
  while they count from the first frame (ctx+0x928, the tell after the last metadata block).
  4. 0x8c4964 `lw $t9,0x24($s0)` (right after that tell, $v0 = first frame offset) -> `jal b19_flac_table`: every
     seek point offset += first frame - ctx+0x93c (64-bit), then $t9 is loaded as before.
  Stock, without a SEEKTABLE, adds the first frame offset twice to its first estimate (0x8c38cc and 0x8c391c), so
  with large metadata the estimate runs past the end of the file and the seek returns a time past the length.
  5. 0x8c391c `addu $v0,$s2,$a2` -> `addu $v0,$a2,$zero`; 0x8c3920 `sltu $s2,$v0,$s2` -> `addu $s2,$zero,$zero`.
The cave is the start of LAME's dead id3tag_set_albumart (0x8877d4, 412 bytes; the player never writes MP3 tags):
no call, branch, lui/addiu pair, GOT entry, GOT page + addiu pair or stored pointer reaches it (checked here).
(zsk_test_ogg_main looked dead to xrefs.py but ogg_read_header calls it with bal at 0x8da354.)
"""
import hashlib
import json
import os
import re
import sys

here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
import b19_emu as E                                          # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  Asm, dead-code checks, mods_ranges
import make_files                                            # noqa: E402
import run_b19                                               # noqa: E402
import run_flac                                              # noqa: E402
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
CAVE = (0x8877d4, 0x8877d4 + 412)                           # id3tag_set_albumart (LAME's encoder tag API)
GP = 0xaf7180                                               # the player's one GOT: gp of every PIC function
B1_SITES = [(0x8ba784, 4), (0x91c17c, 8), (0xadac34, 4), (0x4936c8, 0x493d34 - 0x4936c8)]

STOCK = {   # va: (expected disassembly, ...)
    0x8b7fc8: ['lw $t9, -0x7e54($gp)', 'addu $a1, $v0, $a1', 'lw $v0, 0x78($sp)', 'sltu $v1, $a0, $v1',
               'move $a2, $s6', 'move $a3, $zero', 'addu $a1, $v1, $a1', 'jalr $t9', 'lw $s3, 0x38($v0)'],
    0x8b8040: ['multu $s5, $s3'],
    0x8b8298: ['multu $s2, $s3'],
    0x8b814c: ['addiu $s3, $s6, 0x1001'],
    0x8b809c: ['lw $v1, 0x78($sp)', 'lwc1 $f0, 0x8c8($v1)', 'div.s $f20, $f20, $f0', 'trunc.w.s $f20, $f20',
               'cvt.s.w $f20, $f20', 'mul.s $f20, $f20, $f0', 'trunc.w.s $f0, $f20', 'b 0x8b8124',
               'swc1 $f0, 0x28($sp)'],
    0x8b8124: ['move $s6, $v0'],
    0x8b84fc: ['bnez $a3, 0x8b8518', 'nop', 'bne $t1, $v1, 0x8b8128', 'move $s6, $v0'],
    0x8b8518: ['mul.s $f20, $f0, $f20'],
    0x8c4950: ['lw $t9, 0x2c($s0)', 'move $a0, $s0', 'sw $v1, 0x6d4($s7)', 'jalr $t9', 'sw $v0, 0x6d8($s7)',
               'lw $t9, 0x24($s0)', 'move $a0, $s0', 'sw $v0, 0x928($s7)', 'addiu $a2, $zero, 2', 'jalr $t9',
               'move $a1, $s5'],
    0x8c4e68: ['lw $a2, 0x93c($t2)'],
    0x8c388c: ['lw $s2, 0x928($s3)'],
    0x8c38cc: ['addu $a2, $v0, $s2'],
    0x8c391c: ['addu $v0, $s2, $a2', 'sltu $s2, $v0, $s2', 'mfhi $a3', 'addu $a3, $a0, $a3', 'sw $v0, 0x28($sp)',
               'addu $v0, $s2, $a3', 'sw $v0, 0x2c($sp)', 'sw $zero, 0x10($sp)', 'lw $s2, 0x28($sp)'],
}

md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


class Asm(g.Asm):
    def or_(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x25)
    def blez(self, rs, l): self.br(6, rs, 'zero', l)


def gen_cave():
    a = Asm(CAVE[0])
    # b19_mp3_scale: called from fmt_seek 0x8b7fc8 (leaf; $sp is fmt_seek's; $t0/$t1 free there)
    a.L('b19_mp3_scale')
    a.lw('t0', 0x78, 'sp')                                 # the splitter context
    a.lw('t9', -0x7e54, 'gp')                     # __divdi3, as the replaced word did
    a.lw('s3', 0x38, 't0')                                 # file size
    a.lw('t1', 0x8c0, 't0')                                # first audio frame
    a.jr('ra')
    a.subu('s3', 's3', 't1')                               # bytes from the audio on: the TOC's scale
    # b19_mp3_toc: every TOC result, from 0x8b80b8 (the stock delay slot swc1 has run)
    a.L('b19_mp3_toc')
    a.lw('t0', 0x78, 'sp')
    a.lw('t0', 0x8c0, 't0')
    a.j(0x8b8124)
    a.addu('v0', 'v0', 't0')
    # b19_mp3_vbri: every VBRI result, from 0x8b84fc
    a.L('b19_mp3_vbri')
    a.lw('t0', 0x78, 'sp')
    a.lw('t0', 0x8c0, 't0')
    a.bnez('a3', 'vbri_far')
    a.addu('v0', 'v0', 't0')
    a.j(0x8b8504)
    a.nop()
    a.L('vbri_far')
    a.j(0x8b8518)
    a.nop()
    # b19_flac_table: from flac_read_header 0x8c4964, $v0 = tell after the metadata (first frame), $s7 = context
    a.L('b19_flac_table')
    a.lw('t1', 0x938, 's7')                                # seek points
    a.blez('t1', 'flac_done')
    a.lw('t0', 0x934, 's7')                                # (delay) the table, 24-byte entries, +8 offset (64-bit)
    a.beqz('t0', 'flac_done')
    a.lw('t2', 0x93c, 's7')                                # (delay) what stock added: the ID3v2 size
    a.subu('t2', 'v0', 't2')                               # first frame - ID3v2 size
    a.L('flac_loop')
    a.lw('t3', 8, 't0')
    a.addu('t4', 't3', 't2')
    a.sltu('t5', 't4', 't3')                               # carry
    a.sw('t4', 8, 't0')
    a.lw('t3', 0xc, 't0')
    a.addu('t3', 't3', 't5')
    a.sw('t3', 0xc, 't0')
    a.addiu('t1', 't1', -1)
    a.bnez('t1', 'flac_loop')
    a.addiu('t0', 't0', 24)
    a.L('flac_done')
    a.jr('ra')
    a.lw('t9', 0x24, 's0')                                 # the replaced word
    code = a.code()
    assert CAVE[0] + len(code) <= CAVE[1]
    return code, a.lab


def edits_of(lab):
    jal = lambda t: (3 << 26 | (t >> 2) & 0x03ffffff).to_bytes(4, 'little')
    jmp = lambda t: (2 << 26 | (t >> 2) & 0x03ffffff).to_bytes(4, 'little')
    R = g.R
    addu = lambda rd, rs, rt: (R[rs] << 21 | R[rt] << 16 | R[rd] << 11 | 0x21).to_bytes(4, 'little')
    nop = bytes(4)
    return [
        (0x8b7fc8, jal(lab['b19_mp3_scale']), 'fmt_seek: lw $t9,-0x7e54($gp) (__divdi3) -> jal b19_mp3_scale '
         '(loads $t9 and sets $s3 = file size - audio start, the scale of the Xing/Info TOC)'),
        (0x8b7fe8, nop, 'fmt_seek: lw $s3,0x38($v0) (the whole file size) -> nop ($s3 set by b19_mp3_scale)'),
        (0x8b80b8, jmp(lab['b19_mp3_toc']), 'fmt_seek: b 0x8b8124 at the exit of every TOC result -> '
         'j b19_mp3_toc (adds the audio start ctx+0x8c0 to the offset)'),
        (0x8b84fc, jmp(lab['b19_mp3_vbri']), 'fmt_seek: bnez $a3,0x8b8518 where every VBRI result meets -> '
         'j b19_mp3_vbri (adds the audio start, then the same branch)'),
        (0x8c4964, jal(lab['b19_flac_table']), 'flac_read_header: lw $t9,0x24($s0) after the tell at the first '
         'frame -> jal b19_flac_table (seek point offsets += first frame - ID3v2 size; loads $t9)'),
        (0x8c391c, addu('v0', 'a2', 'zero'), 'flac_seek, no SEEKTABLE: addu $v0,$s2,$a2 -> addu $v0,$a2,$zero '
         '(the rounded first estimate already holds the first frame offset; stock added it a second time, past the '
         'end of the file with large metadata)'),
        (0x8c3920, addu('s2', 'zero', 'zero'), 'flac_seek, no SEEKTABLE: sltu $s2,$v0,$s2 (the carry of that '
         'addition) -> addu $s2,$zero,$zero'),
    ]


# ------------------------------------------------------------------ checks

def text_instrs(elf):
    t = elf.get_section_by_name('.text')
    m = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); m.skipdata = True
    return list(m.disasm(t.data(), t['sh_addr']))


def got_words(path):
    e = ELFFile(open(path, 'rb'))
    got = e.get_section_by_name('.got')
    d = got.data()
    return {got['sh_addr'] + k: int.from_bytes(d[k:k + 4], 'little') for k in range(0, len(d), 4)}


def check_got(ins, gotw, lo_, hi_):
    """No GOT word points into [lo_, hi_), and no `lw r,off($gp)` + `addiu r,r,imm` pair adds up into it."""
    bad = [(hex(a), hex(v)) for a, v in gotw.items() if lo_ <= v < hi_]
    last = {}
    for x in ins:
        if lo_ <= x.address < hi_: continue
        ops = [o.strip() for o in x.op_str.split(',')]
        if not ops: continue
        m = re.fullmatch(r'(-?0x[0-9a-f]+|-?\d+)\(\$gp\)', ops[-1])
        if x.mnemonic == 'lw' and m:
            last[ops[0]] = (gotw.get(GP + int(m.group(1), 0)), x.address)
        elif x.mnemonic == 'addiu' and len(ops) == 3 and ops[1] in last and last[ops[1]][0] is not None:
            v, at = last[ops[1]]
            t = (v + int(ops[2], 0)) & 0xffffffff
            if lo_ <= t < hi_ and x.address - at < 256: bad.append((hex(x.address), hex(t)))
    return bad


def overlaps(edits):
    rs = [(va, va + len(new)) for va, new, _ in edits]
    out = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'B19' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            for lo_, hi_ in rs:
                if lo_ < b and a < hi_: out.append((p, e['va'], hex(lo_)))
    for a, b in g.mods_ranges(os.path.join(REPO, 'src', 'mods.c')):
        for lo_, hi_ in rs:
            if lo_ - BASE < b and a < hi_ - BASE: out.append(('src/mods.c', hex(a), hex(lo_)))
    for a, n in B1_SITES:
        for lo_, hi_ in rs:
            if lo_ < a + n and a < hi_: out.append(('B1 lossy', hex(a), hex(lo_)))
    return out


# ------------------------------------------------------------------ emulation

def mp3_case(cpu, path, targets):
    data = open(path, 'rb').read()
    fr, info = run_b19.frames(data)
    audio = fr[1:] if info else fr
    sp = E.Split(data, cpu)
    assert sp.open() == 0
    D = sp.field(0x3c)
    out = []
    for t in targets:
        ms = int(t * 1000)
        ret, pos, _ = sp.seek(ms)
        k = next((i for i, a in enumerate(audio) if a >= pos), None)
        out.append((min(ms, D), ret, pos, None if pos < fr[0] else (k * 1152 / 44.1 if k is not None else 'end')))
    return D, len(data), audio[0], out


def flac_case(cpu, pic, first, table, targets):
    data, start, fr = run_flac.build(pic, first, table)
    sp = E.Split(data, cpu)
    ctx = cpu.alloc(run_flac.FLAC_CTX); cpu.m.w32(ctx + 0x1c, sp.io)
    rc, _ = cpu.call(run_flac.FLAC_READ_HEADER, ctx, 0)
    assert rc == 0
    out = []
    for t in targets:
        v, _ = cpu.call(run_flac.FLAC_SEEK, ctx, 1, int(t * 1000), 0)
        pos = sp.pos
        k = next((s for o, s in fr if o + start >= pos), None)
        out.append((int(t * 1000), E.s32(v), pos, None if pos < start else
                    (k / 44.1 if k is not None else 'end')))
    return len(data), start, out


def emulate(stock, fixed, log):
    FR = 1152 / 44.1                                        # one MP3 frame, ms
    FF = 4608 / 44.1                                        # one FLAC frame of ffmpeg's encoder, ms
    targets = [0, 0.15, 0.3, 5] + list(range(10, 217, 7)) + [212, 216.5, 230]
    T = os.path.join(REPO, 'research', 'work', 'B19', 'tmp')
    res = {'stock': E.Cpu(img=stock), 'B19': E.Cpu(img=fixed)}
    errs = {}
    for kind in ('cbr_info', 'cbr_noxing', 'vbr_xing', 'vbri'):
        ref = None
        for tag in ('notag', 'small', 'mid', 'big'):
            p = os.path.join(T, f'{kind}_{tag}.mp3')
            for name, cpu in res.items():
                D, size, a0, out = mp3_case(cpu, p, targets)
                worst, bad, over = 0, [], []
                for ms, ret, pos, at in out:
                    if at is None or pos > size or at == 'end' and ms < D - 100: bad.append((ms, pos, at)); continue
                    if at == 'end': continue                   # a seek to the very end: the song ends
                    worst = max(worst, abs(at - ret))
                    # the TOC has 100 points (one per 1 % of the time, the byte position rounded to 1/256) and the
                    # offset is interpolated linearly in between, so a VBR file can be off by up to one step;
                    # stock does not interpolate after the last point (99 %): there it lands at the 99 % point
                    lim = {'vbri': 2 * FR, 'cbr_noxing': 150}.get(kind, 0.01 * D) + max(0, ret - 0.99 * D)   # cbr_noxing: the stock
                    # CBR formula (frame bytes x time / ms per frame, both from the first frames) drifts ~0.1 s
                    if ret < 201: lim = max(lim, 201)          # stock goes to the audio start under 201 ms
                    if abs(at - ret) > lim: over.append((ms, ret, at))
                if name == 'B19':
                    assert not bad, (p, bad[:3])                # never in a tag, never past the end
                    rel = [(o[2] - a0) for o in out]
                    if tag == 'notag': ref = rel
                    else:                                       # same audio frame as without a tag
                        d = max(abs(x - y) for x, y in zip(rel, ref))
                        assert d <= 420, (p, d)
                    assert not over, (p, over[:3])
                errs[(kind, tag, name)] = (worst, len(bad))
                log(f'{name:5s} {kind}_{tag}.mp3 ({size} bytes, audio at {a0}): worst |audio - clock| '
                    f'{worst / 1000:.2f} s over the seeks that land in the audio; {len(bad)} of {len(out)} land '
                    f'in the tag or past the end')
    # FLAC: the splitter seeks to a frame at or before the target (seek point, then interpolation or a search), so
    # the audio found there is not the clock even without metadata.  B19's claim: every file seeks exactly like the
    # same file with no picture (same offset from the first frame, same returned time), never into the metadata
    # (except the stock rewind to the file start for 0 ms) and never past the end or past the length.
    ref = {}
    for pic, first, table in ((0, 0, 1), (30_000, 0, 1), (7_900_000, 0, 1), (7_900_000, 1, 1), (0, 0, 0),
                              (30_000, 0, 0), (7_900_000, 0, 0)):
        for name, cpu in res.items():
            size, start, out = flac_case(cpu, pic, first, table, targets)
            worst, bad = 0, []
            for ms, ret, pos, at in out:
                if pos > size or ret > 217040 + FF or (at is None or at == 'end') and ms > 0:
                    bad.append((ms, pos, at, ret)); continue
                if isinstance(at, float): worst = max(worst, abs(at - ret))
            rel = [(ret, pos - start if pos else 0) for ms, ret, pos, at in out]
            if name == 'stock' and pic == 0:
                ref[('stock', table)] = rel
                ref[('stock worst', table)] = worst
                ref[('stock bad', table)] = {b[0] for b in bad if b[1] <= size}   # stock's own end quirk
            if name == 'B19':
                bad = [b for b in bad if not (b[0] in ref[('stock bad', table)] and b[1] <= size)]
                assert not bad, (pic, first, table, bad[:3])
                if pic == 0:
                    ref[table] = rel
                    for (r1, p1), (r2, p2) in zip(rel, ref[('stock', table)]):   # no change without metadata
                        if table: assert r1 == r2 and abs(p1 - p2) <= start, (table, r1, r2, p1, p2)
                        else: pass   # the estimate moves by the metadata size; checked by the precision below
                elif table:
                    assert rel == ref[table], (pic, first, table)
                if not table:   # the stock search's own precision without a picture (it ends near, not at, the target)
                    assert worst <= ref[('stock worst', 0)] + 1, (pic, worst)
            log(f'{name:5s} FLAC {"with" if table else "without"} a SEEKTABLE, {pic}-byte picture'
                f'{" before the SEEKTABLE" if first else ""} ({size} bytes, frames from {start}): worst '
                f'|audio - clock| {worst / 1000:.3f} s; {len(bad)} of {len(out)} land in the metadata or past '
                f'the end or return a time past the length' + ('; same as without a picture' if name == 'B19' and pic and table else ''))
    return errs


def main():
    player = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(REPO, 'research', 'work', 'B19')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    for va, want in STOCK.items():
        got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
        assert got == want, (hex(va), got)
    elf = ELFFile(open(player, 'rb'))
    ins = text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['id3tag_set_albumart']
    assert (z['st_value'], z['st_value'] + z['st_size']) == CAVE
    starts = {s['st_value'] for s in sym.values() if CAVE[0] <= s['st_value'] < CAVE[1]}
    g.check_dead(stock, ins, segs, CAVE[0], CAVE[1], starts)
    gotw = got_words(player)
    assert not check_got(ins, gotw, *CAVE), check_got(ins, gotw, *CAVE)
    # sites: no branch lands on a word whose role changes in a way a branch would break
    for t in (0x8b7fcc, 0x8b7fe8, 0x8b80bc, 0x8b8500, 0x8c4968, 0x8c3920):
        assert not [x for x in g.branch_targets(ins, t, t + 4, (0, 0))], hex(t)
    code, lab = gen_cave()
    log('cave ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda x: x[1]) if k.startswith('b19'))
        + f'; {len(code)} bytes at {CAVE[0]:#x}')
    ed = edits_of(lab) + [(CAVE[0], code, 'cave in the dead id3tag_set_albumart (no call, branch, address pair, GOT '
                           'entry or pointer reaches it): b19_mp3_scale, b19_mp3_toc, b19_mp3_vbri, b19_flac_table')]
    ov = overlaps(ed)
    assert not ov, ov
    log('overlap: none with src/mods.c, research/work/*/patch.json and the B1 lossy sites and cave')
    fixed = bytearray(stock)
    for va, new, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    fixed = bytes(fixed)
    for va, new, note in ed:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    if not os.path.exists(os.path.join(REPO, 'research/work/B19/tmp/vbri_big.mp3')):
        cwd = os.getcwd(); os.chdir(REPO); make_files.main(); os.chdir(cwd)
    cwd = os.getcwd(); os.chdir(REPO)
    try:
        emulate(stock, fixed, log)
    finally:
        os.chdir(cwd)
    spec = {'target': 'usr/project/bin/player', 'id': 'B19',
            'description': 'Seeking in MP3 and FLAC files lands where the clock says (large tags and pictures)',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, note in ed]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + B19 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
