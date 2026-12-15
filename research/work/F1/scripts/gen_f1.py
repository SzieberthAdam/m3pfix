"""Build F1 (the ReplayGain setting takes effect) for the FW1.1.1 player (research/investigations/F1.md).

Usage: python -E -P gen_f1.py <stock player> <out dir>
Writes <out dir>/patch.json after checking the cave, the hook sites, the overlap and the emulation cases.
f1_asm.py holds the new code, f1_emu.py the emulator and the synthetic test files.

Edits
  1. 0x4ab5a8 request_decoder_handler: jal .pic.av_open -> jal f1_open.  After the open it reads the ReplayGain tags
     and stores two factors (Album mode, Track mode) for this stream, by its play file index (handle +0x404b4).
  2. 0x4b1618 deal_pcm_proc: jal get_eq_handler -> jal f1_apply.  Scales the output buffer (0x50($fp), length
     0x58($fp)) with the factor of the stream that is writing (av_wo_index_stack[0]) for the current setting, clamps
     to 24 bits, and goes on to get_eq_handler.  Off or factor 1.0: nothing is touched.
  3. 0x8cfd7c / 0x8cfdbc mov_read_udta_string: the two replaygain *_gain compares ignore case; f1_mov keeps peaks too.
  4. 0x8c035c asf_read_header: f1_wma keeps the four values (stock only prints them).
  5. 0x557d90, 0x557dc0..0x557dcf Play settings: a tenth row "ReplayGain" (f1_draw, f1_click).
  6. the cave: the dead gapless.c group (gapless_thread, start_gapless, end_gapless) 0x4af2e0-0x4b00d3.
"""
import glob
import hashlib
import json
import math
import os
import random
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from f1_asm import (Asm, gen_cave, g, CAVE, G, G_END, SLOT, TAB, KEYS, D10, WO_STACK, AV_OPEN, GET_EQ_HANDLER,
                    GET_TEXT, NOTIFY, REFRESH, DRAW_TEXT_ROW, STOCK_DRAW, STOCK_CLICK, PLT)
from f1_emu import (Player, f32, fbits, bitsf, flac, ogg, id3, txxx, apev2, iff, syncsafe)
from elftools.elf.elffile import ELFFile

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
E_OPEN, E_PCM, E_MOV1, E_MOV2, E_WMA = 0x4ab5a8, 0x4b1618, 0x8cfd7c, 0x8cfdbc, 0x8c035c
E_COUNT, E_VIEW = 0x557d90, 0x557dc0
SYM = {}


def db(x, pk=None):
    f = 10 ** (x / 20)
    return max(1.0, min(f, 1 / pk)) if pk and f > 1 else f


def test_tags(img, lab):
    n = 0
    audio = b'\xff\xfb\x90\x00' + bytes(400)

    def case(name, data, want, **o):
        nonlocal n
        got = Player(img, lab).open('/x/a.bin', data, **o)
        assert all(abs(a - b) < 1e-5 * max(1, b) for a, b in zip(got, want)), (name, got, want)
        n += 1
        print(f'  {name}: album {got[0]:.5f}, track {got[1]:.5f}')
    up = [b'TITLE=x', b'REPLAYGAIN_TRACK_GAIN=-6.50 dB', b'REPLAYGAIN_TRACK_PEAK=0.98',
          b'REPLAYGAIN_ALBUM_GAIN=-8.00 dB', b'REPLAYGAIN_ALBUM_PEAK=1.000000', b'DATE=2000']
    low = [t.lower() for t in up]
    both, one = (db(-8), db(-6.5)), (1.0, 1.0)
    tg = lambda *t: flac([b'REPLAYGAIN_' + x for x in t])
    case('FLAC upper case', flac(up), both)
    case('FLAC lower case', flac(low), both)
    case('FLAC without the dB unit', flac([b'replaygain_track_gain=-6.5']), (db(-6.5),) * 2)
    case('FLAC album gain only', tg(b'ALBUM_GAIN=-3 dB'), (db(-3),) * 2)
    case('FLAC 300 KB picture before the comments', flac(up, 300000), both)
    case('FLAC 70 KB comment first: the splitter strings', flac([b'X=' + b'y' * 70000] + up), both,
         ag=b'-8.00 dB', tg=b'-6.50')
    case('FLAC behind an ID3v2 tag', id3([(b'TIT2', b'\0x')]) + flac(up), both)
    case('no tags', flac([b'TITLE=x']), one)
    case('+6 dB, no peak', tg(b'TRACK_GAIN=+6.00 dB'), (db(6),) * 2)
    case('+6 dB, peak 0.7', tg(b'TRACK_GAIN=+6.00 dB', b'TRACK_PEAK=0.7'), (1 / .7,) * 2)
    case('+6 dB, peak 1.2', tg(b'TRACK_GAIN=+6.00 dB', b'TRACK_PEAK=1.2'), one)
    case('+6 dB, peak 0', tg(b'TRACK_GAIN=+6.00 dB', b'TRACK_PEAK=0.000000'), (db(6),) * 2)
    case('-1 dB, peak 1.2 (a cut is not limited)', tg(b'TRACK_GAIN=-1.00 dB', b'TRACK_PEAK=1.2'), (db(-1),) * 2)
    case('track +6 peak 0.7, album +2 peak 0.5',
         tg(b'TRACK_GAIN=6 dB', b'TRACK_PEAK=0.7', b'ALBUM_GAIN=2 dB', b'ALBUM_PEAK=0.5'), (db(2), 1 / .7))
    case('absurd +64 dB', tg(b'TRACK_GAIN=64.00 dB'), one)
    case('absurd -200 track, album fine', tg(b'TRACK_GAIN=-200 dB', b'ALBUM_GAIN=-2 dB'), (db(-2),) * 2)
    case('+51 dB is capped at factor 200', tg(b'TRACK_GAIN=51 dB'), (200.0,) * 2)
    case('-51 dB', tg(b'TRACK_GAIN=-51 dB'), (db(-51),) * 2)
    case('unparsable text', tg(b'TRACK_GAIN=unknown', b'ALBUM_GAIN= ', b'TRACK_GAIN='), one)
    case('nan and inf', tg(b'TRACK_GAIN=nan dB', b'ALBUM_GAIN=inf dB'), one)
    case('longer keys', tg(b'TRACK_GAIN_X=-9 dB', b'TRACK_GAINS=-9 dB'), one)
    case('broken comment length', flac(up)[:60] + b'\xff\xff\xff\x7f' * 20, one)
    case('truncated FLAC', flac(up)[:80], one)
    case('OGG upper case', ogg(up), both)
    case('OGG lower case, small pages', ogg([b'A=' + b'b' * 900] + low, 300), both)
    case('OGG comments over several pages', ogg([b'A=' + b'b' * 20000] + up), both)
    case('OGG 100 KB comment first: the splitter strings', ogg([b'A=' + b'b' * 100000] + up), both, ag=b'-8.00 dB',
         tg=b'-6.50 dB')
    G4 = [('REPLAYGAIN_TRACK_GAIN', '-6.50 dB'), ('REPLAYGAIN_ALBUM_GAIN', '-8.00 dB'), ('REPLAYGAIN_TRACK_PEAK', '0.98')]
    fr = lambda enc=0, t=G4: [(b'TXXX', txxx(k, v, enc)) for k, v in t]
    for ver in (3, 4):
        for enc in (0, 1, 'be') + ((2, 3) if ver == 4 else ()):
            case(f'ID3v2.{ver}, text encoding {enc}, after a 200 KB cover',
                 id3([(b'TIT2', b'\0x'), (b'APIC', b'\x99' * 200000)] + fr(enc), ver) + audio, both)
    case('ID3v2.3 lower case, no dB unit', id3(fr(0, [(k.lower(), v.split()[0]) for k, v in G4])) + audio, both)
    case('ID3v2.4 extended header', id3(fr(), 4, ext=True) + audio, both)
    case('ID3v2.3 extended header', id3(fr(), 3, ext=True) + audio, both)
    case('ID3v2.4 with plain sizes',
         id3([(b'APIC', b'\x99' * 1000), (b'COMM', b'\x99' * 200)] + fr(), 4, plain=True) + audio, both)
    case('ID3v2.2 is ignored', b'ID3\2\0\0' + syncsafe(50) + b'TXX' + bytes(47) + audio, one)
    case('ID3 tag cut short', id3(fr(), pad=0)[:40], one)
    case('ID3 UTF-16 positive gain, limited by the peak',
         id3(fr(1, [('replaygain_track_gain', '+4.00 dB'), ('replaygain_track_peak', '0.8')])) + audio, (1 / .8,) * 2)
    case('MP3 with a splitter string only', audio, (db(-6.5),) * 2, tg=b'-6.50 dB')
    A = [(b'REPLAYGAIN_TRACK_GAIN', b'-6.50 dB'), (b'replaygain_album_gain', b'-8.00'), (b'Title', b'x'),
         (b'MP3GAIN_MINMAX', b'1,2')]
    case('APEv2 at the end', audio + apev2(A), both)
    case('APEv2 before ID3v1, 150 KB cover first', audio + apev2([(b'Cover Art (Front)', b'\x99' * 150000)] + A, True), both)
    case('APEv2 broken size', audio + apev2(A)[:-20] + b'\xff' * 4 + bytes(16), one)
    case('ID3 wins over APEv2', id3(fr(0, G4[:1])) + audio + apev2([(b'REPLAYGAIN_TRACK_GAIN', b'+9 dB')]), (db(-6.5),) * 2)
    T = id3(fr())
    case('WAV, id3 chunk', iff([(b'fmt ', bytes(16)), (b'data', bytes(40001)), (b'id3 ', T)], False), both)
    case('AIFF, ID3 chunk', iff([(b'COMM', bytes(18)), (b'SSND', bytes(40001)), (b'ID3 ', T)], True), both)
    case('WAV without tags', iff([(b'fmt ', bytes(16)), (b'data', bytes(4000))], False), one)
    case('M4A through the hook, with a peak', b'\0\0\0\x20ftypM4A ' + bytes(300), (db(-8), 1 / .9), codec=2,
         kv=[(b'REPLAYGAIN_TRACK_GAIN', b'+3.00 dB'), (b'replaygain_track_peak', b'0.9'), (b'Replaygain_Album_Gain', b'-8.00 dB')])
    case('DSD with tags is never scaled', audio + apev2(A), one, codec=0x17)
    case('DSF with tags too', id3(fr()), one, codec=0x16, tg=b'-6.50 dB')
    case('empty file', b'', one)
    case('3-byte file', b'ID3', one)
    case('the second open fails: the splitter strings', None, (db(-2),) * 2, ag=b'-2 dB')
    p = Player(img, lab); p.c.m.w32(TAB, 0x12345678)
    assert p.open('/x/a', b'', fail=1, index=-1) == 0 and p.open('/x/b', flac(up), flags=1, index=-1)
    assert p.reads == 0 and p.c.m.r32(TAB) == 0x12345678
    print('  a failed open and an info-only open (library scan): no file read, no factor stored')
    rnd = random.Random(1)
    seeds = [flac(up), ogg(up), id3(fr(1), 4) + audio, audio + apev2(A, True), iff([(b'fmt ', bytes(16)), (b'ID3 ', T)], True)]
    for k in range(200):
        b = bytearray(seeds[k % 5])
        for _ in range(rnd.randint(1, 12)):
            at = rnd.randrange(min(len(b), 600)) if rnd.random() < .7 else -rnd.randint(1, min(len(b), 400))
            b[at] = rnd.choice((0, 255, 128, rnd.randrange(256)))
        a_, t_ = Player(img, lab).open('/x/r', bytes(b[:rnd.choice((len(b), rnd.randrange(len(b))))]))
        assert 0.0028 < a_ <= 200 and 0.0028 < t_ <= 200, (k, a_, t_)
    print(f'  {n} tag cases and 200 damaged files: checked')


def pcm_player(img, lab=None, eq=0, strat=0, codec=5, ring=0x20000, spdif=(0, 0)):
    """The real alsa_av_wo_write -> proc_conver_pcm_data -> proc_pcm_data -> deal_pcm_proc, writing into a ring."""
    p = Player(img, lab); c, m = p.c, p.c.m
    m.w32(0xaf473c, SYM['deal_pcm_proc'])       # pcm_data_proc
    p.iis, p.ring = c.alloc(0x200), c.alloc(ring)
    m.w32(SYM['audio_alsa_iis'], p.iis)         # a pointer variable
    for o, v in ((0, 1), (0x48, 2), (0x4c, 44100), (0x7c, ring), (0x88, ring), (0x8c, p.ring)): m.w32(p.iis + o, v)
    m.w32(p.ps + 0x58, codec << 16)
    for k, v in enumerate((0, 0xffffffff, 0xffffffff)): m.w32(WO_STACK + 4 * k, v)
    c.stubs.update({SYM['ar_manager_get_current_strategy']: lambda c: strat, SYM['get_eq_config']: lambda c: eq,
                    SYM['get_output_mode']: lambda c: spdif[0], SYM['sys_config_get_spdif_mode']: lambda c: spdif[1],
                    SYM['av_delay']: lambda c: 0})
    return p


def write(p, idx, samples):
    """av_wo_write of one chunk; returns the words that reached the ring, None when the stream is not the first."""
    c, m, n = p.c, p.c.m, 4 * len(samples)
    src = c.alloc(n); raw = struct.pack(f'<{len(samples)}i', *samples); c.put(src, raw)
    w0 = m.r32(p.iis + 0x78)
    got = c.call(SYM['alsa_av_wo_write'], 0, idx, src, n)
    assert c.get(src, n) == raw, 'source changed'
    if got == 0: return None
    assert got == n
    size = m.r32(p.iis + 0x7c)
    return list(struct.unpack(f'<{len(samples)}i', bytes(m.rb(p.ring + (w0 + k) % size) for k in range(n))))


def scaled(x, f): return max(-8388608, min(8388607, math.trunc(f32(f32(x) * f))))


SAMPLES = [0, 1, -1, 2, 1000, -1000, 8388607, -8388608, 4194304, -4194304, 7000000, -7000000, 5, 6, 123456, -654321] * 2


def test_pcm(stock, img, lab):
    up = lambda a, t: flac([b'REPLAYGAIN_ALBUM_GAIN=%+.2f dB' % a, b'REPLAYGAIN_TRACK_GAIN=%+.2f dB' % t])
    n = 0
    for eq in (0, 3, 8):
        for strat, spdif in ((0, (0, 0)), (0, (2, 1)), (1, (0, 0)), (2, (0, 0))):
            for codec in (5, 0x16, 0x17, 0x18):
                for vol in (1.0, 0.25):
                    outs = []
                    for im, mode, fac in ((stock, 0, .5), (img, 0, .5), (img, -1, .5), (img, 3, .5), (img, 2, 1.0)):
                        p = pcm_player(im, lab, eq, strat, codec, spdif=spdif)
                        for o in (0x794, 0x798): p.c.m.w32(p.ps + o, fbits(vol))
                        for k in range(6): p.c.m.w32(TAB + 4 * k, fbits(fac))
                        p.mode(mode)
                        outs.append(write(p, 0, SAMPLES))
                    assert outs[0] is not None and all(o == outs[0] for o in outs), (eq, strat, codec, vol)
                    n += 1
    print(f'  Off, an invalid setting, or factor 1.0: the ring holds the same bytes as stock ({n} combinations of EQ, output, codec and volume)')
    for eq, strat, vol in ((0, 0, 1.0), (3, 0, 1.0), (0, 1, 1.0), (8, 0, 0.25), (0, 2, 0.3)):
        for a, t in ((-8, -6.5), (12, 24)):
            p = pcm_player(img, lab, eq, strat)
            for o in (0x794, 0x798): p.c.m.w32(p.ps + o, fbits(vol))
            fa, ft = p.open('/x/a', up(a, t), index=0)
            base = [math.trunc(f32(f32(x) * f32(vol))) for x in SAMPLES] if eq >= 8 or strat == 2 else SAMPLES
            for mode, f in ((0, None), (1, fa), (2, ft), (0, None)):
                p.mode(mode)
                got = write(p, 0, SAMPLES)
                assert got == (base if f is None else [scaled(x, f) for x in base]), (eq, strat, vol, a, mode)
                if a == 12 and f and vol == 1: assert max(got) == 8388607 and min(got) == -8388608
    print('  setting changed during playback, headphone / EQ preset / USB / custom EQ / Bluetooth: scaled once, clamped at +12 and +24 dB')
    p = pcm_player(img, lab, 0, 2); p.mode(1)               # the volume changes during playback
    fa = p.open('/x/a', up(-4, 0), index=0)[0]
    for vol in (0.5, 0.1, 1.0):
        for o in (0x794, 0x798): p.c.m.w32(p.ps + o, fbits(vol))
        assert write(p, 0, SAMPLES) == [scaled(math.trunc(f32(f32(x) * f32(vol))), fa) for x in SAMPLES]
    print('  volume changed during playback (Bluetooth digital volume): volume and gain multiply')
    dsd = [0x05696969, 0x00fa6969, -0x05696a, 0x7fffffff, -0x80000000, 12345678, 0, -1]
    for strat, spdif in ((0, (0, 0)), (0, (2, 1)), (1, (0, 0)), (2, (0, 0))):
        out = []
        for im in (stock, img):
            p = pcm_player(im, lab, 0, strat, 0x17, spdif=spdif); p.mode(2)
            if im is img: p.open('/x/a', up(-8, -8), index=0, codec=0x17)
            out.append(write(p, 0, dsd))
        assert out[0] == out[1]
    print('  DSD / DoP with the setting on: identical to stock on every output')
    # two streams: B is opened while A still plays; A's wo is destroyed; only later does the player swap (B1)
    p = pcm_player(img, lab); m = p.c.m; p.mode(2)
    same = lambda idx, f: write(p, idx, SAMPLES) == [scaled(x, f) for x in SAMPLES]
    fa = p.open('/x/a', up(0, -6), index=0)[1]
    assert same(0, fa)
    fb = p.open('/x/b', up(0, -12), index=1)[1]; m.w32(WO_STACK + 4, 1)
    assert same(0, fa) and write(p, 1, SAMPLES) is None and same(0, fa)
    m.w32(WO_STACK, 1); m.w32(WO_STACK + 4, 0xffffffff)
    assert same(1, fb)
    fc = p.open('/x/c', up(0, -3), index=0)[1]; m.w32(WO_STACK + 4, 0)
    assert same(1, fb)
    m.w32(WO_STACK, 0); m.w32(WO_STACK + 4, 0xffffffff)
    assert same(0, fc) and len({fa, fb, fc}) == 3
    p = pcm_player(img, lab); m = p.c.m; p.mode(1)
    f = p.open('/x/a', up(-5, 0), index=0)[0]
    for o in (0x74, 0x78): m.w32(p.iis + o, 0x20000 - 64)
    assert same(0, f)
    print("  pre-opened next track, gapless switch before the player's swap, index reuse, ring wrap: every sample has its own track's gain")


def test_readers(img, lab, gp):
    """The compare sequences of the M4A and WMA readers, run as they stand in the patched player."""
    p = Player(img, lab); c, m = p.c, p.c.m
    s = lambda b: (lambda a: (c.put(a, b), a)[1])(c.alloc(len(b) + 1))

    def run(site, ends, regs):
        hits = []
        def end(e):
            def fn(c): hits.append(e); c.r[31] = g.RET
            return fn
        for e in ends: c.stubs[e] = end(e)
        for k in range(4): m.w32(SLOT + 4 * k, 0x447a0000)
        sp = 0x7fd00000; m.w32(sp + 0x18, gp)
        c.r[:] = [0] * 32; c.r[29], c.r[28] = sp, gp
        for k, v in regs.items(): c.r[g.R[k]] = v
        keep = c.r[16:24]
        c.run(site)
        assert c.r[16:24] == keep and c.r[29] == sp
        for e in ends: del c.stubs[e]
        return hits[0], [round(bitsf(m.r32(SLOT + 4 * k)), 4) for k in range(4)]
    alb, trk, out = 0x8d098c, 0x8d0038, 0x8cfdcc
    for key, want, slot in ((b'replaygain_album_gain', alb, 1), (b'REPLAYGAIN_ALBUM_GAIN', alb, 1),
                            (b'replaygain_track_gain', trk, 3), (b'REPLAYGAIN_TRACK_GAIN', trk, 3),
                            (b'REPLAYGAIN_TRACK_PEAK', out, 2), (b'replaygain_album_peak', out, 0), (b'Some Id', out, None)):
        got = run(0x8cfd6c, (alb, trk, out), {'s0': s(key), 's3': s(b'-3.25 dB')})
        assert got == (want, [-3.25 if k == slot else 1000.0 for k in range(4)]), (key, got)
    ends = (0x8c03e8, 0x8c041c, 0x8c0404, 0x8c03cc, 0x8bf688)
    for key, want, slot in ((b'replaygain_album_gain', ends[0], 1), (b'REPLAYGAIN_TRACK_GAIN', ends[4], 3),
                            (b'replaygain_track_peak', ends[3], 2), (b'WM/Year', ends[4], None)):
        got = run(0x8c034c, ends, {'s7': s(key), 's4': s(b'0.5')})
        assert got == (want, [0.5 if k == slot else 1000.0 for k in range(4)]), (key, got)
    print('  M4A and WMA readers: the hooked compare sequences take the stock exits and keep the values')


def test_ui(img, lab):
    p = Player(img, lab); c, m, r = p.c, p.c.m, p.c.r
    log, text = [], {}

    def get_text(c):
        k = (c.cstr(r[4]).decode(), c.cstr(r[5]).decode()); a = c.alloc(16); text[a] = k
        return a
    put = lambda *regs, name: lambda c: log.append((name,) + tuple(r[k] for k in regs))
    c.stubs.update({GET_TEXT: get_text, NOTIFY: put(4, name='notify'), REFRESH: put(name='refresh'),
                    STOCK_CLICK: put(4, 5, 6, name='stock click'), STOCK_DRAW: put(4, 5, 6, 7, name='stock draw'),
                    DRAW_TEXT_ROW: lambda c: log.append(('row', r[4], r[5], r[6], r[7], m.r32(r[29] + 16)))})
    view, priv = c.alloc(0x100), c.alloc(16)
    m.w32(view + 0x80, priv); m.w32(priv + 4, 0x111); m.w32(priv + 8, 0x222)

    def take(): out = list(log); log.clear(); return out
    for idx in range(9):
        m.w32(view + 0x84, idx); m.w32(view + 0x8c, 1)
        c.call(lab['f1_click'], view, 5, 6); c.call(lab['f1_draw'], 1, view, 3, 4)
        assert take() == [('stock click', view, 5, 6), ('stock draw', 1, view, 3, 4)] and m.r32(view + 0x8c) == 1
    m.w32(view + 0x84, 9)
    seen = []
    for k in range(4):
        m.w32(view + 0x8c, 1)
        c.call(lab['f1_draw'], 1, view, 3, 4)
        assert take() == [('row', view, lab['f1_title'], 0x111, lab['f1_value'], 0x222), ('stock draw', 1, view, 3, 4)]
        assert m.r32(view + 0x8c) == 0 and text[c.call(lab['f1_title'], view)] == ('playset', 'gain')
        seen.append((m.r32(p.cfg + 0x34), text[c.call(lab['f1_value'], view)]))
        c.call(lab['f1_click'], view, 5, 6)
        assert take() == [('notify', view), ('refresh',)]
    assert seen == [(0, ('playset', 'off')), (1, ('playset', 'album')), (2, ('playset', 'track')), (0, ('playset', 'off'))]
    c.call(lab['f1_draw'], 1, view, 3, 4); assert take() == [('stock draw', 1, view, 3, 4)]
    p.mode(77); c.call(lab['f1_click'], view, 5, 6); assert m.r32(p.cfg + 0x34) == 0
    c.stubs.clear(); got = []

    def create(c): got.append((r[4], r[5])); r[31] = g.RET
    c.stubs[SYM['create_click_able_view']] = create
    r[29] = 0x7fd00000
    c.run(SYM['get_play_setting_item_view']); assert got == [(lab['f1_draw'], lab['f1_click'])], got
    r[29] = 0
    assert c.call(SYM['get_play_setting_count'], 0) == 10
    print('  Play settings: rows 0-8 stock, row 9 cycles Off / Album / Track')


def all_mods(stock):
    """The stock player with every fixed edit of src/mods.c (all switches on), F1's own rows left out."""
    img, n = bytearray(stock), 0
    src = open(os.path.join(root, 'src', 'mods.c'), encoding='utf-8').read()
    for name, idn, body in re.findall(r'static const ModEdit (E_\w+)\[\] = \{ /\* (\w+)(.*?)\n\};', src, re.S):
        if idn == 'F1': continue
        for off, size, old, new in re.findall(r'\{0x([0-9a-f]+)u,\s*(\d+),\s*"([^"]*)",\s*"([^"]*)"', body):
            o, k = int(off, 16), int(size)
            old, new = (bytes(int(x, 16) for x in re.findall(r'\\x([0-9a-f]{2})', s)) for s in (old, new))
            assert len(old) == len(new) == k and img[o:o + k] == old, (name, off)
            img[o:o + k] = new; n += 1
    return bytes(img), n


def main():
    player, out_dir = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    funcs = [(s['st_value'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
             if s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT', 'STT_NOTYPE')]
    for va, name in sorted(funcs, reverse=True): SYM[name] = va
    assert SYM['deal_pcm_proc'] == 0x4b1304
    gp = struct.unpack_from('<I', elf.get_section_by_name('.reginfo').data(), 20)[0]
    ins = g.text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']

    # the cave is dead, the .bss words are free, the constants are there, the PLT stubs are the named functions
    starts = {s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()
              if s['st_info']['type'] == 'STT_FUNC' and CAVE[0] <= s['st_value'] < CAVE[1]}
    # get_id3v2_info_read has lui 0x4b for the frame id 'TRK'; the register is reloaded before these two instructions
    # (ori $v0,$v0,0x80 on a flag word, addiu $v0,$v0,1 on a string pointer), so they are no addresses
    g.check_dead(stock, [x for x in ins if x.address not in (0x8dd484, 0x8dd4a4)], segs, *CAVE, starts)
    assert starts == {SYM['gapless_thread'], SYM['start_gapless'], SYM['end_gapless']} and min(starts) == CAVE[0]
    assert SYM['check_file_type'] == CAVE[1]
    bss = elf.get_section_by_name('.bss')
    assert bss['sh_addr'] + bss['sh_size'] <= G and G_END <= 0xb29e00
    assert not [b for b in g.check_bss_unused(ins, G, G_END) if G <= int(b[2], 16) < G_END]
    for k, name in enumerate((b'album_peak', b'album_gain', b'track_peak', b'track_gain')):
        assert stock[KEYS + 24 * k - BASE:][:22] == b'replaygain_' + name + b'\0'
    assert struct.unpack_from('<d', stock, D10 - BASE) == (10.0,)
    rel = elf.get_section_by_name('.rel.plt'); ds = elf.get_section(rel['sh_link'])
    slot = {x['r_offset']: ds.get_symbol(x['r_info_sym']).name for x in rel.iter_relocations()}
    for name, va in PLT.items():
        w0, w1 = struct.unpack_from('<II', stock, va - BASE)
        t = ((w0 & 0xffff) << 16) + (w1 & 0xffff) - (0x10000 if w1 & 0x8000 else 0)
        assert slot[t] == name, (name, slot.get(t))

    code, lab = gen_cave()
    assert CAVE[0] + len(code) <= CAVE[1], len(code)
    edits = [(CAVE[0], code, f'cave in the dead gapless.c group: the f1_* routines and their strings ({len(code)} bytes)')]
    word = lambda va: struct.unpack_from('<I', stock, va - BASE)[0]
    jal = lambda t: 3 << 26 | t >> 2
    assert word(E_OPEN) == jal(AV_OPEN) and word(E_OPEN + 4) == 0
    assert word(E_PCM) == jal(GET_EQ_HANDLER) and word(E_PCM + 4) == 0
    assert all(word(v) == 0x0320f809 for v in (E_MOV1, E_MOV2, E_WMA)) and word(E_COUNT) == 0x24020009

    def one(va, build, note):
        a = Asm(va); a.lab.update(lab); build(a); edits.append((va, a.code(), note))
    def view(a):
        a.lui('v0', g.hi(lab['f1_draw'])); a.addiu('a0', 'v0', g.lo(lab['f1_draw']))
        a.lui('v0', g.hi(lab['f1_click'])); a.addiu('a1', 'v0', g.lo(lab['f1_click']))
    one(E_OPEN, lambda a: a.jal('f1_open'), 'request_decoder_handler: jal .pic.av_open -> jal f1_open')
    one(E_PCM, lambda a: a.jal('f1_apply'), 'deal_pcm_proc: jal get_eq_handler -> jal f1_apply')
    one(E_COUNT, lambda a: a.addiu('v0', 'zero', 10), 'get_play_setting_count: 9 -> 10 rows')
    one(E_VIEW, view, 'get_play_setting_item_view: item_view_draw, on_item_click -> f1_draw, f1_click')
    one(E_WMA, lambda a: a.jal('f1_wma'), 'asf_read_header, first replaygain compare: jalr $t9 (strncmp) -> jal f1_wma')
    one(E_MOV1, lambda a: a.jal('f1_mov'), 'mov_read_udta_string, replaygain_album_gain: jalr $t9 (strncmp) -> jal f1_mov')
    one(E_MOV2, lambda a: a.jal(PLT['strncasecmp']),
        'mov_read_udta_string, replaygain_track_gain: jalr $t9 (strncmp) -> jal strncasecmp')
    for va, c, _ in edits[1:]:
        bt = g.branch_targets(ins, va + 4, va + len(c), exclude=(0, 0))   # a branch to the first word is fine
        assert not bt, (hex(va), bt)

    # overlap with every shipped edit and every other spec (F1's own rows in mods.c, if any, are skipped)
    mods_path = os.path.join(root, 'src', 'mods.c')
    own = {(va - BASE, va - BASE + len(c)) for va, c, _ in edits}
    f1_rows = set()
    for t in re.findall(r'static const ModEdit E_\w+\[\] = \{ /\* F1,.*?\n\};', open(mods_path, encoding='utf-8').read(), re.S):
        f1_rows |= {(int(x, 16), int(x, 16) + int(n)) for x, n in re.findall(r'\{0x([0-9a-f]+)u,\s*(\d+),', t)}
    rng = [(a, b, 'src/mods.c') for a, b in g.mods_ranges(mods_path) if (a, b) not in f1_rows]
    n_mods, specs = len(rng), 0
    for spec in sorted(glob.glob(os.path.join(root, 'research', 'work', '*', 'patch*.json'))):
        if os.path.basename(os.path.dirname(spec)) == 'F1': continue
        specs += 1
        for e in json.load(open(spec))['edits']:
            o = int(e['file_offset'], 16); rng.append((o, o + len(e['orig']) // 2, os.path.relpath(spec, root)))
    for a, b in own:
        for lo_, hi_, who in rng:
            assert not (a < hi_ and lo_ < b), f'overlap {a + BASE:#x} with {who} {lo_ + BASE:#x}'
    print(f'no overlap with the {n_mods} ranges of src/mods.c and {len(rng) - n_mods} ranges of {specs} specs')

    img = bytearray(stock)
    for va, c, _ in edits: img[va - BASE:va - BASE + len(c)] = c
    img = bytes(img)
    print('Tags'); test_tags(img, lab)
    print('PCM'); test_pcm(stock, img, lab)
    print('Stock readers'); test_readers(img, lab, gp)
    print('Menu'); test_ui(img, lab)
    every, n = all_mods(stock)
    with_f1 = bytearray(every)
    for va, c, _ in edits: with_f1[va - BASE:va - BASE + len(c)] = c
    print(f'Again on the player with all {n} edits of src/mods.c')
    test_pcm(every, bytes(with_f1), lab); test_readers(bytes(with_f1), lab, gp); test_ui(bytes(with_f1), lab)
    print('  all shipped mods + F1:', hashlib.md5(with_f1).hexdigest())

    os.makedirs(out_dir, exist_ok=True)
    spec = {'target': 'usr/project/bin/player', 'id': 'F1',
            'description': 'ReplayGain takes effect (Off / Album / Track), with its row in Play settings',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + len(c)].hex(),
                       'new': c.hex(), 'note': n} for va, c, n in edits]}
    json.dump(spec, open(os.path.join(out_dir, 'patch.json'), 'w', newline='\n'), indent=2)
    for va, c, n in edits: print(f'{va:#x} (file {va - BASE:#x}, {len(c)} bytes): {n}')
    print(f'cave used {CAVE[0]:#x}-{CAVE[0] + len(code) - 1:#x} of {CAVE[0]:#x}-{CAVE[1] - 1:#x}; .bss {G:#x}-{G_END - 1:#x}')
    print('  '.join(f'{k} {v:#x}' for k, v in lab.items() if k.startswith('f1_')))
    print('stock + F1', spec['patched_md5'])


if __name__ == '__main__':
    main()
