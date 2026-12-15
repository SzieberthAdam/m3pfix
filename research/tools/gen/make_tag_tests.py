"""Write tiny silent MP3 files with differently encoded tags, to test how the player decodes them.

Usage: python -E -P research/tools/gen/make_tag_tests.py <output folder> [audio.mp3]
The optional audio file (an MP3 without tags, e.g. made with ffmpeg) is used as the sound;
without it the files hold one second of silence.
Files:
  1_cp1250_id3v23.mp3  ID3v2.3, encoding byte 0 ("Latin-1") but CP1250 bytes, as old Windows taggers wrote
  2_cp1250_id3v1.mp3   ID3v1 only, CP1250 bytes
  3_utf8_id3v24.mp3    ID3v2.4, UTF-8 (control: must always display correctly)
  4_latin1_id3v23.mp3  ID3v2.3, real Latin-1 (Western text)
"""
import os, struct, sys

TITLE_HU = 'Árvíztűrő tükörfúrógép'
ARTIST_HU = 'Ékezetes Előadó'
TITLE_W = 'Café Ölé Façade'
ARTIST_W = 'Señor Müller'

def silent_frames(n=40):
    # MPEG-1 Layer III, 128 kbit/s, 44.1 kHz, no CRC, padding off: 417-byte frames of digital silence
    hdr = bytes([0xFF, 0xFB, 0x90, 0x64])
    return (hdr + bytes(417 - 4)) * n

def syncsafe(n):
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])

def id3v2(version, frames):
    body = b''
    for fid, enc, text in frames:
        data = bytes([enc]) + text
        size = syncsafe(len(data)) if version == 4 else struct.pack('>I', len(data))
        body += fid.encode() + size + b'\0\0' + data
    return b'ID3' + bytes([version, 0, 0]) + syncsafe(len(body)) + body

def id3v1(title, artist):
    return b'TAG' + title.ljust(30, b'\0')[:30] + artist.ljust(30, b'\0')[:30] + b'\0' * 30 + b'2026' + b'\0' * 30 + b'\xff'

out = sys.argv[1]
if len(sys.argv) > 2:
    _audio = open(sys.argv[2], 'rb').read()
    silent_frames = lambda n=40: _audio
os.makedirs(out, exist_ok=True)
files = {
    '1_cp1250_id3v23.mp3': id3v2(3, [('TIT2', 0, TITLE_HU.encode('cp1250')), ('TPE1', 0, ARTIST_HU.encode('cp1250'))]) + silent_frames(),
    '2_cp1250_id3v1.mp3': silent_frames() + id3v1(TITLE_HU.encode('cp1250'), ARTIST_HU.encode('cp1250')),
    '3_utf8_id3v24.mp3': id3v2(4, [('TIT2', 3, TITLE_HU.encode('utf-8')), ('TPE1', 3, ARTIST_HU.encode('utf-8'))]) + silent_frames(),
    '4_latin1_id3v23.mp3': id3v2(3, [('TIT2', 0, TITLE_W.encode('latin-1')), ('TPE1', 0, ARTIST_W.encode('latin-1'))]) + silent_frames(),
}
for name, data in files.items():
    with open(os.path.join(out, name), 'wb') as f:
        f.write(data)
    print(name, len(data))
