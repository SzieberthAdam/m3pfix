"""Take a screenshot of the M3 Pro over ADB (framebuffer, RGB565, 340 x 800) and save it as PNG.

Usage: python -E -P fbshot.py <out.png>

Needs adb in PATH and a root ADB shell. In Git Bash run with MSYS_NO_PATHCONV=1.
While the USB-connected screen is shown, this is what the framebuffer holds.
"""
import os, struct, subprocess, sys, tempfile, zlib

W, H, STRIDE = 340, 800, 680


def main():
    out = sys.argv[1]
    subprocess.run(['adb', 'shell', 'head -c 544000 /dev/fb0 > /tmp/fbshot.raw; ls -l /tmp/fbshot.raw'], check=True)
    with tempfile.TemporaryDirectory() as d:
        raw_path = os.path.join(d, 'fb.raw')
        subprocess.run(['adb', 'pull', '/tmp/fbshot.raw', raw_path], check=True, capture_output=True)
        subprocess.run(['adb', 'shell', 'rm -f /tmp/fbshot.raw'], check=True)
        d_ = open(raw_path, 'rb').read()
    assert len(d_) >= STRIDE * H, f'short framebuffer read: {len(d_)} bytes'
    rows = bytearray()
    for y in range(H):
        rows += b'\0'
        for x in range(W):
            p = d_[y * STRIDE + 2 * x] | d_[y * STRIDE + 2 * x + 1] << 8
            rows += bytes(((p >> 11 & 31) * 255 // 31, (p >> 5 & 63) * 255 // 63, (p & 31) * 255 // 31))
    chunk = lambda t, b: struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b'')
    open(out, 'wb').write(png)
    print('wrote', out)


if __name__ == '__main__':
    main()
