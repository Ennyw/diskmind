"""Draw the installer's pictures from the app icon:  pip install cairosvg pillow && python packaging/make_wizard_images.py

Inno Setup picks the size that suits the screen, so each picture is made for 100% to 250% scaling.
"""
import io
import os

import cairosvg
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "..", "diskmind", "web", "icon.svg")


def icon(size):
    return Image.open(io.BytesIO(cairosvg.svg2png(url=ICON, output_width=size, output_height=size))).convert("RGBA")


def side(w, h):
    """the tall picture on the last page: the icon on the app's dark, warm background"""
    big = Image.new("RGB", (w, h), (18, 15, 13))
    glow = Image.new("RGB", (w, h), (18, 15, 13))
    d = ImageDraw.Draw(glow)
    d.ellipse((-w * .7, -h * .25, w * .9, h * .4), fill=(74, 42, 28))
    d.ellipse((w * .2, h * .62, w * 1.6, h * 1.2), fill=(72, 66, 26))
    big.paste(glow.filter(ImageFilter.GaussianBlur(w * .28)))
    i = icon(round(w * .56))
    big.paste(i, ((w - i.width) // 2, round(h * .44) - i.height // 2), i)
    return big


def corner(size):
    """the small picture at the top right of the other pages, on their white background"""
    im = Image.new("RGB", (size, size), (255, 255, 255))
    i = icon(round(size * .8))
    im.paste(i, ((size - i.width) // 2, (size - i.height) // 2), i)
    return im


for pct in (100, 150, 200, 250):
    side(164 * pct // 100, 314 * pct // 100).save(os.path.join(HERE, f"wizard-side-{pct}.bmp"))
    corner(55 * pct // 100).save(os.path.join(HERE, f"wizard-corner-{pct}.bmp"))
