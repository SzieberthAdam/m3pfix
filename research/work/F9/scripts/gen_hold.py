"""Build the slider hold of m3pfix's Slider block (F9, research/investigations/F9.md): the letter bar and the position
slider stay on the screen for a set time after the list stops, instead of vanishing at the end of a fling and at
every new touch (FW1.1.1 player).

Usage (repository root): python -E -P research/work/F9/scripts/gen_hold.py [<stock player>] [<out json>]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/F9/hold.json.

Stock: the strip and the slider are drawn while ctx+0x90 is set (ctx = slv+0x80).  The touch handler sets it on a
vertical move and at the start of a fling; stopping_timer (0x694650) clears it, marks the window framebuffer dirty
(the next draw repaints the list without them) and cancels the list's timer.  stopping_timer runs at the end of a
fling (scroll_callback), at a touch down during a fling, at the list's clamps during a fling and at the end of an
anchor scroll.  After a drag without a fling nothing clears ctx+0x90, so they stay.  While one flicks the list again
and again, each new touch makes them vanish until the finger moves: they flicker.

The hold (HOLD_TICKS > 0, in 100 ms ticks; 0 keeps the stock behaviour):
- stopping_timer's `sw zero, 0x90(v0)` (0x694674) calls sl_stop: it keeps ctx+0x90 and arms the hold for the list.
- At a touch up without a running fling (on_list_view_touch_event 0x694e30, `lw v0, 0x1c(fp)`, where ctx+0x34
  becomes 1) sl_up arms the hold as well, so the strip and the slider also go after a plain drag.
- Arming (only while ctx+0x90 is set) keeps the list and its ctx, sets the count and starts the hold's own timer
  service (100 ms, created once, like F24's).
- hold_tick (the timer thread) counts down; while the finger is down (ctx+0x34 == 0) or the list flings (ctx+0x38)
  it starts the count again; at 0 it clears ctx+0x90, marks the framebuffer dirty, repaints the list (invalid_vg(slv,
  5), refresh_screen, as the end of a fling does) and stops its timer.
- slv_destroy (0x69365c, `lw v0, 0x3c(v0)`) forgets the list when it is the held one, so the timer never touches a
  freed list.
A job of a timer service runs its callback once (create_timer_service sets the exec count to 1), so hold_tick starts
the next tick itself until it hides.
The list's own timer is not used: start_new_job on a running job restarts it and calls its done callback, which
clears the fling flag (scroll_done_callback).

Code in the free rest of query_all_table (0x476e2c-0x476ee7), of the gapless_thread group (0x4b0008-0x4b00d3) and of
show_draw_test after F9 (0x67f944-0x67f9bb);
data (16 bytes) in the zeroed .bss page tail at 0xb29f10.
"""
import hashlib, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B21', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
from masm import assemble, hi, lo                            # noqa: E402
import mipsemu                                               # noqa: E402
import gen_cue_folder as g                                   # noqa: E402
import gen_b19 as b19                                        # noqa: E402
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
CAVE_A = (0x476e2c, 0x476ee8)            # the free rest of query_all_table (after F24's f24_post)
CAVE_B = (0x4b0008, 0x4b00d4)            # the free rest of the gapless_thread group
CAVE_C = (0x67f944, 0x67f9bc)            # the free rest of show_draw_test (after F9's own code)
DATA = 0xb29f10                          # TS, SLV, CTX, LEFT
SITE_STOP, SITE_UP, SITE_FORGET = 0x694674, 0x694e30, 0x69365c
CREATE_TS, START_JOB, CANCEL = 0x46b310, 0x46c0e4, 0x46b734
VGSAW, WSFD, INVALID_VG, REFRESH = 0x610da8, 0x471260, 0x60f9c8, 0x424760
TICK_MS, DEFAULT_TICKS = 100, 15
# "Always": slv_draw calls right_bar_draw only while ctx+0x90 is set or in state 2 (0x693528-0x693544); its
# `bnez v0, 0x69354c` (0x693530) becomes `b 0x69354c`, so the strip and the slider are drawn on every draw of a
# letter-bar list (the hold itself stays factory).  F9's body still draws the strip only in a whole repaint.
SITE_ALWAYS = 0x693530
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def code(ticks=DEFAULT_TICKS):
    """(cave A bytes, cave B bytes, labels); the last word of cave A is HOLD_TICKS"""
    def progs(lab):
        g_ = lambda k: lab.get(k, CAVE_A[0])
        A = [
            # sl_stop(a0 = slv, v0 = ctx), from stopping_timer (ra = 0x69467c, which needs a0 = slv)
            'sl_stop:',
            f'lui $t0, {hi(g_("ticks")):#x}', f'lw $t1, {lo(g_("ticks"))}($t0)',
            'bnez $t1, s_arm', 'nop',
            'jr $ra', 'sw $zero, 0x90($v0)',                                   # 0: stock
            's_arm:',
            f'j {g_("arm"):#x}', 'move $a1, $v0',
            # sl_up(fp = the touch handler's frame), in place of `lw v0, 0x1c(fp)`, v1 = 1 from the delay slot
            'sl_up:',
            f'lui $t0, {hi(g_("ticks")):#x}', f'lw $t1, {lo(g_("ticks"))}($t0)',
            'beqz $t1, u_ret', 'nop',
            'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $a0, 0x18($sp)', 'sw $a1, 0x14($sp)',
            'lw $a0, 0x38($fp)', f'jal {g_("arm"):#x}', 'lw $a1, 0x1c($fp)',
            'lw $ra, 0x1c($sp)', 'lw $a0, 0x18($sp)', 'lw $a1, 0x14($sp)', 'addiu $sp, $sp, 0x20',
            'u_ret:',
            'lw $v0, 0x1c($fp)', 'jr $ra', 'li $v1, 1',
            # sl_forget(v0 = a0 = ctx), in slv_destroy in place of `lw v0, 0x3c(v0)` (delay slot: move a0, v0)
            'sl_forget:',
            f'lui $t0, {hi(DATA):#x}', f'addiu $t0, $t0, {lo(DATA)}',
            'lw $t1, 8($t0)', 'bne $t1, $v0, f_ret', 'nop',
            'sw $zero, 4($t0)', 'sw $zero, 8($t0)', 'sw $zero, 0xc($t0)',
            'f_ret:',
            'lw $v0, 0x3c($v0)', 'jr $ra', 'move $a0, $v0',
            'ticks:',
        ]
        C = [
            # arm(a0 = slv, a1 = ctx, t1 = HOLD_TICKS): keeps a0
            'arm:',
            'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $a0, 0x18($sp)',
            'lw $t2, 0x90($a1)', 'beqz $t2, a_out', f'lui $t0, {hi(DATA):#x}',  # nothing shown: nothing to hold
            f'addiu $t0, $t0, {lo(DATA)}',
            'sw $a0, 4($t0)', 'sw $a1, 8($t0)', 'sw $t1, 0xc($t0)',
            'lw $a0, 0($t0)', 'bnez $a0, a_start', 'nop',
            f'li $a0, {TICK_MS}', 'move $a1, $zero', 'move $a2, $zero',
            f'lui $a3, {hi(g_("hold_tick")):#x}',
            f'jal {CREATE_TS:#x}', f'addiu $a3, $a3, {lo(g_("hold_tick"))}',
            f'lui $t0, {hi(DATA):#x}', f'sw $v0, {lo(DATA)}($t0)',
            'beqz $v0, a_out', 'move $a0, $v0',
            'a_start:',
            f'jal {START_JOB:#x}', 'nop',
            'a_out:',
            'lw $ra, 0x1c($sp)', 'lw $a0, 0x18($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',
        ]
        B = [
            # hold_tick(arg), the hold's timer service thread
            'hold_tick:',
            'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $s0, 0x18($sp)', 'sw $s1, 0x14($sp)',
            f'lui $s1, {hi(DATA):#x}', f'addiu $s1, $s1, {lo(DATA)}',
            'lw $t1, 0xc($s1)', 'blez $t1, h_stop', 'lw $s0, 4($s1)',
            'beqz $s0, h_stop', 'lw $t3, 8($s1)',
            'lw $t2, 0x38($t3)', 'bnez $t2, h_reset', 'lw $t2, 0x34($t3)',
            'beqz $t2, h_reset', 'addiu $t1, $t1, -1',
            'bgtz $t1, h_more', 'sw $t1, 0xc($s1)',
            'sw $zero, 0x90($t3)',                                               # hide: as stopping_timer
            f'jal {VGSAW:#x}', 'move $a0, $s0',
            'beqz $v0, h_inv', 'move $a0, $v0',
            f'jal {WSFD:#x}', 'li $a1, 1',
            'h_inv:',
            'move $a0, $s0', f'jal {INVALID_VG:#x}', 'li $a1, 5',
            f'jal {REFRESH:#x}', 'nop',
            'h_stop:',
            'sw $zero, 0xc($s1)', 'lw $a0, 0($s1)', 'beqz $a0, h_ret', 'nop',
            f'jal {CANCEL:#x}', 'nop',
            'b h_ret', 'nop',
            'h_reset:',
            f'lui $t2, {hi(g_("ticks")):#x}', f'lw $t2, {lo(g_("ticks"))}($t2)', 'sw $t2, 0xc($s1)',
            'h_more:',                                                          # a job runs once (exec count 1):
            'lw $a0, 0($s1)', f'jal {START_JOB:#x}', 'nop',                       # the next tick
            'h_ret:',
            'lw $ra, 0x1c($sp)', 'lw $s0, 0x18($sp)', 'lw $s1, 0x14($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',
        ]
        return A, B, C
    lab = {}
    for _ in range(4):
        A, B, C = progs(lab)
        ca, la = assemble(CAVE_A[0], A)
        cb, lb = assemble(CAVE_B[0], B)
        cc, lc = assemble(CAVE_C[0], C)
        new = dict(la); new.update(lb); new.update(lc)
        if new == lab: break
        lab = new
    ca = ca + ticks.to_bytes(4, 'little')
    assert (CAVE_A[0] + len(ca) <= CAVE_A[1] and CAVE_B[0] + len(cb) <= CAVE_B[1]
            and CAVE_C[0] + len(cc) <= CAVE_C[1]), (len(ca), len(cb), len(cc))
    assert lab['ticks'] == CAVE_A[0] + len(ca) - 4
    return ca, cb, cc, lab


def edits(ticks=DEFAULT_TICKS):
    ca, cb, cc, lab = code(ticks)
    J = lambda va, t: assemble(va, [f'jal {t:#x}'])[0]
    return [
        (SITE_STOP, J(SITE_STOP, lab['sl_stop']), ['sw $zero, 0x90($v0)', 'lw $a0, 0x28($fp)'],
         'stopping_timer: sw zero, 0x90(v0) -> jal sl_stop (keeps the strip and the slider and arms the hold)'),
        (SITE_UP, J(SITE_UP, lab['sl_up']), ['lw $v0, 0x1c($fp)', 'addiu $v1, $zero, 1', 'sw $v1, 0x34($v0)'],
         'on_list_view_touch_event, touch up without a fling: lw v0, 0x1c(fp) -> jal sl_up (arms the hold)'),
        (SITE_FORGET, J(SITE_FORGET, lab['sl_forget']), ['lw $v0, 0x3c($v0)', 'move $a0, $v0', 'jal 0x46b734'],
         'slv_destroy: lw v0, 0x3c(v0) -> jal sl_forget (forgets the held list)'),
        (CAVE_A[0], ca, None, f'cave (rest of query_all_table): sl_stop, sl_up, sl_forget, then HOLD_TICKS '
         f'(100 ms ticks, 0 = stock), {len(ca)} bytes'),
        (CAVE_B[0], cb, None, f'cave (rest of the gapless_thread group): hold_tick, {len(cb)} bytes'),
        (CAVE_C[0], cc, None, f'cave (rest of show_draw_test, after F9): arm, {len(cc)} bytes'),
    ]


def emulate(player, log):
    ok = True
    def check(c, s):
        nonlocal ok
        log(('ok   ' if c else 'FAIL ') + s); ok = ok and c
    m = mipsemu.Machine(player)
    for va, b, _, _ in edits():
        m.write(va, b)
    calls = []
    def stub(name, ret=0):
        def f():
            calls.append((name, m.r[4], m.r[5], m.r[6], m.r[7])); m.r[2] = ret
        return f
    m.stubs.update({CREATE_TS: stub('create', 0x7777), START_JOB: stub('start'), CANCEL: stub('cancel'),
                    VGSAW: stub('win', 0x5555), WSFD: stub('dirty'), INVALID_VG: stub('invalid'), REFRESH: stub('refresh'),
                    0x46d058: stub('done_cb')})
    _, _, _, lab = code()
    slv, ctx = m.malloc(0x120), m.malloc(0x94)
    m.sw(slv + 0x80, ctx)
    def data(k): return m.lw(DATA + 4 * k)
    for k in range(4): m.sw(DATA + 4 * k, 0)
    # stopping_timer with the hold: ctx+0x90 stays, the hold armed, the timer created and started, the list's own
    # timer still cancelled
    m.sw(ctx + 0x90, 1); m.sw(ctx + 0x3c, 0x3333); calls.clear()
    m.r[31] = mipsemu.RETMAGIC
    m.call(0x694650, slv)
    names = [c[0] for c in calls]
    check(m.lw(ctx + 0x90) == 1 and data(1) == slv and data(2) == ctx and data(3) == DEFAULT_TICKS and data(0) == 0x7777
          and names == ['create', 'start', 'win', 'dirty', 'cancel'] and calls[0][1] == TICK_MS
          and calls[0][4] == lab['hold_tick'] and calls[4][1] == 0x3333,
          f'stopping_timer: the strip and the slider stay, the hold armed and its timer started, the fling stopped ({names})')
    # a second stop: the timer is not created again
    calls.clear(); m.call(0x694650, slv)
    check([c[0] for c in calls] == ['start', 'win', 'dirty', 'cancel'] and data(3) == DEFAULT_TICKS,
          f'stopping_timer again: the same timer started again ({[c[0] for c in calls]})')
    # nothing shown: nothing to hold (as stock: 0x90 stays 0)
    m.sw(ctx + 0x90, 0); m.sw(DATA + 12, 0); calls.clear(); m.call(0x694650, slv)
    check(data(3) == 0 and [c[0] for c in calls] == ['win', 'dirty', 'cancel'], 'stopping_timer with nothing shown: no hold')
    # hold_tick: finger down or fling: the count starts again; up: counts down, hides at 0, stops its timer
    def tick():
        calls.clear(); m.call(lab['hold_tick'], 0); return [c[0] for c in calls]
    m.sw(ctx + 0x90, 1); m.sw(DATA + 12, 3); m.sw(ctx + 0x34, 0); m.sw(ctx + 0x38, 0)
    check(tick() == ['start'] and data(3) == DEFAULT_TICKS, 'hold_tick, finger down: the count starts again, the next tick started')
    m.sw(DATA + 12, 3); m.sw(ctx + 0x34, 1); m.sw(ctx + 0x38, 1)
    check(tick() == ['start'] and data(3) == DEFAULT_TICKS, 'hold_tick, a fling: the count starts again, the next tick started')
    m.sw(ctx + 0x38, 0); m.sw(DATA + 12, 3)
    r1, r2 = tick(), tick()
    check(r1 == ['start'] and r2 == ['start'] and data(3) == 1 and m.lw(ctx + 0x90) == 1 and calls[0][1] == 0x7777,
          'hold_tick: counts down, still shown, the next tick started (a job runs once: create_timer_service sets exec count 1)')
    r3 = tick()
    check(r3 == ['win', 'dirty', 'invalid', 'refresh', 'cancel'] and m.lw(ctx + 0x90) == 0 and data(3) == 0
          and calls[2][1:3] == (slv, 5) and calls[4][1] == 0x7777,
          f'hold_tick at 0: hidden (ctx+0x90 0, framebuffer dirty, invalid_vg(slv, 5), refresh), its timer stopped ({r3})')
    check(tick() == ['cancel'], 'hold_tick with nothing held: its timer stopped')
    # timing: 15 ticks of 100 ms after the finger is up
    m.sw(ctx + 0x90, 1); m.sw(DATA + 12, DEFAULT_TICKS); n = 0
    while m.lw(ctx + 0x90) and n < 100:
        tick(); n += 1
    check(n == DEFAULT_TICKS, f'hidden after {n} ticks of {TICK_MS} ms (want {DEFAULT_TICKS})')
    # sl_forget: the held list destroyed
    m.sw(DATA + 4, slv); m.sw(DATA + 8, ctx); m.sw(DATA + 12, 5)
    m.r[2] = ctx; m.r[4] = ctx
    m.call(lab['sl_forget'])
    check(data(1) == 0 and data(2) == 0 and data(3) == 0 and m.r[2] == 0x3333 and m.r[4] == 0x3333,
          'sl_forget: the held list forgotten, v0 = a0 = its timer as before')
    other = m.malloc(0x94); m.sw(other + 0x3c, 0x4444); m.sw(DATA + 8, ctx); m.sw(DATA + 12, 5)
    m.r[2] = other; m.r[4] = other; m.call(lab['sl_forget'])
    check(data(2) == ctx and data(3) == 5 and m.r[2] == 0x4444, 'sl_forget: another list leaves the hold')
    # sl_up: arms with the frame's list and ctx; v0 = ctx, v1 = 1
    fr = m.malloc(0x60); m.sw(fr + 0x1c, ctx); m.sw(fr + 0x38, slv)
    m.sw(ctx + 0x90, 1); m.sw(DATA + 12, 0); calls.clear()
    m.r[30] = fr; m.r[4] = 0x1234; m.call(lab['sl_up'], 0x1234); m.r[30] = 0
    check(m.r[2] == ctx and m.r[3] == 1 and m.r[4] == 0x1234 and data(3) == DEFAULT_TICKS and data(1) == slv
          and [c[0] for c in calls] == ['start'], 'sl_up: armed, v0 = ctx, v1 = 1, a0 kept')
    # HOLD_TICKS 0: stock
    m2 = mipsemu.Machine(player)
    for va, b, _, _ in edits(0):
        m2.write(va, b)
    calls2 = []
    for a, nm in ((CREATE_TS, 'create'), (START_JOB, 'start'), (CANCEL, 'cancel'), (VGSAW, 'win'), (WSFD, 'dirty')):
        m2.stubs[a] = (lambda nm: (lambda: (calls2.append(nm), m2.r.__setitem__(2, 0))))(nm)
    s2, c2 = m2.malloc(0x120), m2.malloc(0x94); m2.sw(s2 + 0x80, c2); m2.sw(c2 + 0x90, 1)
    m2.r[31] = mipsemu.RETMAGIC; m2.call(0x694650, s2)
    fr2 = m2.malloc(0x60); m2.sw(fr2 + 0x1c, c2); m2.sw(fr2 + 0x38, s2); m2.r[30] = fr2
    m2.call(code(0)[3]['sl_up']); m2.r[30] = 0
    check(m2.lw(c2 + 0x90) == 0 and calls2 == ['win', 'dirty', 'cancel'] and m2.r[2] == c2 and m2.r[3] == 1,
          f'HOLD_TICKS 0: stopping_timer and the touch up as stock ({calls2})')
    return ok


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'F9', 'hold.json')
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    lines = []
    def log(s): print(s); lines.append(s)
    ed = edits()
    for va, new, want, _ in ed:
        if want is not None:
            got = dis(stock[va - BASE:va - BASE + 4 * len(want)], va)
            assert got == want, (hex(va), got)
    log('stock words at the sites: as expected')
    elf = ELFFile(open(player, 'rb'))
    ins = b19.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    funcs = sorted((s['st_value'], s['st_value'] + s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
                   if s['st_info']['type'] == 'STT_FUNC' and s['st_value'])
    for lo_, hi_ in (CAVE_A, CAVE_B, CAVE_C):
        # the whole dead function (or group) the cave ends: from the first function that overlaps it
        f0 = min(a for a, b, _ in funcs if a < hi_ and lo_ < max(b, a + 1))
        f0 = min([a for a, b, _ in funcs if a <= lo_ < b] or [f0])
        starts = {a for a, b, _ in funcs if f0 <= a < hi_}
        try:
            g.check_dead(stock, ins, segs, f0, hi_, starts)
        except AssertionError as e:
            # check_dead pairs an ori/addiu with the last lui of its register, even when the register was loaded
            # in between: in get_id3v2_info_read v0 comes from lw 4(s2) (0x8dd47c) before `ori v0, v0, 0x80`
            # (0x8dd484), and from that plus 1 at 0x8dd4a4, flag and pointer arithmetic, not addresses of the cave
            bad = [x for x in e.args[0] if x[0] not in ('0x8dd484', '0x8dd4a4')]
            assert not bad, bad
            assert dis(stock[0x8dd47c - BASE:0x8dd488 - BASE], 0x8dd47c) == ['lw $v0, 4($s2)', 'sh $zero, 0x56($s2)', 'ori $v0, $v0, 0x80']
        log(f'  {lo_:#x}: dead from {f0:#x} ({", ".join(n for a, b, n in funcs if f0 <= a < hi_)})')
        assert not b19.check_got(ins, b19.got_words(player), lo_, hi_)
    log(f'caves {CAVE_A[0]:#x}-{CAVE_A[1] - 1:#x}, {CAVE_B[0]:#x}-{CAVE_B[1] - 1:#x} and {CAVE_C[0]:#x}-{CAVE_C[1] - 1:#x}: '
        f'nothing branches, calls or points into them; {len(ed[-3][1])}, {len(ed[-2][1])} and {len(ed[-1][1])} bytes used')
    bad = g.check_bss_unused(ins, DATA, DATA + 16)
    assert not bad, bad
    log(f'data {DATA:#x}-{DATA + 15:#x}: no code addresses it (free .bss page tail)')
    # overlap with every other change
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    hit = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            hit += [(p, e['va']) for x, y in rs if x < b and a < y]
    import re
    t = open(os.path.join(REPO, 'src', 'mods.c'), encoding='utf-8').read()
    t = re.sub(r'E_HOLD\[\] = \{.*?\n\};', '', t, flags=re.S)
    for m_ in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t):
        a = int(m_.group(1), 16) + BASE; b = a + int(m_.group(2))
        hit += [('src/mods.c', hex(a)) for x, y in rs if x < b and a < y]
    assert not hit, hit
    log('overlap: none with src/mods.c and research/work/*/patch.json')
    _, _, _, lab = code()
    al_new = assemble(SITE_ALWAYS, ['b 0x69354c'])[0]
    assert dis(stock[SITE_ALWAYS - BASE - 8:SITE_ALWAYS - BASE + 8], SITE_ALWAYS - 8) == [
        'lw $v0, 0x38($fp)', 'lw $v0, 0x90($v0)', 'bnez $v0, 0x69354c', 'nop'], 'not the stock slv_draw test'
    assert dis(al_new, SITE_ALWAYS) == ['b 0x69354c'], dis(al_new, SITE_ALWAYS)
    hit = [(p, e['va']) for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work')))
           if os.path.exists(os.path.join(REPO, 'research', 'work', p, 'patch.json'))
           for e in json.load(open(os.path.join(REPO, 'research', 'work', p, 'patch.json')))['edits']
           if int(e['va'], 16) <= SITE_ALWAYS < int(e['va'], 16) + len(bytes.fromhex(e['new']))]
    assert not hit, hit
    log(f'always: {SITE_ALWAYS:#x} bnez v0, 0x69354c -> b 0x69354c ({al_new.hex()}); no overlap')
    log('labels: ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda kv: kv[1])))
    assert emulate(player, log), 'emulation failed'
    json.dump({'target': 'usr/project/bin/player', 'id': 'F9 hold (Slider block)',
               'description': 'The letter bar and the slider stay for HOLD_TICKS x 100 ms after the list stops '
                              f'(here {DEFAULT_TICKS}); 0 = stock',
               'ticks_va': hex(lab['ticks']), 'ticks_file_offset': hex(lab['ticks'] - BASE), 'tick_ms': TICK_MS,
               'data': hex(DATA),
               'always': {'va': hex(SITE_ALWAYS), 'file_offset': hex(SITE_ALWAYS - BASE),
                          'orig': stock[SITE_ALWAYS - BASE:SITE_ALWAYS - BASE + 4].hex(), 'new': al_new.hex(),
                          'note': 'slv_draw: bnez v0 -> b: right_bar_draw on every draw ("Always"; the hold stays factory)'},
               'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                          'new': new.hex(), 'note': note} for va, new, _, note in ed]},
              open(out, 'w'), indent=2)
    log(f'wrote {os.path.relpath(out, REPO)}')
    open(os.path.join(os.path.dirname(out), 'hold_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
