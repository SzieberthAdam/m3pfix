"""m3pfix icon: the player's accent magenta, a white beamed note, and a small wrench (fixes) on a dark badge.

Usage: python -I make_icon.py resources/m3pfix.ico <preview.png>   (needs Pillow)
The magenta is the player's theme1 colour (/usr/project/res/theme_config.json, f30156)."""
import sys
from PIL import Image, ImageDraw

S = 1024
ACCENT = (243, 1, 86, 255)
DARK = (20, 20, 22, 255)
WHITE = (255, 255, 255, 255)


def rotated_ellipse(cx, cy, rx, ry, angle):
    tile = Image.new('RGBA', (int(rx * 2.6), int(rx * 2.6)), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    w, h = tile.size
    d.ellipse((w / 2 - rx, h / 2 - ry, w / 2 + rx, h / 2 + ry), fill=WHITE)
    tile = tile.rotate(angle, resample=Image.BICUBIC)
    return tile, (int(cx - w / 2), int(cy - h / 2))


def draw():
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # dark rounded tile with a magenta disc, like the player's round icon badges on black
    d.rounded_rectangle((32, 32, S - 32, S - 32), radius=220, fill=DARK)
    d.ellipse((112, 112, S - 112, S - 112), fill=ACCENT)
    # beamed eighth notes, shifted up-left to leave room for the wrench badge
    stem_w = 52
    x1, x2 = 400, 650
    top1, top2 = 300, 250
    beam = 100
    b1, b2 = 640, 590
    slope = (top2 - top1) / (x2 - x1 + stem_w)
    d.polygon([(x1 - stem_w, top1), (x2, top2), (x2, top2 + beam), (x1 - stem_w, top1 + beam)], fill=WHITE)
    d.rectangle((x1 - stem_w, top1 + beam // 2, x1, b1), fill=WHITE)
    d.rectangle((x2 - stem_w, top2 + beam // 2 - int(slope * 0), x2, b2), fill=WHITE)
    for sx, by in ((x1, b1), (x2, b2)):
        tile, pos = rotated_ellipse(sx - 78, by + 10, 96, 68, 25)
        im.alpha_composite(tile, pos)
    # wrench badge: dark disc ringed in magenta, white wrench at 45 degrees
    cx, cy, r = 742, 742, 170
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ACCENT)
    d.ellipse((cx - r + 26, cy - r + 26, cx + r - 26, cy + r - 26), fill=DARK)
    w = Image.new('RGBA', (400, 400), (0, 0, 0, 0))
    wd = ImageDraw.Draw(w)
    wd.rounded_rectangle((180, 150, 220, 330), radius=20, fill=WHITE)          # handle
    wd.ellipse((140, 60, 260, 180), fill=WHITE)                                 # head
    wd.rectangle((182, 40, 218, 118), fill=(0, 0, 0, 0))                        # open jaw
    w = w.rotate(-45, resample=Image.BICUBIC, center=(200, 200))
    im.alpha_composite(w, (cx - 200, cy - 200))
    return im


def main():
    big = draw()
    big.save(sys.argv[2])
    sizes = [(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    big.resize((256, 256), Image.LANCZOS).save(sys.argv[1], sizes=sizes)


main()
