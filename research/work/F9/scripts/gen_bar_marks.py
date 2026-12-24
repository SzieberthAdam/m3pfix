"""Build the F9 patch: the letters of the visible items highlighted on the letter bar, and a list-position slider at
the screen edge (FW1.1.1 player).

Usage: python -E -P gen_bar_marks.py <stock player> <out patch.json>

Stock right_bar_draw (0x69d6ec, the file adapter's draw hook, called by slv_draw as (slv, hdc, x offset, y offset))
draws quick_search_bar.png (20 x 678) at a fixed y of 77.  The lists start at about y 100, so the strip's top 22 px
lie over the title bar, which nobody repaints: the semi-transparent strip is blended again on every frame and the
RGB565 rounding turns that part green (the greenish box at '#').

The new body (in place) and its continuation in the dead show_draw_test (0x67f710, 684 bytes) and
show_linear_layout_test (0x67fe00, 492 bytes; no calls, no pointers) do the stock enable and dirty tests, then:
- bar_y = (767 - strip height) / 2 + 33 = 77, the stock position (F8 maps the finger to exactly that position);
- clr: the rows of the strip and slider column above the list are painted with the title bar background, so every
  frame starts from the same pixels;
- a green rounded box behind the strip slots from the letter of the first visible row to the letter of the last one;
  a row counts as visible when its middle is inside the list (top row ctx+0x1c at offset ctx+0x10, row height
  ctx+0x24); the sort codes are read as right_vertical_start does (data set ->0x3c count, ->0x38 code;
  ds_sort_code_key inlined: < 0xb9 is '#', else code >> 16; '#' -> 0, '*' -> 27, else key - 0x60);
- the strip at x 335 - 20 = 315, then a 1 px gap;
- the slider at x 336..339 with rounded ends: length = 678 * visible rows / items (at least 24 px), top = bar_y +
  min(first, range) * (678 - length) / range, range = count - slots + 1 (ctx+0x2c, ctx+0x30); none if the list does
  not scroll.
stop_if_fling (in the body's free space) replaces the unconditional stopping_timer call of slv_layout's end clamp, so
the strip stays visible at the end of the list while the finger is down.
"""
import hashlib, json, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BASE = 0x400000
BODY, BODY_SIZE = 0x69d6ec, 236
CAVE, CAVE_END = 0x67f710, 0x67f710 + 684          # dead show_draw_test
CAVE2, CAVE2_END = 0x67fe00, 0x67fe00 + 492        # dead show_linear_layout_test (no calls, no pointers)
TITLE_BG = (0x18, 0x18, 0x18)                      # the title bar background behind the strip's top
FB_DIRTY, FBWB, GET_COLOR, SETDCATTR, FILLBOX = 0x610e24, 0xac7df0, 0x42fd80, 0xac6c00, 0xac7de0
SLOTS, GLYPH_TOP = 28, 8
STRIP_RIGHT = 335                                   # the strip ends here; 1 px gap, then the slider (x 336..339)
STRIP_W = 20                                        # quick_search_bar.png width (the only theme)
POS_X, POS_W, POS_MIN, POS_RGB = 336, 4, 24, (0x83, 0xae, 0x83)   # #83AE83, 4 px, rounded ends
HL_RGB = (0x7a, 0xaa, 0x7a)   # shows as about (131, 174, 131) under the strip's 10 % white
STOPPING_TIMER, END_CLAMP_CALL = 0x694650, 0x693e94
LB_SITE = 0x69676c                                  # slv_enable_right_action_vertical: lw v0, 8(fp)
R = dict(zero=0, v0=2, v1=3, a0=4, a1=5, a2=6, a3=7, t0=8, t1=9, t2=10, t3=11, t4=12, t5=13, t6=14, t9=25,
         s0=16, s1=17, s2=18, s3=19, s4=20, s5=21, s6=22, sp=29, ra=31)
SAVED = ['s0', 's1', 's2', 's3', 's4', 's5', 's6']

BODY_PROG = [
    ('addiu', 'sp', 'sp', -64),
    ('sw', 'ra', 60, 'sp'),
] + [('sw', r, 24 + 4 * k, 'sp') for k, r in enumerate(SAVED)] + [
    ('move', 's0', 'a0'),                 # slv
    ('move', 's1', 'a1'),                 # hdc
    ('move', 's5', 'a3'),                 # y offset of the parent
    ('lw', 's3', 0x80, 'a0'),             # ctx
    ('lw', 't0', 0x80, 's3'),             # = slv_get_right_action_vertical_enable
    ('beqz', 't0', 'out'),
    ('lw', 't0', 0x90, 's0'),
    ('bnez', 't0', 'draw'),
    ('nop',),
    ('jal', FB_DIRTY),                    # view_group_get_win_fb_dirty(slv)
    ('move', 'a0', 's0'),
    ('beqz', 'v0', 'out'),
    ('nop',),
    'draw',
    ('lw', 't0', 0, 's3'),                # adapter
    ('lw', 's2', 0x38, 't0'),             # file adapter data
    ('lw', 't2', 0x3a4, 's2'), ('li', 't1', 767), ('subu', 't1', 't1', 't2'), ('sra', 't1', 't1', 1),
    ('addiu', 's4', 't1', 33),            # bar_y = (767 - h) / 2 + 33 = 77, the stock position
    ('j', 'clr'),
    ('nop',),
    'out',
    ('lw', 'ra', 60, 'sp'),
] + [('lw', r, 24 + 4 * k, 'sp') for k, r in enumerate(SAVED)] + [
    ('jr', 'ra'),
    ('addiu', 'sp', 'sp', 64),

    # stop_if_fling(a0 = slv): slv_layout's end clamp called stopping_timer (which also clears the
    # strip's visible flag ctx+0x90) unconditionally, so the strip vanished as soon as the list
    # reached its end, even under the finger; the top clamp stops only a running fling (ctx+0x38).
    'stop_if_fling',
    ('lw', 't0', 0x80, 'a0'),
    ('lw', 't0', 0x38, 't0'),
    ('beqz', 't0', 'sif_ret'),
    ('nop',),
    ('j', STOPPING_TIMER),                # tail call, returns to slv_layout
    ('nop',),
    'sif_ret',
    ('jr', 'ra'),
    ('nop',),
]

# redraw (the Slider block, 2026-12-24): while the finger drags, the list also draws with only some rows dirty
# (neither slv+0x90 nor the window framebuffer); those rows blit over the slider column, and the stock test sent such
# a draw to `out`, so the slider was missing in those frames and flickered.  The slider is opaque and may be drawn
# again over itself, so the test's `beqz v0, out` (GATE) goes here instead: bar_y and the adapter data as at `draw`,
# then the slider only (no title-bar clear, no highlight, no strip: the strip is semi-transparent).  In the 40 free
# bytes after the body (factory, no longer reached); m3pfix writes GATE and REDRAW with F9 as part of the Slider block.
GATE, REDRAW = 0x69d73c, 0x69d7b0
REDRAW_PROG = [
    'redraw',
    ('lw', 't0', 0, 's3'),
    ('lw', 's2', 0x38, 't0'),
    ('lw', 't2', 0x3a4, 's2'), ('li', 't1', 767), ('subu', 't1', 't1', 't2'), ('sra', 't1', 't1', 1),
    ('j', 'slider'),
    ('addiu', 's4', 't1', 33),
]

CAVE2_PROG = [
    # clr: the strip starts at y 77, but the list (which repaints its own area every frame) starts
    # lower, so the strip's top lies over the title bar, which nobody repaints; its semi-transparent
    # white was blended again on every frame and the RGB565 rounding turned the area green (the
    # "stuck box" at '#', stronger the longer one drags). Paint that part with the title bar
    # background first, so every frame starts from the same pixels.
    'clr',
    ('lw', 't0', 4, 's0'), ('addu', 't0', 't0', 's5'),   # list top on screen (slv+4 + y offset)
    ('subu', 's6', 't0', 's4'),           # strip rows above the list
    ('blez', 's6', 'clr_done'),
    ('nop',),
    ('li', 'a0', TITLE_BG[0]), ('li', 'a1', TITLE_BG[1]), ('jal', GET_COLOR), ('li', 'a2', TITLE_BG[2]),
    ('move', 'a0', 's1'), ('li', 'a1', 2), ('jal', SETDCATTR), ('move', 'a2', 'v0'),
    ('move', 'a0', 's1'), ('li', 'a1', STRIP_RIGHT - STRIP_W), ('move', 'a2', 's4'),
    ('li', 'a3', POS_X + POS_W - (STRIP_RIGHT - STRIP_W)),   # strip, gap and slider column
    ('jal', FILLBOX), ('sw', 's6', 16, 'sp'),
    'clr_done',
    ('j', 'hl'),
    ('nop',),

    # slot_of(a1 = row index) -> v0 = strip slot 0..27 of the row's sort key, or -1 if there are no
    # items; the index is clamped to the items. Uses s2 (adapter data); keeps the s registers.
    'slot_of',
    ('addiu', 'sp', 'sp', -24),
    ('sw', 'ra', 20, 'sp'),
    ('sw', 'a1', 16, 'sp'),
    ('lw', 'a0', 4, 's2'),
    ('lw', 't9', 0x3c, 'a0'), ('jalr', 't9'), ('nop',),   # item count
    ('blez', 'v0', 'so_none'),
    ('lw', 'a1', 16, 'sp'),
    ('slt', 't0', 'a1', 'v0'), ('addiu', 't1', 'v0', -1), ('movz', 'a1', 't1', 't0'),  # idx < count
    ('slti', 't0', 'a1', 0), ('movn', 'a1', 'zero', 't0'),
    ('lw', 'a0', 4, 's2'),
    ('lw', 't9', 0x38, 'a0'), ('jalr', 't9'), ('nop',),   # sort code
    ('slti', 't0', 'v0', 0xb9), ('sra', 't1', 'v0', 16), ('andi', 't1', 't1', 0xff),
    ('li', 't2', 0x23), ('movn', 't1', 't2', 't0'),      # ds_sort_code_key
    ('addiu', 'v0', 't1', -0x60),
    ('li', 't3', SLOTS - 1), ('addiu', 't2', 'v0', 0x60 - 0x2a), ('movz', 'v0', 't3', 't2'),  # '*'
    ('slti', 't2', 'v0', 0), ('movn', 'v0', 'zero', 't2'),
    ('slti', 't2', 'v0', SLOTS), ('movz', 'v0', 't3', 't2'),
    ('b', 'so_ret'),
    ('nop',),
    'so_none',
    ('li', 'v0', -1),
    'so_ret',
    ('lw', 'ra', 20, 'sp'),
    ('jr', 'ra'),
    ('addiu', 'sp', 'sp', 24),
]

CAVE_PROG = [
    'hl',
    # letter highlight: slot of the first and of the last visible row. A row counts as visible
    # when its middle is inside the list. Row ctx+0x1c starts at ctx+0x10 (-row height < off <= 0)
    # below the list top, the next rows follow every ctx+0x24 px.
    ('lw', 't2', 0x24, 's3'),             # row height
    ('blez', 't2', 'strip'),
    ('sra', 't3', 't2', 1),               # delay: half a row
    ('lw', 't0', 0x10, 's3'),             # top row offset
    ('addu', 't1', 't0', 't3'),
    ('slti', 't4', 't1', 0),              # 1 if the top row's middle is above the list
    ('lw', 'a1', 0x1c, 's3'),
    ('jal', 'slot_of'),
    ('addu', 'a1', 'a1', 't4'),
    ('bltz', 'v0', 'strip'),              # no items
    ('move', 's6', 'v0'),
    ('lw', 't2', 0x24, 's3'), ('sra', 't3', 't2', 1), ('lw', 't0', 0x10, 's3'),
    ('lw', 't4', 4, 's0'), ('lw', 't1', 0xc, 's0'), ('subu', 't1', 't1', 't4'),   # list height
    ('subu', 't1', 't1', 't0'), ('subu', 't1', 't1', 't3'), ('addiu', 't1', 't1', -1),
    ('divu', 't1', 't2'), ('mflo', 't1'),  # last row whose middle is inside the list, from the top row
    ('lw', 'a1', 0x1c, 's3'),
    ('jal', 'slot_of'),
    ('addu', 'a1', 'a1', 't1'),
    ('slt', 't0', 'v0', 's6'), ('movn', 'v0', 's6', 't0'),                       # last >= first
    # box from the top of the first slot to the bottom of the last; slot 0 starts at the strip top,
    # and the end is clamped to the strip bottom
    ('sll', 't2', 'v0', 3), ('sll', 't1', 'v0', 4), ('addu', 't1', 't1', 't2'), ('addiu', 't1', 't1', GLYPH_TOP + 24),
    ('lw', 't2', 0x3a4, 's2'), ('slt', 't3', 't2', 't1'), ('movn', 't1', 't2', 't3'),
    ('sll', 't2', 's6', 3), ('sll', 't3', 's6', 4), ('addu', 't3', 't3', 't2'), ('addiu', 't3', 't3', GLYPH_TOP),
    ('movz', 't3', 'zero', 's6'),
    ('subu', 's5', 't1', 't3'),           # box height
    ('addu', 's6', 't3', 's4'),           # box top on screen
    ('li', 'a0', HL_RGB[0]), ('li', 'a1', HL_RGB[1]), ('jal', GET_COLOR), ('li', 'a2', HL_RGB[2]),
    ('move', 'a0', 's1'), ('li', 'a1', 2), ('jal', SETDCATTR), ('move', 'a2', 'v0'),   # brush colour
] + [ins for d in (2, 1, 0) for ins in (      # rounded corners like the strip: rows inset 2, 1, then 0
    ('li', 'a1', STRIP_RIGHT - STRIP_W + d), ('li', 'a3', STRIP_W - 2 * d),
    ('move', 'a0', 's1'), ('addiu', 'a2', 's6', 2 - d),
    ('addiu', 't0', 's5', -2 * (2 - d)), ('sw', 't0', 16, 'sp'),
    ('jal', FILLBOX), ('nop',),
)] + [
    'strip',
    ('lw', 'a3', 0x3a0, 's2'), ('lw', 't1', 0x3a4, 's2'),
    ('li', 't2', STRIP_RIGHT), ('subu', 'a1', 't2', 'a3'),
    ('move', 'a2', 's4'),
    ('sw', 't1', 16, 'sp'),
    ('addiu', 't0', 's2', 0x398), ('sw', 't0', 20, 'sp'),
    ('jal', FBWB),                        # FillBoxWithBitmap(hdc, 315, bar_y, w, h, &bmp)
    ('move', 'a0', 's1'),
    # slider: length = track * visible rows / items, position by the first visible row
    'slider',                             # its first word is the slider switch: j done (no slider)
    ('lw', 't0', 0x2c, 's3'), ('lw', 't1', 0x30, 's3'),
    ('subu', 't0', 't0', 't1'), ('addiu', 't0', 't0', 1),   # range = count - slots + 1
    ('blez', 't0', 'done'),
    ('nop',),
    ('lw', 't1', 4, 's0'), ('lw', 't2', 0xc, 's0'), ('subu', 't2', 't2', 't1'),   # list height
    ('lw', 't3', 0x24, 's3'),             # row height
    ('blez', 't3', 'done'),
    ('nop',),
    ('divu', 't2', 't3'), ('mflo', 't2'),  # visible rows
    ('lw', 't3', 0x2c, 's3'),             # items (> 0 here, since range > 0)
    ('lw', 't4', 0x3a4, 's2'),            # track = strip height
    ('mul', 't2', 't2', 't4'), ('divu', 't2', 't3'), ('mflo', 't2'),
    ('slti', 't5', 't2', POS_MIN), ('li', 't6', POS_MIN), ('movn', 't2', 't6', 't5'),
    ('slt', 't5', 't4', 't2'), ('movn', 't2', 't4', 't5'),
    ('move', 's5', 't2'),                 # slider length
    ('lw', 't1', 0x1c, 's3'),
    ('slt', 't5', 't0', 't1'), ('movn', 't1', 't0', 't5'),
    ('slti', 't5', 't1', 0), ('movn', 't1', 'zero', 't5'),
    ('subu', 't4', 't4', 't2'),
    ('mul', 't1', 't1', 't4'), ('divu', 't1', 't0'), ('mflo', 't1'),
    ('addu', 's6', 't1', 's4'),           # slider top
    ('li', 'a0', POS_RGB[0]), ('li', 'a1', POS_RGB[1]), ('jal', GET_COLOR), ('li', 'a2', POS_RGB[2]),
    ('move', 'a0', 's1'), ('li', 'a1', 2), ('jal', SETDCATTR), ('move', 'a2', 'v0'),
    ('move', 'a0', 's1'), ('li', 'a1', POS_X + 1), ('move', 'a2', 's6'), ('li', 'a3', POS_W - 2),
    ('jal', FILLBOX), ('sw', 's5', 16, 'sp'),                                     # rounded ends: " ## "
    ('move', 'a0', 's1'), ('li', 'a1', POS_X), ('addiu', 'a2', 's6', 1), ('li', 'a3', POS_W),
    ('addiu', 't0', 's5', -2), ('jal', FILLBOX), ('sw', 't0', 16, 'sp'),          # body "####"
    'done',
    ('j', 'out'),
    ('nop',),


]


def assemble(chunks):
    labels = {}
    for base, prog in chunks:
        pc = base
        for it in prog:
            if isinstance(it, str): labels[it] = pc
            else: pc += 4
    outs = []
    for base, prog in chunks:
        out, pc = bytearray(), base

        def i_type(op, rs, rt, imm): return op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff)

        def br(op, rs, rt, lab):
            off = (labels[lab] - (pc + 4)) >> 2
            assert -0x8000 <= off < 0x8000, lab
            return i_type(op, rs, rt, off)

        def jt(op, tgt):
            tgt = labels[tgt] if isinstance(tgt, str) else tgt
            assert (tgt & 0xf0000000) == (pc & 0xf0000000)
            return op << 26 | (tgt >> 2) & 0x03ffffff

        for it in prog:
            if isinstance(it, str): continue
            m, a = it[0], it[1:]
            if m == 'nop': w = 0
            elif m == 'move': w = R[a[1]] << 21 | R[a[0]] << 11 | 0x21
            elif m == 'addu': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x21
            elif m == 'subu': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x23
            elif m == 'slt': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x2a
            elif m == 'movz': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x0a
            elif m == 'movn': w = R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x0b
            elif m == 'mul': w = 0x1c << 26 | R[a[1]] << 21 | R[a[2]] << 16 | R[a[0]] << 11 | 0x02
            elif m == 'divu': w = R[a[0]] << 21 | R[a[1]] << 16 | 0x1b
            elif m == 'mflo': w = R[a[0]] << 11 | 0x12
            elif m == 'sll': w = R[a[1]] << 16 | R[a[0]] << 11 | a[2] << 6
            elif m == 'srl': w = R[a[1]] << 16 | R[a[0]] << 11 | a[2] << 6 | 0x02
            elif m == 'sra': w = R[a[1]] << 16 | R[a[0]] << 11 | a[2] << 6 | 0x03
            elif m == 'jr': w = R[a[0]] << 21 | 0x08
            elif m == 'jalr': w = R[a[0]] << 21 | 31 << 11 | 0x09
            elif m == 'li': w = i_type(0x09, 'zero', a[0], a[1])
            elif m == 'addiu': w = i_type(0x09, a[1], a[0], a[2])
            elif m == 'slti': w = i_type(0x0a, a[1], a[0], a[2])
            elif m == 'andi': w = i_type(0x0c, a[1], a[0], a[2])
            elif m == 'lw': w = i_type(0x23, a[2], a[0], a[1])
            elif m == 'sw': w = i_type(0x2b, a[2], a[0], a[1])
            elif m == 'beqz': w = br(0x04, a[0], 'zero', a[1])
            elif m == 'bnez': w = br(0x05, a[0], 'zero', a[1])
            elif m == 'b': w = br(0x04, 'zero', 'zero', a[0])
            elif m == 'blez': w = br(0x06, a[0], 'zero', a[1])
            elif m == 'bltz': w = br(0x01, a[0], 'zero', a[1])   # REGIMM, rt = 0 is BLTZ
            elif m == 'j': w = jt(0x02, a[0])
            elif m == 'jal': w = jt(0x03, a[0])
            else: raise ValueError(m)
            out += w.to_bytes(4, 'little')
            pc += 4
        outs.append(bytes(out))
    return outs


def dis(b, va):
    return [f'{x.mnemonic} {x.op_str}'.strip() for x in Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN).disasm(b, va)]


def asm1(ins):
    return assemble([(LB_SITE, [ins])])[0]


def emulate(code_at, mem, args, stubs):
    """Run from BODY with call stubs; returns the list of (function, args) calls."""
    reg = [0] * 32
    reg[4], reg[5], reg[6], reg[7] = args
    reg[29], reg[31] = 0x7fff0000, 0xdead0000
    for r in range(16, 24): reg[r] = 0x5a5a0000 + r
    saved = reg[16:24]
    lo, calls = 0, []
    pc, npc = BODY, BODY + 4
    s = lambda x: x - (1 << 32) if x & 0x80000000 else x
    for _ in range(100000):
        if pc in stubs:
            sp = reg[29]
            a = (reg[4], reg[5], reg[6], reg[7], mem.get(sp + 16), mem.get(sp + 20))
            calls.append((stubs[pc][0], a))
            reg[2] = stubs[pc][1](a) & 0xffffffff
            for r in (8, 9, 10, 11, 12, 25, 3, 4, 5, 6, 7): reg[r] = 0xbad0bad0
            pc, npc = reg[31], reg[31] + 4
            continue
        if pc == 0xdead0000:
            assert reg[16:24] == saved and reg[29] == 0x7fff0000, 'callee-saved registers or sp not restored'
            return calls
        w = code_at(pc)
        op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt, dst, val = npc + 4, None, None
        if op == 0:
            if f == 0x21: dst, val = rd, (reg[rs] + reg[rt]) & 0xffffffff
            elif f == 0x23: dst, val = rd, (reg[rs] - reg[rt]) & 0xffffffff
            elif f == 0x2a: dst, val = rd, int(s(reg[rs]) < s(reg[rt]))
            elif f == 0x0a: dst, val = (rd, reg[rs]) if reg[rt] == 0 else (None, None)
            elif f == 0x0b: dst, val = (rd, reg[rs]) if reg[rt] != 0 else (None, None)
            elif f == 0x1b: lo = reg[rs] // reg[rt]
            elif f == 0x12: dst, val = rd, lo
            elif f == 0x00: dst, val = rd, (reg[rt] << sa) & 0xffffffff
            elif f == 0x03: dst, val = rd, (s(reg[rt]) >> sa) & 0xffffffff
            elif f == 0x08: nxt = reg[rs]
            elif f == 0x09: dst, val, nxt = 31, pc + 8, reg[rs]
            else: raise ValueError(hex(w))
        elif op == 0x1c and f == 2: dst, val = rd, (s(reg[rs]) * s(reg[rt])) & 0xffffffff
        elif op == 0x09: dst, val = rt, (reg[rs] + simm) & 0xffffffff
        elif op == 0x0a: dst, val = rt, int(s(reg[rs]) < simm)
        elif op == 0x0c: dst, val = rt, reg[rs] & imm
        elif op == 0x23: dst, val = rt, mem.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 0x2b: mem[(reg[rs] + simm) & 0xffffffff] = reg[rt]
        elif op in (4, 5, 6) or (op == 1 and rt == 0):
            t = {4: reg[rs] == reg[rt], 5: reg[rs] != reg[rt], 6: s(reg[rs]) <= 0, 1: s(reg[rs]) < 0}[op]
            if t: nxt = npc + (simm << 2)
        elif op in (2, 3):
            if op == 3: dst, val = 31, pc + 8
            nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
        else: raise ValueError(hex(w))
        if dst: reg[dst] = val
        pc, npc = npc, nxt
    raise RuntimeError('no return')


def emulate_from(code_at, mem, entry, stubs):
    reg = [0] * 32
    reg[4], reg[29], reg[31] = 0x1000, 0x7fff0000, 0xdead0000
    calls = []
    pc, npc = entry, entry + 4
    for _ in range(1000):
        if pc in stubs:
            calls.append((stubs[pc][0], reg[4])); pc, npc = reg[31], reg[31] + 4; continue
        if pc == 0xdead0000: return calls
        w = code_at(pc)
        op, rs, rt, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w & 63
        imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
        nxt = npc + 4
        if op == 0x23: reg[rt] = mem.get((reg[rs] + simm) & 0xffffffff, 0)
        elif op == 4:
            if reg[rs] == reg[rt]: nxt = npc + (simm << 2)
        elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
        elif op == 0 and f == 8: nxt = reg[rs]
        elif w == 0: pass
        else: raise ValueError(hex(w))
        pc, npc = npc, nxt
    raise RuntimeError('no return')


def key_code(ch):
    return 0xb8 if ch == '#' else 0x2a << 16 if ch == '*' else ord(ch) << 16 | 0x1234


def slot(ch):
    return 0 if ch == '#' else 27 if ch == '*' else min(max(ord(ch) - 0x60, 0), 27)


def check(body, cave, cave2, hl=True, bar=True, slider=True, redraw=None):
    def code_at(pc):
        if BODY <= pc < BODY + len(body): k, c = pc - BODY, body
        elif CAVE <= pc < CAVE + len(cave): k, c = pc - CAVE, cave
        elif CAVE2 <= pc < CAVE2 + len(cave2): k, c = pc - CAVE2, cave2
        elif redraw and REDRAW <= pc < REDRAW + len(redraw): k, c = pc - REDRAW, redraw
        else: raise RuntimeError(f'pc {pc:#x} outside the patch')
        return int.from_bytes(c[k:k + 4], 'little')

    n = 0
    names = '#aabbcdmmrssssttz*'   # sorted first letters of the items
    for enable in (0, 1):
        for dirty in (0, 1):
            for top, bottom, yoff, rowh, first, count, slots, toff in [
                    (0, 700, 100, 76, 0, len(names), 11, 0), (0, 700, 100, 76, 6, len(names), 11, -10),
                    (0, 700, 100, 76, 8, len(names), 11, -38), (0, 700, 100, 76, 9, len(names), 11, -39),
                    (20, 620, 80, 60, 3, len(names), 12, -59), (0, 700, 100, 76, 0, 3, 11, 0),
                    (0, 700, 100, 76, 0, 0, 11, 0), (0, 600, 100, 76, 2, len(names), 9, -50),
                    (0, 700, 100, 76, 1, len(names), 11, -70), (0, 700, 100, 76, 4, len(names), 11, -20)]:
                slv, ctx, adapter, data, ds = 0x1000, 0x2000, 0x3000, 0x4000, 0x5000
                mem = {slv + 4: top, slv + 0xc: bottom, slv + 0x80: ctx, slv + 0x90: 0, ctx: adapter,
                       ctx + 0x80: enable, ctx + 0x2c: count, ctx + 0x30: slots, ctx + 0x1c: first,
                       ctx + 0x10: toff & 0xffffffff,
                       ctx + 0x24: rowh, adapter + 0x38: data, data + 0x3a0: 20, data + 0x3a4: 678,
                       data + 4: ds, ds + 0x3c: 0xf00, ds + 0x38: 0xf04}
                stubs = {FB_DIRTY: ('dirty', lambda a: dirty), FBWB: ('fbwb', lambda a: 0),
                         GET_COLOR: ('color', lambda a: a[0] << 16 | a[1] << 8 | a[2]),
                         SETDCATTR: ('attr', lambda a: 0), FILLBOX: ('fill', lambda a: 0),
                         0xf00: ('count', lambda a: count),
                         0xf04: ('code', lambda a: key_code(names[a[1]]))}
                calls = emulate(code_at, mem, (slv, 0x777, 0, yoff), stubs)
                got = [c[0] for c in calls]
                if not enable:
                    assert got == [], got
                elif not dirty and not redraw:
                    assert got == ['dirty'], got
                elif not dirty:
                    h = bottom - top
                    rng = count - slots + 1
                    exp = ['dirty'] + (['color', 'attr', 'fill', 'fill'] if slider and rng > 0 and rowh > 0 else [])
                    assert got == exp, (got, exp)
                    if len(got) > 1:
                        bar_y = (767 - 678) // 2 + 33
                        ln = min(max(678 * (h // rowh) // count, POS_MIN), 678)
                        y = bar_y + min(max(first, 0), rng) * (678 - ln) // rng
                        fills = [c[1][:5] for c in calls if c[0] == 'fill']
                        assert fills == [(0x777, POS_X + 1, y, POS_W - 2, ln), (0x777, POS_X, y + 1, POS_W, ln - 2)], fills
                else:
                    h = bottom - top
                    bar_y = (767 - 678) // 2 + 33
                    exp_fills = []
                    above = top + yoff - bar_y
                    if above > 0:
                        exp_fills.append((0x777, 315, bar_y, 25, above))
                    if count > 0 and hl and bar:
                        k0 = 1 if toff + rowh // 2 < 0 else 0
                        k1 = (h - toff - rowh // 2 - 1) // rowh
                        s1 = slot(names[min(first + k0, count - 1)])
                        s2 = max(slot(names[min(max(first + k1, 0), count - 1)]), s1)
                        top_off = 0 if s1 == 0 else 8 + 24 * s1
                        bot_off = min(8 + 24 * (s2 + 1), 678)
                        for d in (2, 1, 0):
                            exp_fills.append((0x777, 315 + d, bar_y + top_off + 2 - d, 20 - 2 * d,
                                              bot_off - top_off - 2 * (2 - d)))
                    fb = [c[1] for c in calls if c[0] == 'fbwb']
                    assert fb == ([(0x777, 315, bar_y, 20, 678, data + 0x398)] if bar else []), fb
                    rng = count - slots + 1
                    if rng > 0 and slider:
                        ln = min(max(678 * (h // rowh) // count, POS_MIN), 678)
                        y = bar_y + min(max(first, 0), rng) * (678 - ln) // rng
                        exp_fills.append((0x777, POS_X + 1, y, POS_W - 2, ln))
                        exp_fills.append((0x777, POS_X, y + 1, POS_W, ln - 2))
                    fills = [c[1][:5] for c in calls if c[0] == 'fill']
                    assert fills == exp_fills, (fills, exp_fills)
                    order = [c[0] for c in calls if c[0] in ('fill', 'fbwb')]
                    if count > 0 and hl and bar:
                        n_hl = 4 if above > 0 else 3
                        assert order[:n_hl + 1] == ['fill'] * n_hl + ['fbwb'], order   # clear and highlight under the strip
                    colors = [c[1][:3] for c in calls if c[0] == 'color']
                    assert colors == ([TITLE_BG] if above > 0 else []) + ([HL_RGB] if count > 0 and hl and bar else []) + ([POS_RGB] if rng > 0 and slider else []), colors
                n += 1
    return n


def main():
    player, out = sys.argv[1], sys.argv[2]
    img = open(player, 'rb').read()
    body, cave, cave2 = assemble([(BODY, BODY_PROG), (CAVE, CAVE_PROG), (CAVE2, CAVE2_PROG)])
    assert len(body) <= BODY_SIZE and CAVE + len(cave) <= CAVE_END and CAVE2 + len(cave2) <= CAVE2_END, (len(body), len(cave), len(cave2))
    assert img[BODY - BASE:BODY - BASE + 8] == bytes.fromhex('d0ffbd272c00bfaf'), 'not the stock right_bar_draw'
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    for base, c in ((BODY, body), (CAVE, cave), (CAVE2, cave2)):
        print(f'== {base:#x} ({len(c)} bytes)')
        for ins in md.disasm(c, base):
            print(f'  {ins.address:x}: {ins.bytes.hex()}  {ins.mnemonic:7} {ins.op_str}')
    print(f'{check(body, cave, cave2)} emulated cases OK')
    labels = {}
    for base, prog in ((BODY, BODY_PROG), (CAVE, CAVE_PROG), (CAVE2, CAVE2_PROG)):
        pc = base
        for it in prog:
            if isinstance(it, str): labels[it] = pc
            else: pc += 4
    # the switches (the Slider block of m3pfix): clr's last jump (SW) goes to the highlight, the strip, the slider or
    # the end; the slider's first word (SK) is itself or j done.  Letter bar off is SW to the slider or the end, with
    # the letter-bar lists' right-edge touch mode left off (LB, below).
    j = lambda lab: (0x08000000 | labels[lab] >> 2).to_bytes(4, 'little')
    sw, sk = labels['clr_done'], labels['slider']
    k, k2 = sw - CAVE2, sk - CAVE
    j_hl, j_strip, j_slider, j_done = j('hl'), j('strip'), j('slider'), j('done')
    assert cave2[k:k + 4] == j_hl
    sk_on = cave[k2:k2 + 4]
    assert dis(sk_on, sk) == ['lw $t0, 0x2c($s3)'] and dis(cave[k2 + 4:k2 + 8], sk + 4) == ['lw $t1, 0x30($s3)']
    for bar in (True, False):
        for hl in ((True, False) if bar else (False,)):
            for slider in (True, False):
                w_sw = (j_hl if hl else j_strip) if bar else (j_slider if slider else j_done)
                w_sk = sk_on if slider else j_done
                c2 = cave2[:k] + w_sw + cave2[k + 4:]
                c1 = cave[:k2] + w_sk + cave[k2 + 4:]
                n = check(body, c1, c2, hl=hl, bar=bar, slider=slider)
                print(f'{n} emulated cases OK: letter bar {"on" if bar else "off"}, highlight {"on" if hl else "off"}, '
                      f'slider {"on" if slider else "off"}')
    # LB: slv_enable_right_action_vertical (0x69674c) is called by exactly the letter-bar lists (album, artist,
    # genre, song list, file browser), after slv_enable_rigth_action; ctx+0x5c turns on the right-edge touch mode
    # (on_list_view_touch_event 0x6949b0: a touch down within 15 px of the right edge) and the big letter
    # (slv_draw 0x69358c).  With the letter bar off its reload of ctx (lw v0, 8(fp)) becomes sw zero, 0x5c(v0):
    # v0 is already ctx there, ctx+0x80 is still stored, so right_bar_draw still runs (the slider), but the right edge
    # scrolls the list like the rest of it.
    lb = LB_SITE - BASE
    assert dis(img[lb - 8:lb + 12], LB_SITE - 8) == ['lw $v0, 0x80($v0)', 'sw $v0, 8($fp)', 'lw $v0, 8($fp)',
                                                     'lw $v1, 0x1c($fp)', 'sw $v1, 0x80($v0)'], 'not the stock enable'
    lb_off = asm1(('sw', 'zero', 0x5c, 'v0'))
    assert dis(lb_off, LB_SITE) == ['sw $zero, 0x5c($v0)']
    print('letter bar off word: ok')
    # GATE and REDRAW: the slider also in the draws with only some rows dirty
    assert len(body) == REDRAW - BODY and REDRAW + 40 == BODY + BODY_SIZE
    allc = [(BODY, BODY_PROG), (CAVE, CAVE_PROG), (CAVE2, CAVE2_PROG), (REDRAW, REDRAW_PROG)]
    red = assemble(allc)[3]
    assert len(red) <= 40, len(red)
    gate_new = assemble(allc + [(GATE, [('beqz', 'v0', 'redraw')])])[4]
    gk = GATE - BODY
    assert dis(body[gk:gk + 4], GATE) == [f'beqz $v0, {labels["out"]:#x}'], dis(body[gk:gk + 4], GATE)
    assert dis(body[gk - 8:gk], GATE - 8) == ['jal 0x610e24', 'move $a0, $s0']
    body_r = body[:gk] + gate_new + body[gk + 4:]
    for bar in (True, False):
        for hl in ((True, False) if bar else (False,)):
            for slider in (True, False):
                w_sw = (j_hl if hl else j_strip) if bar else (j_slider if slider else j_done)
                c2 = cave2[:k] + w_sw + cave2[k + 4:]
                c1 = cave[:k2] + (sk_on if slider else j_done) + cave[k2 + 4:]
                n = check(body_r, c1, c2, hl=hl, bar=bar, slider=slider, redraw=red)
                print(f'{n} emulated cases OK with the slider redraw: letter bar {"on" if bar else "off"}, highlight '
                      f'{"on" if hl else "off"}, slider {"on" if slider else "off"}')
    sif = labels['stop_if_fling']
    for fl in (0, 1):
        mem = {0x1000 + 0x80: 0x2000, 0x2000 + 0x38: fl}
        calls = emulate_from(lambda p: int.from_bytes(body[p - BODY:p - BODY + 4], 'little'), mem, sif,
                             {STOPPING_TIMER: ('stop', lambda a: 0)})
        assert [c[0] for c in calls] == (['stop'] if fl else []), (fl, calls)
    print('stop_if_fling OK')
    off = END_CLAMP_CALL - BASE
    assert img[off:off + 4] == (0x0c000000 | STOPPING_TIMER >> 2).to_bytes(4, 'little'), 'not jal stopping_timer'
    assert img[off - 4:off] == bytes.fromhex('5800c48f'), 'not lw $a0,0x58($fp) before it'
    jal_new = (0x0c000000 | sif >> 2).to_bytes(4, 'little')
    new, edits = bytearray(img), []
    edits.append({'va': hex(END_CLAMP_CALL), 'file_offset': hex(off), 'orig': img[off:off + 4].hex(), 'new': jal_new.hex(),
                  'note': f'slv_layout end clamp: jal stop_if_fling {sif:#x} (was: jal stopping_timer)'})
    new[off:off + 4] = jal_new
    for base, c, note in ((BODY, body, f'new right_bar_draw body, {len(body)} of {BODY_SIZE} bytes'),
                          (CAVE, cave, f'highlight, strip, slider and slot_of, in dead show_draw_test ({len(cave)} of 684 bytes)'),
                          (CAVE2, cave2, f'title-bar clear, in dead show_linear_layout_test ({len(cave2)} of 492 bytes)')):
        off = base - BASE
        edits.append({'va': hex(base), 'file_offset': hex(off), 'orig': img[off:off + len(c)].hex(), 'new': c.hex(),
                      'note': note})
        new[off:off + len(c)] = c
    json.dump({'target': 'usr/project/bin/player', 'id': 'F9',
               'description': 'List letter bar: inside the list, letters of the visible items highlighted '
                              '(rounded, original green), #83AE83 proportional slider at the screen edge, strip at its stock place',
               'stock_md5': hashlib.md5(img).hexdigest(), 'patched_md5': hashlib.md5(new).hexdigest(),
               'switches': {
                   'SW': {'va': hex(sw), 'file_offset': hex(sw - BASE), 'hl': j_hl.hex(), 'strip': j_strip.hex(),
                          'slider': j_slider.hex(), 'done': j_done.hex(),
                          'note': 'clr_done: j hl (as written), j strip (no highlight), j slider (no letter bar), '
                                  'j done (neither letter bar nor slider)'},
                   'SK': {'va': hex(sk), 'file_offset': hex(sk - BASE), 'on': sk_on.hex(), 'off': j_done.hex(),
                          'note': 'the slider\'s first word, or j done (no slider)'},
                   'LB': {'va': hex(LB_SITE), 'file_offset': hex(LB_SITE - BASE), 'on': img[lb:lb + 4].hex(),
                          'off': lb_off.hex(),
                          'note': 'slv_enable_right_action_vertical: lw v0, 8(fp) (stock), or sw zero, 0x5c(v0): '
                                  'the letter-bar lists without the right-edge touch mode (letter bar off)'},
                   'GATE': {'va': hex(GATE), 'file_offset': hex(GATE - BASE), 'on': body[gk:gk + 4].hex(),
                            'redraw': gate_new.hex(),
                            'note': 'the body\'s test after view_group_get_win_fb_dirty: beqz v0, out (as F9 writes it), '
                                    'or beqz v0, redraw (the slider also in draws with only some rows dirty)'},
                   'REDRAW': {'va': hex(REDRAW), 'file_offset': hex(REDRAW - BASE),
                              'orig': img[REDRAW - BASE:REDRAW - BASE + len(red)].hex(), 'new': red.hex(),
                              'note': 'redraw: bar_y and the adapter data, then j slider (with GATE; factory without it)'}},
               'edits': edits}, open(out, 'w'), indent=2)
    print('wrote', out, hashlib.md5(new).hexdigest())


if __name__ == '__main__':
    main()
