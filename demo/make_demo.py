"""Make a messy demo folder full of made-up files, for trying DiskMind safely and for the README screenshots.

  python demo/make_demo.py [folder]      (default: ./demo/Messy Downloads)
"""
import os
import random
import shutil
import sys
import time

from PIL import Image, ImageDraw, ImageFont

random.seed(7)
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "Messy Downloads"))


def font(size):
    for f in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def save(img, name, days_ago):
    p = os.path.join(OUT, name)
    img.save(p)
    t = time.time() - days_ago * 86400
    os.utime(p, (t, t))
    return p


def logo(name, text, bg, fg, days):
    im = Image.new("RGB", (512, 512), bg)
    d = ImageDraw.Draw(im)
    d.ellipse((96, 96, 416, 416), fill=fg)
    d.text((256, 256), text, fill=bg, font=font(150), anchor="mm")
    save(im, name, days)


def screenshot(name, days, w=1920, h=1080):
    im = Image.new("RGB", (w, h), (243, 244, 246))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w, 48), fill=(32, 33, 36))
    for i in range(3):
        d.ellipse((16 + i * 26, 16, 32 + i * 26, 32), fill=[(255, 95, 86), (255, 189, 46), (39, 201, 63)][i])
    d.rectangle((0, 48, 280, h), fill=(255, 255, 255))
    for y in range(90, h - 100, 44):
        d.rounded_rectangle((24, y, 240, y + 22), 6, fill=(229, 231, 235))
    for r in range(4):
        for c in range(3):
            x, y = 320 + c * 520, 100 + r * 240
            d.rounded_rectangle((x, y, x + 480, y + 200), 12, fill=(255, 255, 255), outline=(220, 222, 226))
            d.text((x + 24, y + 24), random.choice(["Inbox", "Orders", "Analytics", "Settings", "Messages"]), fill=(40, 40, 40), font=font(30))
    save(im, name, days)


def thumbnail(name, title, bg, days):
    im = Image.new("RGB", (1280, 720), bg)
    d = ImageDraw.Draw(im)
    d.polygon([(760, 0), (1280, 0), (1280, 720), (560, 720)], fill=tuple(min(255, c + 40) for c in bg))
    d.text((70, 260), title, fill=(255, 255, 255), font=font(110))
    d.text((74, 420), "NEW VIDEO", fill=(255, 230, 0), font=font(60))
    save(im, name, days)


def photo(name, days, sun=1180, camera=True):
    w, h = 1600, 1200
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h // 2):
        t = y / (h / 2)
        d.line((0, y, w, y), fill=(int(110 + 120 * t), int(160 + 70 * t), int(230 - 20 * t)))
    for y in range(h // 2, h):
        t = (y - h / 2) / (h / 2)
        d.line((0, y, w, y), fill=(int(60 - 30 * t), int(120 - 50 * t), int(60 - 30 * t)))
    for x in range(0, w, 7):
        top = h // 2 - int(160 + 90 * abs(((x / 300) % 2) - 1))
        d.line((x, top, x, h // 2), fill=(70, 90, 120), width=7)
    d.ellipse((sun, 140, sun + 140, 280), fill=(255, 240, 200))
    p = os.path.join(OUT, name)
    exif = Image.Exif()
    if camera:
        exif[271], exif[272] = "DemoCam", "DC-1"          # Make, Model: what a phone or camera writes
    im.save(p, "JPEG", quality=88, exif=exif)
    t = time.time() - days * 86400
    os.utime(p, (t, t))


def poster(name, days, title="SUMMER", hue=0):
    im = Image.new("RGB", (900, 1273), (20, 24, 48))
    d = ImageDraw.Draw(im)
    for i in range(14):
        r = 60 + i * 38
        d.ellipse((450 - r, 520 - r, 450 + r, 520 + r), outline=((255 - hue) % 256, 120 - i * 6, (80 + i * 10 + hue) % 256), width=6)
    d.text((450, 1080), title, fill=(255, 255, 255), font=font(120), anchor="mm")
    d.text((450, 1190), "LIVE  ·  JULY 14", fill=(255, 180, 120), font=font(44), anchor="mm")
    save(im, name, days)


def pdf(name, lines, days):
    """a tiny real PDF with selectable text, so DiskMind can read it"""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    ops = ["BT", "/F1 22 Tf", "72 760 Td", f"({esc(lines[0])}) Tj", "/F1 12 Tf"]
    for line in lines[1:]:
        ops += ["0 -26 Td", f"({esc(line)}) Tj"]
    stream = "\n".join(ops + ["ET"]).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    p = os.path.join(OUT, name)
    with open(p, "wb") as f:
        f.write(out)
    t = time.time() - days * 86400
    os.utime(p, (t, t))


def text(name, body, days):
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    t = time.time() - days * 86400
    os.utime(p, (t, t))


def blob(name, size, days):
    p = os.path.join(OUT, name)
    with open(p, "wb") as f:
        f.write(os.urandom(size))
    t = time.time() - days * 86400
    os.utime(p, (t, t))


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    logo("bakery logo.png", "B", (250, 240, 228), (196, 98, 45), 40)
    logo("icon_final_v3.png", "Q", (20, 30, 60), (90, 200, 250), 12)
    logo("image (4).png", "M", (255, 255, 255), (220, 40, 90), 8)
    screenshot("Screenshot 2026-11-02 at 14.21.07.png", 47)
    screenshot("Screenshot 2026-12-01 093012.png", 18)
    screenshot("download (2).png", 5)
    thumbnail("yt thumbnail ep12.png", "EPISODE 12", (200, 30, 40), 21)
    thumbnail("untitled.png", "TOP 10 TIPS", (30, 90, 200), 3)
    photo("IMG_4821.jpg", 60)
    photo("unnamed.jpg", 9, sun=300, camera=False)
    poster("gig poster.png", 30)
    poster("festival flyer.png", 26, "WINTER", hue=120)
    shutil.copy2(os.path.join(OUT, "gig poster.png"), os.path.join(OUT, "gig poster (1).png"))      # downloaded twice
    shutil.copy2(os.path.join(OUT, "bakery logo.png"), os.path.join(OUT, "bakery logo (1).png"))   # exact duplicate
    pdf("Invoice_10432.pdf", ["INVOICE #10432", "Bill to: Example Studio Ltd", "Date: 3 November 2026",
                              "Logo design package ............ £450.00", "Revisions (2) .................. £80.00",
                              "Total due ...................... £530.00", "Payment due within 30 days. Thank you!"], 45)
    pdf("document (3).pdf", ["Train ticket", "London Euston to Manchester Piccadilly", "Departs 08:30, Coach C, Seat 42",
                             "Booking reference: DEMO123", "Ticket type: Off-peak return"], 14)
    pdf("CV_2026.pdf", ["Alex Example: Curriculum Vitae", "Experience", "Junior designer, Example Studio, 2024 to now",
                        "Skills: branding, motion graphics, Photoshop, After Effects", "Education: BA Graphic Design"], 70)
    text("meeting notes.txt", "Notes from Monday\n- send the bakery the final logo files\n- book studio for the shoot\n"
                              "- ask about the poster print run\n", 2)
    text("video script draft.txt", "INT. KITCHEN - MORNING\nThe camera pushes in on a tray of fresh bread.\n"
                                   "NARRATOR: Every loaf starts before sunrise.\n", 6)
    blob("bakery logo.psd", 180_000, 41)
    blob("Promo edit.prproj", 90_000, 25)
    blob("Promo edit.mp4", 400_000, 24)
    blob("intro_music.mp3", 120_000, 33)
    blob("assets.zip", 250_000, 50)
    blob("Setup_PhotoTool.exe", 300_000, 80)
    blob("budget.xlsx", 20_000, 16)
    blob("pitch deck.pptx", 60_000, 19)
    print(f"Made {len(os.listdir(OUT))} messy files in {OUT}")


if __name__ == "__main__":
    main()
