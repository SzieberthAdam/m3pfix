"""Build F30 (the screen-off time on the charger and on battery, with "never") for the FW1.1.1 player
(research/investigations/F30.md).

Usage (repository root): python -E -P research/work/F30/scripts/gen_f30.py [<stock player>] [<out dir>]
Defaults: firmware/rootfs/out/usr/project/bin/player, research/work/F30.  Writes <out dir>/patch.json (example values:
battery 0 = the player's own setting, charger never) and gen_output.txt.  m3pfix writes the same code with its own
two value words (the last two words of the cave).

Stock: timer_cb (0x469088, every 5 s) adds 5000 ms to the screen-on time while the screen is on and, when
get_bn_time() (sysconfig+0x20, the Backlight time menu: 30, 40, 50, 60, 90 or 120 s) is below 121 and the screen-on
time has reached get_bn_time() * 1000 ms, turns the screen off (lock screen first when it is enabled).

F30: both get_bn_time calls of that test (0x4691d0, 0x4691f4) call f30_time, which reads
/sys/class/power_supply/usb/online and .../ac/online ('1' = external power) and returns the charger value or the
battery value (seconds) plus 5, so that the screen goes off between t and t + 5 s after the last key or touch, never
before t (the 5 s ticks: research/investigations/F30.md); 0 there means the player's own setting (get_bn_time(), as
stock), 32767 is returned as is.  The first form (research/work/F30/prev_cave_1.hex) returned the value without the
5 s, so 10 s went off after 5 to 10 s.  The limit `slti v0, 0x79` (0x4691d8)
becomes `slti v0, 0x7fff`: times up to 32766 s count, and 32767 means never.
The code lives in the dead drop_like_song (0x47dcb4, 1212 bytes; no call, branch, address pair or stored pointer).

Checks: the stock words at the sites, the cave is dead and free (HANDOFF), no overlap; then the player's own timer_cb
test (0x4691d0..) is run in the emulator with f30_time for every combination of power, values and screen-on time.
"""
import hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B21', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B19', 'scripts'))
from masm import assemble, hi, lo                            # noqa: E402
import mipsemu                                               # noqa: E402
import gen_cue_folder as g                                   # noqa: E402  check_dead
import gen_b19 as b19                                        # noqa: E402  text_instrs, got_words, check_got
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN   # noqa: E402
from elftools.elf.elffile import ELFFile                    # noqa: E402

BASE, STOCK_MD5 = 0x400000, 'f52f17c351ec086b91154b490472d198'
CAVE = (0x47dcb4, 0x47dcb4 + 1212)       # drop_like_song (dead)
SITE1, SITE_LIMIT, SITE2 = 0x4691d0, 0x4691d8, 0x4691f4
GET_BN_TIME, GET_ON_TIME = 0x4667e4, 0x425b40
OPEN, READ, CLOSE = 0xac81c0, 0xac7350, 0xac7b90   # PLT (get_battery_status uses the same three)
OFF_AT, SKIP_AT = 0x469264, 0x4692cc     # timer_cb: clear_screen_on_time (the screen goes off) / past the test
NEVER = 0x7fff
TICK = 5                                 # timer_cb runs every 5 s and adds 5000 ms
SCROFF_TIMES = (10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600, 900, 1800, 3600)   # m3pfix's choices (src/mods.c)
USB, AC = b'/sys/class/power_supply/usb/online\0', b'/sys/class/power_supply/ac/online\0'
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def dis(b, va): return [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, va)]


def code(battery=0, charger=NEVER):
    """the cave: code, the two path strings, then the battery and the charger value; returns (bytes, labels)"""
    def prog(s_usb, s_ac, vals):
        return [
            # f30_time() -> v0 seconds: the charger value with external power, else the battery value; 0 = get_bn_time()
            'f30_time:',
            'addiu $sp, $sp, -0x20', 'sw $ra, 0x1c($sp)', 'sw $s0, 0x18($sp)',
            f'lui $a0, {hi(s_usb):#x}', 'jal f30_online', f'addiu $a0, $a0, {lo(s_usb)}',
            'move $s0, $v0',
            f'lui $a0, {hi(s_ac):#x}', 'jal f30_online', f'addiu $a0, $a0, {lo(s_ac)}',
            'or $s0, $s0, $v0',
            f'lui $t0, {hi(vals):#x}', f'lw $v0, {lo(vals)}($t0)', f'lw $t1, {lo(vals + 4)}($t0)',
            'movn $v0, $t1, $s0',
            'beqz $v0, t_own', 'nop',
            f'xori $t2, $v0, {NEVER:#x}',
            'beqz $t2, t_ret', 'nop',
            'b t_ret', f'addiu $v0, $v0, {TICK}',                       # off between t and t + 5 s, never before t
            't_own:',
            f'jal {GET_BN_TIME:#x}', 'nop',                             # 0: the player's own setting
            't_ret:',
            'lw $ra, 0x1c($sp)', 'lw $s0, 0x18($sp)', 'jr $ra', 'addiu $sp, $sp, 0x20',
            # f30_online(a0 = path) -> v0 1 when the file starts with '1'
            'f30_online:',
            'addiu $sp, $sp, -0x28', 'sw $ra, 0x24($sp)', 'sw $s0, 0x20($sp)',
            f'jal {OPEN:#x}', 'move $a1, $zero',                          # open(path, O_RDONLY)
            'bltz $v0, o_no', 'move $s0, $v0',
            'sb $zero, 0x18($sp)',
            'move $a0, $s0', 'addiu $a1, $sp, 0x18', f'jal {READ:#x}', 'li $a2, 1',
            f'jal {CLOSE:#x}', 'move $a0, $s0',
            'lb $t0, 0x18($sp)', 'xori $v0, $t0, 0x31', 'b o_ret', 'sltiu $v0, $v0, 1',
            'o_no:',
            'move $v0, $zero',
            'o_ret:',
            'lw $ra, 0x24($sp)', 'lw $s0, 0x20($sp)', 'jr $ra', 'addiu $sp, $sp, 0x28',
        ]
    c, _ = assemble(CAVE[0], prog(0, 0, 0))
    s_usb = CAVE[0] + len(c); s_ac = s_usb + len(USB)
    vals = (s_ac + len(AC) + 3) & ~3
    c, lab = assemble(CAVE[0], prog(s_usb, s_ac, vals))
    blob = c + USB + AC
    blob += bytes(vals - CAVE[0] - len(blob)) + battery.to_bytes(4, 'little') + charger.to_bytes(4, 'little')
    lab.update(vals=vals, s_usb=s_usb, s_ac=s_ac)
    return blob, lab


def edits(battery=0, charger=NEVER):
    blob, lab = code(battery, charger)
    assert CAVE[0] + len(blob) <= CAVE[1]
    A = lambda va, L: assemble(va, L)[0]
    return [
        (SITE1, A(SITE1, [f'jal {CAVE[0]:#x}']), ['jal 0x4667e4'], 'timer_cb: jal get_bn_time -> jal f30_time (the time for the power source)'),
        (SITE_LIMIT, A(SITE_LIMIT, [f'slti $v0, $v0, {NEVER:#x}']), ['slti $v0, $v0, 0x79'],
         'timer_cb: slti v0, 0x79 -> slti v0, 0x7fff (times up to 32766 s; 32767 = never)'),
        (SITE2, A(SITE2, [f'jal {CAVE[0]:#x}']), ['jal 0x4667e4'], 'timer_cb: jal get_bn_time -> jal f30_time (the same time, for the comparison)'),
        (CAVE[0], blob, None, f'cave (drop_like_song, dead): f30_time, f30_online, the two paths, then the battery and '
         f'the charger value (seconds; 0 the player\'s own setting, {NEVER} never), {len(blob)} bytes'),
    ]


def emulate(player, log):
    ok = True
    def check(c, s):
        nonlocal ok
        log(('ok   ' if c else 'FAIL ') + s); ok = ok and c
    for bat, chg in [(0, 0), (0, NEVER), (300, 0), (15, 600), (NEVER, 10), (3600, NEVER)]:
        m = mipsemu.Machine(player)
        for va, b, _, _ in edits(bat, chg): m.write(va, b)
        st = {}
        def opn():
            p = m.read(m.r[4], 40).split(b'\0')[0]
            st['opened'].append(p)
            m.r[2] = (3 if p == USB[:-1] else 4) if st['files'] else (-1 & 0xffffffff)
        def rd():
            v = st['usb'] if m.r[4] == 3 else st['ac']
            m.sb(m.r[5], ord(v)); m.r[2] = 1
        def cls(): m.r[2] = 0
        def bn(): st['bn_calls'] += 1; m.r[2] = st['bn']
        def on_time(): m.r[2] = st['ms'] & 0xffffffff; m.r[3] = st['ms'] >> 32
        def off(): st['end'] = 'off'; m.r[31] = mipsemu.RETMAGIC
        def skip(): st['end'] = 'skip'; m.r[31] = mipsemu.RETMAGIC
        m.stubs.update({OPEN: opn, READ: rd, CLOSE: cls, GET_BN_TIME: bn, GET_ON_TIME: on_time, OFF_AT: off, SKIP_AT: skip})
        fr = m.malloc(0x100)
        for files in (True, False):
            for usb, ac in (('0', '0'), ('1', '0'), ('0', '1'), ('1', '1')):
                for bn_ in (30, 120):
                    for ms in (0, 10_000, 15_000, 30_000, 120_000, 600_000, 3_600_000, 40_000_000):
                        st.update(files=files, usb=usb, ac=ac, bn=bn_, ms=ms, opened=[], bn_calls=0, end=None)
                        m.r[30] = fr
                        m.call(SITE1)
                        m.r[30] = 0
                        power = files and (usb == '1' or ac == '1')
                        t = chg if power else bat
                        t = bn_ if t == 0 else t + TICK if t < NEVER else t
                        want = 'off' if t < NEVER and ms >= t * 1000 else 'skip'
                        good = st['end'] == want and st['opened'] == [USB[:-1], AC[:-1]] * (1 if st['end'] == 'skip' and t >= NEVER else 2)
                        if not good:
                            check(False, f'battery {bat}, charger {chg}, files {files}, usb {usb}, ac {ac}, menu {bn_} s, '
                                         f'on {ms} ms: {st["end"]} (want {want}), opened {len(st["opened"])}')
                            return False
        check(True, f'battery {bat or "own"}, charger {"never" if chg == NEVER else chg or "own"}: off exactly when the '
                    f'screen-on time reaches the time of the power source + {TICK} s (the player\'s own: the time; USB or '
                    f'AC online; no file: battery), 128 cases')
    # the timer: the last key or touch (or plugging, unplugging) clears the screen-on time; the 5 s ticks then come at
    # p, p + 5, ... (0 < p <= 5) and each adds 5000 ms before the test.  Off at the first tick where the count reaches
    # the limit: own values (limit t + 5) between t and t + 5 s, never before t; the player's own (limit t) up to 5 s early.
    for t in SCROFF_TIMES:
        for own in (False, True):
            lim = t if own else t + TICK
            for p in (0.1, 2.5, 5.0):
                k = 1
                while TICK * 1000 * k < lim * 1000: k += 1
                at = p + TICK * (k - 1)
                good = (t - TICK < at <= t) if own else (t < at <= t + TICK)
                if not good:
                    check(False, f'{t} s ({"own" if own else "F30"}), first tick {p} s: off at {at} s')
                    return False
    check(True, f'timer: an F30 time t goes off between t and t + {TICK} s after the last key or touch (the player\'s '
                f'own setting: between t - {TICK} and t s), for every choice')
    return ok


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    player = args[0] if args else os.path.join(REPO, 'firmware/rootfs/out/usr/project/bin/player')
    out_dir = args[1] if len(args) > 1 else os.path.join(REPO, 'research', 'work', 'F30')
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
    sym = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}
    z = sym['drop_like_song']
    assert z['st_value'] == CAVE[0] and z['st_size'] == CAVE[1] - CAVE[0]
    g.check_dead(stock, ins, segs, CAVE[0], CAVE[1], {CAVE[0]})
    bad = b19.check_got(ins, b19.got_words(player), CAVE[0], CAVE[1])
    assert not bad, bad
    dyn = [s.name for s in elf.get_section_by_name('.dynsym').iter_symbols() if CAVE[0] <= s['st_value'] < CAVE[1]]
    assert not dyn, dyn
    log(f'cave drop_like_song {CAVE[0]:#x}-{CAVE[1]:#x}: dead (no call, branch, address pair, GOT entry, stored pointer '
        f'or dynamic symbol); {len(ed[-1][1])} bytes used')
    # no overlap with the other changes
    rs = [(va, va + len(new)) for va, new, _, _ in ed]
    hit = []
    for p in sorted(os.listdir(os.path.join(REPO, 'research', 'work'))):
        f = os.path.join(REPO, 'research', 'work', p, 'patch.json')
        if p == 'F30' or not os.path.exists(f): continue
        for e in json.load(open(f))['edits']:
            a = int(e['va'], 16); b = a + len(bytes.fromhex(e['new']))
            hit += [(p, e['va']) for x, y in rs if x < b and a < y]
    t = open(os.path.join(REPO, 'src', 'mods.c')).read()
    t = re.sub(r'E_SCREENOFF\[\] = \{.*?\n\};', '', t, flags=re.S)
    for m_ in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', t):
        a = int(m_.group(1), 16) + BASE; b = a + int(m_.group(2))
        hit += [('src/mods.c', hex(a)) for x, y in rs if x < b and a < y]
    h = open(os.path.join(REPO, 'research', 'HANDOFF.md'), encoding='utf-8').read()
    sec = h.split('## Code caves in use', 1)[1].split('\n## ', 1)[0]
    for line in sec.split('\n'):
        if not line.startswith('|') or 'F30' in line: continue
        for m_ in re.finditer(r'0x([0-9a-f]+)[–-]0x([0-9a-f]+)', line.split('|')[1]):
            a, b = int(m_.group(1), 16), int(m_.group(2), 16) + 1
            hit += [('HANDOFF', hex(a)) for x, y in rs if x < b and a < y]
    assert not hit, hit
    log('overlap: none with src/mods.c, research/work/*/patch.json and the HANDOFF caves')
    for va, new, _, note in ed[:-1]:
        log(f'{va:#x}: ' + '; '.join(dis(new, va)))
    _, lab = code()
    log('cave: ' + ', '.join(f'{k} {v:#x}' for k, v in sorted(lab.items(), key=lambda kv: kv[1])))
    assert emulate(player, log), 'emulation failed'
    fixed = bytearray(stock)
    for va, new, _, _ in ed: fixed[va - BASE:va - BASE + len(new)] = new
    spec = {'target': 'usr/project/bin/player', 'id': 'F30',
            'description': 'Screen-off time on the charger and on battery (seconds; 0 the player\'s own setting, '
                           '32767 never); here battery 0, charger never',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(fixed).hexdigest(),
            'values': {'battery_va': hex(lab['vals']), 'charger_va': hex(lab['vals'] + 4)},
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(new)].hex(),
                       'new': new.hex(), 'note': note} for va, new, _, note in ed]}
    os.makedirs(out_dir, exist_ok=True)
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w'), indent=2)
    log(f'stock {STOCK_MD5} + F30 -> {spec["patched_md5"]}')
    open(os.path.join(out_dir, 'gen_output.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
