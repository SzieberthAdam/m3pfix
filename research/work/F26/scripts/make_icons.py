"""Draw F26's two pictures in the style of the stock theme (research/investigations/F26.md).

Usage (repository root): python -E -P research/work/F26/scripts/make_icons.py [<out dir>]
Writes <out dir>/m3pfix_lock96.png and m3pfix_lock52.png (default research/work/F26):
  m3pfix_lock96.png  Home tile, 96 x 96 RGBA: a rounded square 92 x 92 at (2, 2) with a corner radius of 20, as the
                     stock res/theme/theme1/home/btn_home_*.png, in teal (a colour no stock tile uses), and a white
                     padlock.  The home grid has no pressed picture (main_item_draw loads one picture per item).
  m3pfix_lock52.png  Settings row icon, 52 x 52 RGBA: a circle in the pink of setting/icon_*_setting.png
                     (255, 0, 84) with a white padlock.
Drawn 8 times larger and scaled down (anti-aliased edges like the stock pictures).
"""
import os, sys
from PIL import Image, ImageDraw

here = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.abspath(os.path.join(here, '..'))
S = 8
WHITE = (255, 255, 255, 255)


def padlock(d, cx, top, w, h, sw, sh, th, hole, bg):
    """body w x h (corner radius h/6) under a shackle sw wide (outer) and sh high, stroke th; keyhole in bg"""
    body_top = top + sh
    # shackle: a U of stroke th, its legs going into the body
    x0, x1 = cx - sw / 2, cx + sw / 2
    d.rounded_rectangle([x0, top, x1, body_top + h / 3], radius=sw / 2, fill=WHITE)
    d.rounded_rectangle([x0 + th, top + th, x1 - th, body_top + h / 3], radius=sw / 2 - th, fill=bg)
    d.rectangle([x0 + th, body_top - 1, x1 - th, body_top + h / 3], fill=bg)
    # body
    d.rounded_rectangle([cx - w / 2, body_top, cx + w / 2, body_top + h], radius=h / 6, fill=WHITE)
    # keyhole: a circle and a slot
    ky = body_top + h * 0.42
    d.ellipse([cx - hole, ky - hole, cx + hole, ky + hole], fill=bg)
    d.rounded_rectangle([cx - hole * 0.45, ky, cx + hole * 0.45, ky + hole * 2.3], radius=hole * 0.3, fill=bg)


def home(path):
    teal = (0, 168, 150, 255)
    im = Image.new('RGBA', (96 * S, 96 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([2 * S, 2 * S, 94 * S - 1, 94 * S - 1], radius=20 * S, fill=teal)
    padlock(d, 48 * S, 17 * S, 48 * S, 38 * S, 32 * S, 25 * S, 8 * S, 5.5 * S, teal)
    im.resize((96, 96), Image.LANCZOS).save(path, optimize=True)


def setting(path):
    pink = (255, 0, 84, 255)
    im = Image.new('RGBA', (52 * S, 52 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, 52 * S - 1, 52 * S - 1], fill=pink)
    padlock(d, 26 * S, 12 * S, 22 * S, 17 * S, 15 * S, 11 * S, 3.5 * S, 2.6 * S, pink)
    im.resize((52, 52), Image.LANCZOS).save(path, optimize=True)


if __name__ == '__main__':
    home(os.path.join(OUT, 'm3pfix_lock96.png'))
    setting(os.path.join(OUT, 'm3pfix_lock52.png'))
    for n in ('m3pfix_lock96.png', 'm3pfix_lock52.png'):
        p = os.path.join(OUT, n)
        im = Image.open(p)
        print(n, im.size, im.mode, os.path.getsize(p), 'bytes')
