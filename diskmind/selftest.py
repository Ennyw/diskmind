"""`DiskMind.exe --self-test report.txt`: prove a built copy works end to end, on files made for the test.

Loads the AI, sorts a folder of made-up files with it, tidies, undoes, and checks every file is back.
Never touches the user's folders: everything happens in a temporary folder that is deleted afterwards.
"""
import os
import shutil
import sys
import tempfile
import time
import traceback


def run(report_path):
    lines, ok = [], True
    tmp = tempfile.mkdtemp(prefix="diskmind-selftest-")
    try:
        from . import __version__, ai, core
        core.HISTORY = os.path.join(tmp, "history")
        ai.MEMORY = os.path.join(tmp, "memory.json")
        lines.append(f"DiskMind {__version__}, AI backend: {ai.BACKEND}, models: {ai.models_dir()}")
        if getattr(sys, "frozen", False) and ai.BACKEND != "onnx":
            raise RuntimeError("the app should run the AI on ONNX Runtime")
        folder = os.path.join(tmp, "Downloads")
        os.makedirs(folder)
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (1280, 800), (245, 245, 245))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 1280, 60), fill=(40, 44, 52))
        for i in range(12):
            d.rectangle((40, 100 + i * 52, 900 - (i % 4) * 120, 130 + i * 52), fill=(200, 205, 215))
        im.save(os.path.join(folder, "download (2).png"))
        with open(os.path.join(folder, "document (3).txt"), "w") as f:
            f.write("INVOICE 4471\nWireless headphones x1 79.99\nSubtotal 79.99\nVAT 16.00\nTotal due 95.99\nPay within 30 days.")
        with open(os.path.join(folder, "song.mp3"), "wb") as f:
            f.write(b"ID3" + bytes(64))
        old = time.time() - 3600
        for n in os.listdir(folder):
            os.utime(os.path.join(folder, n), (old, old))
        before = {n: open(os.path.join(folder, n), "rb").read() for n in os.listdir(folder)}
        t0 = time.time()
        plan = core.make_plan(folder, use_ai=True)
        lines.append(f"Planned {len(plan['moves'])} files in {time.time() - t0:.1f} s")
        for m in plan["moves"]:
            lines.append(f"  {m['src']} -> {m['dest']}  ({m['why']})")
        looked = [m for m in plan["moves"] if m.get("emb")]
        if len(looked) < 2:
            raise RuntimeError("the AI didn't look inside the image and the document")
        rec = core.apply(folder, plan["moves"])
        core.undo(rec["id"])
        after = {n: open(os.path.join(folder, n), "rb").read() for n in os.listdir(folder)}
        if after != before:
            raise RuntimeError("undo didn't put every file back exactly")
        lines.append("Tidied and undone: every file back, byte for byte")
        if not ai.can_search_images():
            raise RuntimeError("CLIP's text encoder didn't load, so Find can't search pictures")
        img = next(m["emb"] for m in plan["moves"] if m["src"].endswith(".png"))
        q = ai.models().clip_text(["a screenshot of an app", "a photo of a dog on a beach"])
        lines.append(f"Picture search: screenshot {float(q[0] @ img):.3f}, dog on a beach {float(q[1] @ img):.3f}")
        if not float(q[0] @ img) > float(q[1] @ img):
            raise RuntimeError("picture search ranked a dog above the screenshot it was shown")
        from . import ocr
        page = Image.new("RGB", (900, 200), (255, 255, 255))
        ImageDraw.Draw(page).text((40, 60), "Invoice total 4471", fill=(0, 0, 0), font_size=60)
        page.save(os.path.join(tmp, "page.png"))
        page.save(os.path.join(tmp, "scan.pdf"))
        if ocr.available():
            for name in ("page.png", "scan.pdf"):
                said = ocr.read_file(os.path.join(tmp, name))
                lines.append(f"Words in {name}: {said!r}")
                if "invoice" not in said.lower() or "4471" not in said:
                    raise RuntimeError("the words in a picture weren't read")
        else:
            if os.name == "nt":
                from winrt.windows.media.ocr import OcrEngine       # must at least be in the app
                lines.append(f"Reading pictures: Windows has {len(list(OcrEngine.available_recognizer_languages))} languages for it here")
            lines.append("Reading pictures: not available on this computer")
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    lines.append("PASS" if ok else "FAIL")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1
