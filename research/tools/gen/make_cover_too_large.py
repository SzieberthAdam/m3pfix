"""Draw the B15 placeholder cover: resources/m3pfix-cover-too-large.png (314 x 314, the player's cover size).

Usage (from the repo root): python -E -P research/tools/gen/make_cover_too_large.py

The player shows it instead of its default cover when a song's embedded cover was skipped for being larger than
1.5 MB and no picture file of the folder can stand in (research/investigations/B15.md): a struck-through square
cover and "> 1.5 MB".  Drawn here from scratch, so it carries no FiiO artwork; the text uses Segoe UI from the Windows fonts.
"""
from PIL import Image, ImageDraw, ImageFont

W = H = 314
OUT = 'resources/m3pfix-cover-too-large.png'
FONTS = 'C:/Windows/Fonts/'


def font(name, size):
    return ImageFont.truetype(FONTS + name, size)


def centred(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def main():
    img = Image.new('RGB', (W, H), (28, 28, 32))
    d = ImageDraw.Draw(img)
    # a square cover (a picture with a mountain and a sun), struck through
    x0, y0, x1, y1 = 87, 38, 227, 178
    d.rounded_rectangle((x0, y0, x1, y1), radius=10, outline=(150, 150, 160), width=6)
    d.polygon([(x0 + 16, y1 - 16), (x0 + 58, y0 + 62), (x0 + 86, y1 - 44), (x0 + 100, y1 - 58), (x1 - 16, y1 - 16)],
              fill=(110, 110, 120))
    d.ellipse((x1 - 50, y0 + 20, x1 - 24, y0 + 46), fill=(150, 150, 160))
    d.line((x0 - 12, y1 + 12, x1 + 12, y0 - 12), fill=(214, 76, 76), width=10)
    centred(d, 228, '> 1.5 MB', font('segoeuib.ttf', 40), (235, 235, 240))
    img.save(OUT, optimize=True)
    print(OUT)


if __name__ == '__main__':
    main()
