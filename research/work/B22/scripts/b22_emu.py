"""Emulation for B22 (version 2): the player's own read_jpeg (with its static libjpeg) on synthetic pictures, stock
against B22, and B22's other code with stubbed callees: load_image's cancel pointer (b22_limg) and the decoders
stopping on it, b22_black, load_image_action (first loads, the same cover again, failed and cancelled loads, B15 on
and off), b22_wait and load_image_callback.

Usage (repository root): python -E -P research/work/B22/scripts/b22_emu.py [quick]
"""
import io, os, struct, sys, time
here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
sys.path.insert(0, here)
sys.path.insert(0, os.path.join(REPO, 'research', 'work', 'B1', 'scripts'))
import mipsemu                     # noqa: E402
import b22_asm as A                # noqa: E402

PLAYER = os.path.join(REPO, 'firmware', 'rootfs', 'out', 'usr', 'project', 'bin', 'player')
TMP = os.path.join(REPO, 'research', 'work', 'B22', 'tmp')
M = 0xffffffff


class JmpOut(Exception):
    pass


def machine(patched, b15=False):
    m = mipsemu.Machine(PLAYER)
    jb = {}
    def setjmp():
        r = m.r; jb[r[4]] = (list(r[16:24]), r[28], r[29], r[30], r[31]); r[2] = 0
    def longjmp():
        r = m.r; s, gp, sp, fp, ra = jb[r[4]]
        val = r[5] or 1
        r[16:24] = s; r[28] = gp; r[29] = sp; r[30] = fp; r[31] = ra; r[2] = val
    for addr, name in m.plt.items():
        if name in ('_setjmp', 'setjmp', '__sigsetjmp'): m.stubs[addr] = setjmp
        elif name == 'longjmp': m.stubs[addr] = longjmp
        elif name in ('sprintf', 'snprintf', 'vsprintf', 'vsnprintf', 'getenv', 'fopen', 'fopen64'): m.stubs[addr] = lambda: m.r.__setitem__(2, 0)
    if patched:
        A.apply(m)
    if b15:
        import json
        for e in json.load(open(os.path.join(REPO, 'research', 'work', 'B15', 'patch.json')))['edits']:
            m.write(int(e['va'], 16), bytes.fromhex(e['new']))
    return m


def read_jpeg(m, data, w, h):
    buf = m.malloc(len(data)); m.write(buf, data)
    bmp = m.malloc(0x40)
    m.count = 0
    t = time.time()
    v = mipsemu.s32(m.call('read_jpeg', buf, bmp, w, h, stack_args=(len(data), 2, 0), limit=10 ** 11))
    dt = time.time() - t
    bw, bh, pitch, bits = (m.lw(bmp + k) for k in (8, 0xc, 0x10, 0x14))
    img = None
    if v == 0 and bits:
        raw = m.read(bits, pitch * bh)
        from PIL import Image
        px = bytearray(bw * bh * 3)
        for y in range(bh):
            row = raw[y * pitch:y * pitch + 2 * bw]
            for x in range(bw):
                p = row[2 * x] | row[2 * x + 1] << 8
                o = 3 * (y * bw + x)
                px[o] = (p >> 11) << 3; px[o + 1] = ((p >> 5) & 63) << 2; px[o + 2] = (p & 31) << 3
        img = Image.frombytes('RGB', (bw, bh), bytes(px))
    return v, m.count, dt, img


def make_picture(n, seed=1, grain=0):
    """a photo-like test picture: smooth colour fields, edges, text-like detail and grain"""
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n].astype(np.float32) / n
    r = 128 + 100 * np.sin(6.0 * x + 3 * y); g = 128 + 90 * np.cos(5.0 * y - 2 * x); b = 128 + 80 * np.sin(9 * x * y + 1)
    a = np.stack([r, g, b], -1)
    a += rng.normal(0, 10, a.shape)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for k in range(60):
        x0, y0 = rng.integers(0, n, 2); s = int(rng.integers(n // 40, n // 6))
        col = tuple(int(c) for c in rng.integers(0, 256, 3))
        (d.ellipse if k % 2 else d.rectangle)([x0, y0, x0 + s, y0 + s], outline=col, width=max(1, n // 300))
    for k in range(40):
        x0, y0 = rng.integers(0, n - n // 10, 2)
        d.line([x0, y0, x0 + n // 10, y0 + int(rng.integers(-n // 20, n // 20))], fill=(255, 255, 255), width=max(1, n // 500))
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    if grain:                                   # film grain: the entropy of a real photo scan (bigger files)
        a = np.asarray(im).astype(np.float32) + np.random.default_rng(5).normal(0, grain, (n, n, 3))
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return im


def jpeg_bytes(im, progressive, q=90):
    b = io.BytesIO(); im.save(b, 'JPEG', quality=q, progressive=progressive, subsampling=2); return b.getvalue()


def psnr(a, b):
    import numpy as np
    x = np.asarray(a, np.float64); y = np.asarray(b, np.float64)
    mse = ((x - y) ** 2).mean()
    return 99.0 if mse == 0 else 10 * np.log10(255 ** 2 / mse)


CASES = [  # (name, side, progressive, quality, grain)
    ('1000 baseline', 1000, False, 90, 0),
    ('1000 baseline hq', 1000, False, 95, 20),
    ('1500 baseline hq', 1500, False, 95, 12),
    ('1500 progressive hq', 1500, True, 95, 12),
    ('1000 progressive', 1000, True, 90, 0),
    ('1500 baseline', 1500, False, 92, 0),
    ('1500 progressive', 1500, True, 92, 0),
    ('2000 baseline', 2000, False, 85, 0),
    ('2000 progressive hq', 2000, True, 92, 8),
    ('2800 baseline', 2800, False, 80, 0),
    ('2800 progressive', 2800, True, 80, 0),
]


def measure(names=None, targets=(314, 68), log=print):
    """read_jpeg stock and B22 on each case; instruction counts, output size, PSNR against a reference resize"""
    from PIL import Image
    os.makedirs(TMP, exist_ok=True)
    res = []
    for name, n, prog, q, grain in CASES:
        if names and name not in names: continue
        im = make_picture(n, seed=n, grain=grain)
        data = jpeg_bytes(im, prog, q)
        open(os.path.join(TMP, name.replace(' ', '_') + '.jpg'), 'wb').write(data)
        for t in targets:
            row = [name, len(data), t]
            outs = []
            for p in (False, True):
                m = machine(p)
                v, c, dt, img = read_jpeg(m, data, t, t)
                outs.append((v, c, img))
            (v0, c0, i0), (v1, c1, i1) = outs
            line = f'{name:18s} {len(data) / 1e6:5.2f} MB -> {t:3d}: stock {"ok" if v0 == 0 else "fails"} {c0 / 1e6:8.1f} M instr' \
                   f', B22 {"ok" if v1 == 0 else "fails"} {c1 / 1e6:8.1f} M instr ({c0 / max(c1, 1):4.1f}x)'
            if i0 and i1:
                ref0 = im.resize(i0.size, Image.LANCZOS); ref1 = im.resize(i1.size, Image.LANCZOS)
                line += f'; size {i0.size} / {i1.size}; PSNR vs reference {psnr(i0, ref0):.1f} / {psnr(i1, ref1):.1f} dB'
                i0.save(os.path.join(TMP, f'{name.replace(" ", "_")}_{t}_stock.png'))
                i1.save(os.path.join(TMP, f'{name.replace(" ", "_")}_{t}_b22.png'))
            log(line)
            res.append((name, len(data), t, v0, c0, v1, c1, i0.size if i0 else None, i1.size if i1 else None))
    return res


if __name__ == '__main__':
    sel = sys.argv[1:] or None
    if sel == ['quick']: sel = ['1000 baseline', '2800 progressive']
    if sel == ['checks']:
        sys.exit(0 if checks() else 1)
    out = open(os.path.join(TMP, 'measure.txt'), 'a')
    def lg(s):
        print(s, flush=True); out.write(s + '\n'); out.flush()
    measure([s.replace('_', ' ') for s in sel] if sel else None, log=lg)


# ---------------------------------------------------------------------------------------------- behaviour checks
SI = 0xaf1450                       # share_info pointer
S_SIZE = 0x140


def plt_addr(m, name):
    return [a for a, n in m.plt.items() if n == name]


def stub(m, name_or_addr, fn):
    for a in ([name_or_addr] if isinstance(name_or_addr, int) else plt_addr(m, name_or_addr)):
        m.stubs[a] = fn


def ret(m, v): m.r[2] = v & M


def a(m, i): return m.r[4 + i] if i < 4 else m.lw(m.r[29] + 4 * i)


def quiet(m):
    for n in ('fprintf', 'fputc', 'fwrite', 'puts', 'printf', 'pthread_self'):
        stub(m, n, lambda: ret(m, 0))
    tm = m.malloc(0x40)
    stub(m, m.syms['get_cur_date'], lambda: ret(m, tm))
    stub(m, m.syms['get_log_file'], lambda: ret(m, 0))


def share(m, bits314=True, bits68=True, watchers=1):
    s = m.malloc(S_SIZE)
    m.sw(SI, s)
    m.sw(s + 0x74, 0x7401); m.sw(s + 0x70, 0x7001); m.sw(s + 0xfc, 0xfc01); m.sw(s + 0x120, 0x12001)
    m.sw(s + 0x8c, 314); m.sw(s + 0x90, 314); m.sw(s + 0xa0, watchers)
    for off, n, on in ((0x50, 314, bits314), (0xdc, 68, bits68)):
        if on:   # a bitmap not made yet is all zero (share_info is zeroed at its creation)
            m.sw(s + off + 8, n); m.sw(s + off + 0xc, n); m.sw(s + off + 0x10, 2 * n)
            b = m.malloc(2 * n * n); m.write(b, b'\xff' * (2 * n * n)); m.sw(s + off + 0x14, b)
    return s


def bits_state(m, s, off):
    b = m.lw(s + off + 0x14)
    if not b: return 'none'
    d = m.read(b, m.lw(s + off + 0x10) * m.lw(s + off + 0xc))
    return 'black' if not any(d) else 'picture'


def draw_stubs(m, s, ev):
    """the display side of load_image_action, recorded"""
    stub(m, m.syms['pis_lock_hdc'], lambda: (ev.append('lock'), ret(m, 0)))
    stub(m, m.syms['pis_unlock_hdc'], lambda: (ev.append('unlock'), ret(m, 0)))
    stub(m, m.syms['clear_display_content'], lambda: (ev.append(('clear', hex(a(m, 0)))), ret(m, 0)))
    def rr():
        rc = [m.lw(a(m, 2) + 4 * k) for k in range(4)]
        ev.append(('round_rect', hex(a(m, 0)), bits_state(m, s, 0x50), rc, a(m, 3))); ret(m, 0)
    stub(m, m.syms['draw_round_rect_with_bitmap'], rr)
    stub(m, m.syms['fill_circle_with_bitmp'],
         lambda: (ev.append(('circle', hex(a(m, 0)), bits_state(m, s, 0xdc), a(m, 2), a(m, 3), a(m, 4))), ret(m, 0)))
    stub(m, m.syms['get_color'], lambda: ret(m, 0x2945))
    stub(m, m.syms['send_msg'], lambda: (ev.append(('msg', hex(a(m, 0)), 'flag98=%d' % m.lw(s + 0x98))), ret(m, 0)))
    stub(m, m.syms['refresh_screen'], lambda: (ev.append('refresh'), ret(m, 0)))


TID = 0x7777                        # the loading thread's pthread_t in the checks


def worker(m, s, tid=TID):
    """share_info's worker with its thread id (+0x98, pthread_create's first argument); pthread_self = tid"""
    w = m.malloc(0xc0); m.sw(s + 0x94, w); m.sw(w + 0x98, tid); m.sw(w + 0xa0, 1)
    return w


def png_stubs(m, w, h, rows, cancel_after=None):
    """libpng for read_png + small_scale: a w x h RGBA picture; png_read_row counts rows (and sets b22_cancel)"""
    heap = m.malloc(64)
    for n in ('png_create_read_struct', 'png_create_info_struct'): stub(m, n, lambda: ret(m, heap))
    for n in ('png_set_read_fn', 'png_read_info', 'png_set_strip_16', 'png_set_palette_to_rgb', 'png_set_gray_to_rgb',
              'png_set_tRNS_to_alpha', 'png_set_filler', 'png_read_update_info', 'png_set_sig_bytes', 'png_get_sBIT',
              'png_get_valid', 'png_destroy_read_struct'):
        stub(m, n, lambda: ret(m, 0))
    stub(m, 'png_get_bit_depth', lambda: ret(m, 8)); stub(m, 'png_get_color_type', lambda: ret(m, 6))
    stub(m, 'png_get_image_width', lambda: ret(m, w)); stub(m, 'png_get_image_height', lambda: ret(m, h))
    stub(m, 'png_get_rowbytes', lambda: ret(m, 4 * w))
    stub(m, m.syms['print_png_info'], lambda: ret(m, 0))
    def row():
        rows[0] += 1
        if cancel_after and rows[0] == cancel_after: m.sw(A.CANCEL, 1)
        ret(m, 0)
    stub(m, 'png_read_row', row)


def check2(log, check):
    log('load_image (b22_limg: the cancel pointer in the loading thread only):')
    for patched in (False, True):
        for thread, flag in (('loading', 0), ('other', 0), ('loading', 1), ('other', 1)):
            m = machine(patched); quiet(m); s = share(m); worker(m, s)
            stub(m, 'pthread_self', lambda: ret(m, TID if thread == 'loading' else 0x1234))
            m.sw(A.CANCEL, flag)
            calls = []
            def lex():
                calls.append((a(m, 0), a(m, 1), a(m, 2), a(m, 3), a(m, 4), a(m, 5), a(m, 6))); ret(m, 0)
            stub(m, m.syms['load_image_ex'], lex)
            v = mipsemu.s32(m.call('load_image', 0x51000000, 0x52000000, 314, 68, stack_args=(777,)))
            if not patched or thread == 'other':
                exp, ev = [(0x51000000, 0x52000000, 314, 68, 777, 2, 0)], 0
            elif flag:
                exp, ev = [], -1
            else:
                exp, ev = [(0x51000000, 0x52000000, 314, 68, 777, 2, A.CANCEL)], 0
            check(calls == exp and v == ev,
                  f'{"B22  " if patched else "stock"} {thread} thread, b22_cancel {flag}: returns {v}, load_image_ex '
                  + (f'called, cancel pointer {calls[0][6]:#x}, other arguments as load_image\'s' if calls else 'not called'))
    log('read_jpeg with the cancel pointer (B22 code; 700 x 700 baseline to 314):')
    d = jpeg_bytes(make_picture(700, seed=7), False)
    cnt = {}
    for flag in (0, 1):
        m = machine(True); m.sw(A.CANCEL, flag)
        buf = m.malloc(len(d)); m.write(buf, d); bmp = m.malloc(0x40); m.count = 0
        v = mipsemu.s32(m.call('read_jpeg', buf, bmp, 314, 314, stack_args=(len(d), 2, A.CANCEL), limit=10 ** 11))
        cnt[flag] = (m.count, v)
    check(cnt[1][0] * 4 < cnt[0][0], f'b22_cancel 0: {cnt[0][0] / 1e6:.1f} M instructions; b22_cancel 1: '
          f'{cnt[1][0] / 1e6:.1f} M (stops at the first output row; returns {cnt[1][1]}, success, as small_scale)')
    log('load_image -> load_image_ex -> read_png -> small_scale (player code; libpng stubbed, 1200 x 1200 RGBA, '
        'b22_cancel set after row 40):')
    sig = b'\x89PNG\r\n\x1a\n' + bytes(56)
    full = []
    for patched, thread in ((False, 'loading'), (True, 'other'), (True, 'loading')):
        m = machine(patched); quiet(m); s = share(m); worker(m, s)
        stub(m, 'pthread_self', lambda: ret(m, TID if thread == 'loading' else 0x1234))
        rows = [0]; png_stubs(m, 1200, 1200, rows, cancel_after=40)
        buf = m.malloc(len(sig)); m.write(buf, sig); bmp = m.malloc(0x40)
        v = mipsemu.s32(m.call('load_image', buf, bmp, 314, 314, stack_args=(len(sig),), limit=10 ** 10))
        if not patched or thread == 'other':
            full.append(rows[0])
            check(rows[0] > 1180 and rows[0] == full[0] and v == 0, f'{"B22  " if patched else "stock"} {thread} thread: '
                  f'{rows[0]} rows read (all small_scale needs), returns {v}')
        else:   # small_scale tests the flag once per output row: 1200 / 314 input rows per output row
            check(40 <= rows[0] <= 44 and v == 0, f'B22   loading thread: {rows[0]} rows read, stops at the next output '
                  f'row after the flag; returns {v} (a cancelled read_png reports success: load_image_action\'s end '
                  'must test b22_cancel)')


class Lia:
    """load_image_action (real, with the real load_image / b22_limg) on one machine, load after load; load_image_ex,
    get_out_side_cover and the drawing stubbed; the loading thread is the worker's"""
    def __init__(self, patched, b15=False):
        self.m = m = machine(patched, b15=b15); quiet(m)
        self.s = s = share(m); self.w = worker(m, s)
        stub(m, 'pthread_self', lambda: ret(m, TID))
        for n in ('pthread_mutex_lock', 'pthread_mutex_unlock'): stub(m, n, lambda: ret(m, 0))
        self.ev = []; draw_stubs(m, s, self.ev)
        self.folder = 0; self.fail = False; self.on_load = None; self.n = 0
        stub(m, m.syms['get_out_side_cover'], lambda: ret(m, self.folder))
        def lex():
            self.n += 1
            self.ev.append(('load', a(m, 2), a(m, 6)))
            bm, n = a(m, 1), a(m, 2)
            bb = m.lw(bm + 0x14) or m.malloc(2 * n * n)
            m.write(bb, bytes([self.n & 0xff or 1]) * (2 * n * n)); m.sw(bm + 0x14, bb)
            m.sw(bm + 8, n); m.sw(bm + 0xc, n); m.sw(bm + 0x10, 2 * n)
            v = -1 if self.fail else 0
            if self.on_load: v = self.on_load(self.n, v)
            ret(m, v)
        stub(m, m.syms['load_image_ex'], lex)

    def string(self, t):
        p = self.m.malloc(len(t) + 1); self.m.write(p, t.encode() + b'\0'); return p

    def run(self, song, size=0, folder=None):
        m, s = self.m, self.s
        pp = m.malloc(8); m.sw(pp, self.string(song)); m.sw(s + 0x88, pp)
        m.sw(s + 0xa4, m.malloc(size) if size else 0); m.sw(s + 0xa8, size)
        self.folder = self.string(folder) if folder else 0
        m.sw(s + 0x9c, 0x55); m.sw(s + 0x124, 0x55)
        del self.ev[:]
        before = (m.read(m.lw(s + 0x64), 314 * 314 * 2), m.read(m.lw(s + 0xf0), 68 * 68 * 2))
        v = m.call('load_image_action', s)
        after = (m.read(m.lw(s + 0x64), 314 * 314 * 2), m.read(m.lw(s + 0xf0), 68 * 68 * 2))
        ev = self.ev
        r = dict(v=v, black=sum(1 for e in ev if isinstance(e, tuple) and e[0] in ('round_rect', 'circle') and e[2] == 'black'),
                 drawn=sum(1 for e in ev if isinstance(e, tuple) and e[0] in ('round_rect', 'circle') and e[2] == 'picture'),
                 loads=[e[1] for e in ev if e[0] == 'load'], msgs=sum(1 for e in ev if e[0] == 'msg'),
                 refresh=ev.count('refresh'), f98=m.lw(s + 0x98), same=before == after,
                 a4=m.lw(s + 0xa4), f9c=m.lw(s + 0x9c), f124=m.lw(s + 0x124), kind=m.lw(A.KIND),
                 after_load=[e for e in ev[next((i for i, e in enumerate(ev) if e[0] == 'load'), len(ev)):] if e[0] != 'load'])
        return r


def fmt(r):
    return (f'black {r["black"]}, cover drawn {r["drawn"]}, loads {r["loads"]}, messages {r["msgs"]}, +0x98 = {r["f98"]}'
            + (', bitmaps unchanged' if r['same'] else ''))


def check4b(log, check):
    log('the same cover (load_image_action, real, load after load; load_image_ex stubbed):')
    for b15 in (False, True):
        tag = 'B15 on ' if b15 else 'B15 off'
        L = Lia(True, b15)
        r = L.run('/m/A/01.mp3', 1000)
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2 and r['f98'] == 1,
              f'{tag} embedded, directory A, 1000 bytes (first): {fmt(r)}')
        r = L.run('/m/A/02.mp3', 1000)
        check(r['black'] == 0 and r['loads'] == [] and r['drawn'] == 2 and r['f98'] == 1 and r['same'] and r['msgs'] == 1
              and r['a4'] == 0 and r['f9c'] == 0 and r['f124'] == 1 and r['refresh'] == 1,
              f'{tag} embedded, directory A, 1000 bytes (next track): {fmt(r)}, copy released, 0x9c = 0, 0x124 = 1, refresh')
        r = L.run('/m/A/03.mp3', 1001)
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2, f'{tag} embedded, directory A, 1001 bytes: {fmt(r)}')
        r = L.run('/m/B/03.mp3', 1001)
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2, f'{tag} embedded, directory B, 1001 bytes: {fmt(r)}')
        r = L.run('/m/AB/03.mp3', 1001)
        check(r['black'] == 2 and r['loads'] == [314, 68], f'{tag} embedded, directory AB, 1001 bytes: {fmt(r)}')
        r = L.run('/m/A/04.mp3', folder='/m/A/album.png')
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2 and r['f98'] == 1,
              f'{tag} folder picture /m/A/album.png (after an embedded one): {fmt(r)}')
        r = L.run('/m/A/05.mp3', folder='/m/A/album.png')
        check(r['black'] == 0 and r['loads'] == [] and r['drawn'] == 2 and r['f98'] == 1 and r['same'] and r['msgs'] == 1,
              f'{tag} folder picture /m/A/album.png again: {fmt(r)}')
        r = L.run('/m/A/06.mp3', folder='/m/A/cover.png')
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2, f'{tag} folder picture /m/A/cover.png: {fmt(r)}')
        # a failed load: the same key decodes again
        L.fail = True
        r = L.run('/m/C/01.mp3', 2000)
        check(r['black'] == 2 and r['loads'] == [314] and r['drawn'] == 0 and r['f98'] == 0,
              f'{tag} embedded, directory C, 2000 bytes, decode fails, no folder picture: {fmt(r)}')
        L.fail = False
        r = L.run('/m/C/02.mp3', 2000)
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2 and r['f98'] == 1,
              f'{tag} embedded, directory C, 2000 bytes again, decode works: {fmt(r)}')
        r = L.run('/m/C/03.mp3')
        check(r['black'] == 0 and r['loads'] == [] and r['drawn'] == 0 and r['f98'] == 0,
              f'{tag} no cover at all: {fmt(r)} (the default cover at once)')
        r = L.run('/m/C/04.mp3', 2000)
        check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2,
              f'{tag} embedded, directory C, 2000 bytes after the default cover: {fmt(r)}')
    L = Lia(False)
    r1 = L.run('/m/A/01.mp3', 1000); r2 = L.run('/m/A/02.mp3', 1000)
    check(r1['loads'] == r2['loads'] == [314, 68] and not r1['black'] and not r2['black'],
          f'stock: the same album decodes every time ({fmt(r2)})')


def check4c(log, check):
    log('cancelled loads (load_image_action, real; b22_cancel set during the first decode):')
    for b15 in (False, True):
        tag = 'B15 on ' if b15 else 'B15 off'
        for site, kw in (('embedded', dict(size=1000)), ('folder picture', dict(folder='/m/A/album.png'))):
            for res in (0, -1):
                L = Lia(True, b15)
                L.run('/m/Z/01.mp3', 3000)                            # a cover on show
                def cancel(n, v):
                    L.m.sw(A.CANCEL, 1); return res
                L.on_load = cancel
                r = L.run('/m/A/01.mp3', **kw)
                check(r['black'] == 2 and len(r['loads']) == 1 and r['after_load'] == [] and r['v'] == 0
                      and r['f9c'] == 0x55 and r['f124'] == 0x55 and r['kind'] == 0,
                      f'{tag} {site}, the decode returns {res} with b22_cancel set: black first, then loads '
                      f'{r["loads"]}, nothing drawn, no message, 0x9c/0x124 untouched, key forgotten, returns')
                L.on_load = None; L.m.sw(A.CANCEL, 0)
                r = L.run('/m/A/02.mp3', **kw)
                check(r['black'] == 2 and r['loads'] == [314, 68] and r['drawn'] == 2 and r['f98'] == 1,
                      f'{tag} {site}, the same picture after the cancel: {fmt(r)}')
        L = Lia(True, b15)
        L.run('/m/A/01.mp3', 1000)
        L.m.sw(A.CANCEL, 1)
        r = L.run('/m/A/02.mp3', 1000)
        check(r['black'] == 0 and r['loads'] == [] and r['drawn'] == 0 and r['msgs'] == 0 and r['refresh'] == 0
              and r['kind'] == 0 and r['f9c'] == 0x55,
              f'{tag} a load that starts with b22_cancel set (the same picture): no black, no decode, nothing drawn, '
              f'no message, key forgotten')


def checks(log=print):
    ok = True
    def check(cond, what):
        nonlocal ok
        log(('  ok   ' if cond else '  FAIL ') + what)
        ok = ok and bool(cond)

    # 1. read_jpeg: the scale chosen, the output, and cases that must stay as stock
    log('read_jpeg (player code, static libjpeg), stock vs B22:')
    from PIL import Image
    im = make_picture(700, seed=7)
    for prog in (False, True):
        d = jpeg_bytes(im, prog)
        for t in (314, 68):
            r0 = read_jpeg(machine(False), d, t, t); r1 = read_jpeg(machine(True), d, t, t)
            ref = im.resize(r1[3].size, Image.LANCZOS)
            check(r0[0] == r1[0] == 0 and r0[3].size == r1[3].size == (t, t) and r1[1] < r0[1],
                  f'700 x 700 {"progressive" if prog else "baseline"} -> {t}: sizes {r0[3].size} / {r1[3].size}, '
                  f'{r0[1] / 1e6:.1f} -> {r1[1] / 1e6:.1f} M instructions, PSNR vs reference '
                  f'{psnr(r0[3], ref):.1f} / {psnr(r1[3], ref):.1f} dB')
    small = jpeg_bytes(make_picture(300, seed=3), False)
    for t in ((314, 314), (0, 0), (300, 0)):
        r0 = read_jpeg(machine(False), small, *t); r1 = read_jpeg(machine(True), small, *t)
        same = r0[0] == r1[0] and (r0[3] is None and r1[3] is None or r0[3].tobytes() == r1[3].tobytes())
        check(same, f'300 x 300 -> {t}: no scaling, output identical to stock (result {r0[0]} / {r1[0]})')
    wide = make_picture(1200, seed=9).crop((0, 0, 1200, 500))
    d = jpeg_bytes(wide, False)
    r0 = read_jpeg(machine(False), d, 314, 314); r1 = read_jpeg(machine(True), d, 314, 314)
    check(r0[0] == r1[0] == 0 and abs(r0[3].size[0] - r1[3].size[0]) <= 1 and r0[3].size[1] == r1[3].size[1],
          f'1200 x 500 -> 314 (fill): sizes {r0[3].size} / {r1[3].size} (scale 6/8)')
    wide = make_picture(2600, seed=9).crop((0, 0, 2600, 1300))
    d = jpeg_bytes(wide, False, 80)
    r0 = read_jpeg(machine(False), d, 314, 314); r1 = read_jpeg(machine(True), d, 314, 314)
    check(r0[0] == r1[0] == 0 and abs(r0[3].size[0] - r1[3].size[0]) <= 1 and r0[3].size[1] == r1[3].size[1],
          f'2600 x 1300 -> 314 (fill): sizes {r0[3].size} / {r1[3].size}, {r0[1] / 1e6:.0f} -> {r1[1] / 1e6:.0f} M '
          f'instructions (scale 2/8)')

    # 2. load_image: the cancel pointer (b22_limg), and the decoders stopping on it
    check2(log, check)

    # 3. b22_black on its own
    log('b22_black:')
    lab = A.labels()
    for b314, b68 in ((True, True), (True, False), (False, True), (False, False)):
        m = machine(True); s = share(m, b314, b68); ev = []; draw_stubs(m, s, ev)
        fr = m.malloc(0x100); m.sw(fr + 0xf8, s)
        save = m.r[30]; m.r[30] = fr
        v = m.call(lab['b22_black']); a1 = m.r[5]; m.r[30] = save
        # a bitmap not made yet (the first cover since the start) is made by init_bitmap and drawn black too
        exp = ['lock', ('clear', '0x7401'), ('round_rect', '0x7401', 'black', [0, 0, 314, 314], 15),
               ('circle', '0xfc01', 'black', 0x22, 0x22, 0x22), 'unlock', ('msg', '0x186ad', 'flag98=1'), 'refresh']
        dims = [(m.lw(s + off + 8), m.lw(s + off + 0xc), m.lw(s + off + 0x10)) for off in (0x50, 0xdc)]
        check(ev == exp and v == s and a1 == s + 0x50 and dims == [(314, 314, 628), (68, 68, 136)],
              f'bitmaps 314 {"yes" if b314 else "no (made)"}, 68 {"yes" if b68 else "no (made)"}: {ev}; '
              f'sizes {dims}; $v0, $a1 as the stock words')

    # 4. load_image_action, whole, with B15 off and on
    log('load_image_action (real; get_out_side_cover and the drawing stubbed; an embedded JPEG decoded for real):')
    pic = jpeg_bytes(make_picture(400, seed=4), False)
    for b15 in (False, True):
        for case in ('embedded', 'embedded, broken', 'folder picture', 'nothing', 'nothing, B15 track'):
            if case == 'nothing, B15 track' and not b15: continue
            for patched in (False, True):
                m = machine(patched, b15=b15); quiet(m); s = share(m); ev = []; draw_stubs(m, s, ev)
                m.sw(s + 0x98, 1)                    # the previous track's cover is on show
                m.sw(s + 0x88, m.malloc(8)); m.sw(m.lw(s + 0x88), m.malloc(16))
                if case.startswith('embedded'):
                    d = pic if case == 'embedded' else pic[:600] + bytes(len(pic) - 600)
                    buf = m.malloc(len(d)); m.write(buf, d); m.sw(s + 0xa4, buf); m.sw(s + 0xa8, len(d))
                path = m.malloc(32); m.write(path, b'/x/album.jpg\0')
                stub(m, m.syms['get_out_side_cover'], lambda: ret(m, path if case == 'folder picture' else 0))
                if b15 and case == 'nothing, B15 track': m.sw(0xb29a2c, 1)
                if not case.startswith('embedded'):
                    def li():
                        ev.append(('load_image', m.read(a(m, 0), 40).split(b'\0')[0].decode(), a(m, 2)))
                        bm = a(m, 1); n = a(m, 2)
                        bb = m.lw(bm + 0x14) or m.malloc(2 * n * n)
                        m.write(bb, b'\x34\x12' * (n * n)); m.sw(bm + 0x14, bb)
                        m.sw(bm + 8, n); m.sw(bm + 0xc, n); m.sw(bm + 0x10, 2 * n); ret(m, 0)
                    stub(m, m.syms['load_image'], li)
                # the mutex calls of the job
                for n in ('pthread_mutex_lock', 'pthread_mutex_unlock'): stub(m, n, lambda: ret(m, 0))
                m.call('load_image_action', s)
                shown = 'song' if m.lw(s + 0x98) else 'default'
                blacks = [e for e in ev if isinstance(e, tuple) and e[0] in ('round_rect', 'circle') and e[2] == 'black']
                pics = [e for e in ev if isinstance(e, tuple) and e[0] in ('round_rect', 'circle') and e[2] == 'picture']
                first_msg = next((e for e in ev if isinstance(e, tuple) and e[0] == 'msg'), None)
                desc = (f'{"B15 on " if b15 else "B15 off"} {"B22  " if patched else "stock"} {case:20s}: '
                        f'black {len(blacks)}, cover drawn {len(pics)}, shown at the end: {shown}, '
                        f'messages {sum(1 for e in ev if isinstance(e, tuple) and e[0] == "msg")}'
                        + (f', loads {[e[1] for e in ev if isinstance(e, tuple) and e[0] == "load_image"]}' if not case.startswith('embedded') else ''))
                if not patched:
                    good = not blacks
                elif case in ('embedded', 'folder picture') or case == 'nothing, B15 track':
                    good = len(blacks) == 2 and len(pics) == 2 and shown == 'song' and ev.index(blacks[0]) < ev.index(pics[0]) \
                        and first_msg == ('msg', '0x186ad', 'flag98=1')
                elif case == 'embedded, broken':
                    good = len(blacks) == 2 and not pics and shown == 'default'
                else:
                    good = not blacks and not pics and shown == 'default'
                check(good, desc)

    # 4b. the same cover is not decoded again; 4c. cancelled loads
    check4b(log, check)
    check4c(log, check)

    # 5. b22_wait and load_image_callback
    log('b22_wait / load_image_callback:')
    for watchers in (1, 0):
        for busy in (0, 3):
            m = machine(True); quiet(m); s = share(m, watchers=watchers); ev = []
            w = m.malloc(0xc0); m.sw(s + 0x94, w)
            m.sw(w + 0xa0, 0 if busy else 1); m.sw(w + 0x90, m.malloc(16) if busy else 0)
            old = m.malloc(64); m.sw(s + 0xa4, old)
            cnt = [0]
            def lock():
                ev.append(('lock', 'worker' if a(m, 0) == w else hex(a(m, 0) - s))); ret(m, 0)
            def unlock():
                ev.append(('unlock', 'worker' if a(m, 0) == w else hex(a(m, 0) - s))); ret(m, 0)
            flags = []
            m.sw(A.CANCEL, 1)                           # also cleared when it was left set
            def usleep():
                cnt[0] += 1; ev.append('usleep'); flags.append(m.lw(A.CANCEL))
                if cnt[0] == busy: m.sw(w + 0xa0, 1); m.sw(w + 0x90, 0)     # the job ends
                ret(m, 0)
            stub(m, 'pthread_mutex_lock', lock); stub(m, 'pthread_mutex_unlock', unlock); stub(m, 'usleep', usleep)
            stub(m, 'free', lambda: (ev.append(('free', 'old' if a(m, 0) == old else hex(a(m, 0)))), ret(m, 0)))
            stub(m, m.syms['clear_work_queue'], lambda: (ev.append('clear_queue'), ret(m, 0)))
            stub(m, m.syms['post_worker_job'], lambda: (ev.append('post'), ret(m, 0)))
            stub(m, m.syms['wait_worker_idle'], lambda: (ev.append('stock_wait'), ret(m, 0)))
            newpic = m.malloc(32)
            stub(m, m.syms['get_pic_data_len'], lambda: ret(m, 32))
            stub(m, m.syms['get_inner_pic'], lambda: ret(m, newpic))
            stub(m, m.syms['free_arm_is_enough'], lambda: ret(m, 0))
            def calloc():
                ev.append('copy'); ret(m, m.malloc(a(m, 0) * a(m, 1)))
            stub(m, 'calloc', calloc)
            m.call('load_image_callback', s)
            evs = [e for e in ev if e not in ('usleep',)]
            nus = ev.count('usleep')
            exp = (['clear_queue'] if watchers else []) + \
                  [('lock', 'worker')] + [('unlock', 'worker'), ('lock', 'worker')] * (busy) + \
                  [('free', 'old'), ('unlock', 'worker'), ('lock', '0xac'), 'copy', ('unlock', '0xac')] + \
                  (['post'] if watchers else [])
            check(evs == exp and nus == busy and m.lw(s + 0x9c) == (0 if watchers else 1) and flags == [1] * busy
                  and m.lw(A.CANCEL) == 0,
                  f'cover view {"open  " if watchers else "closed"}, loading thread busy for {busy} polls: {evs}; '
                  f'b22_cancel while polling {flags}, after 0')
    # stop flag and no worker
    m = machine(True); quiet(m); s = share(m); ev = []
    w = m.malloc(0xc0); m.sw(w + 0x9c, 1); m.sw(s + 0xa4, 0x1234)
    stub(m, 'pthread_mutex_lock', lambda: (ev.append('lock'), ret(m, 0)))
    stub(m, 'pthread_mutex_unlock', lambda: (ev.append('unlock'), ret(m, 0)))
    stub(m, 'free', lambda: (ev.append('free'), ret(m, 0)))
    m.call(lab['b22_wait'], w); m.call(lab['b22_wait'], 0)
    check(ev == ['lock', 'unlock'] and m.lw(s + 0xa4) == 0x1234 and m.lw(A.CANCEL) == 0,
          f'worker stopping: no wait, nothing freed, b22_cancel untouched ({ev}); no worker: returns')
    return ok
