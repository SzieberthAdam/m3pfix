"""Magnitude response of the stock custom EQ (RBJ peaking, Q=1.5, bands 62/250/1k/4k/16k Hz),
as wzSetFilterParas builds it; prints the peak gain of the cascade for some band settings."""
import cmath, math, sys

Q = 1.5
BANDS = [62.0, 250.0, 1000.0, 4000.0, 16000.0]

def biquad(g, f0, fs):
    A = math.sqrt(10 ** (g / 20.0))
    w0 = 2 * math.pi * f0 / fs
    al = math.sin(w0) / (2 * Q)
    b = [1 + al * A, -2 * math.cos(w0), 1 - al * A]
    a = [1 + al / A, -2 * math.cos(w0), 1 - al / A]
    return b, a

def resp(gains, fs, f):
    z = cmath.exp(-1j * 2 * math.pi * f / fs)
    h = 1
    for g, f0 in zip(gains, BANDS):
        if g == 0:
            continue
        b, a = biquad(g, f0, fs)
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return 20 * math.log10(abs(h))

def peak(gains, fs=44100):
    best = (-1e9, 0)
    f = 10.0
    while f < fs / 2:
        r = resp(gains, fs, f)
        if r > best[0]:
            best = (r, f)
        f *= 1.01
    return best

cases = [
    [12, 0, 0, 0, 0], [12, 12, 0, 0, 0], [12, 12, 12, 12, 12], [6, 3, 0, 0, 0],
    [8, 4, 0, 2, 4], [6, 0, -2, 0, 6], [12, 6, 0, 0, 0], [0, 0, 0, 0, 12],
]
for g in cases:
    p, f = peak(g)
    print('%-22s max band %+3d dB, cascade peak %+6.2f dB at %7.0f Hz, excess %+5.2f dB' % (g, max(g), p, f, p - max(0, max(g))))
