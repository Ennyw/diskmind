"""Reading the words inside pictures, for Find: a screenshot of a bank email, a photographed receipt, a scanned PDF.

Uses the text reader built into Windows 10 and 11 (Windows.Media.Ocr). It runs on this computer, needs no
graphics card and adds nothing to the download. It reads the languages Windows itself is set up for.
Anywhere it's missing, available() is False and Find carries on without it.
"""
import os
import threading

_lock = threading.Lock()
_engine = None
_tried = False


def _load():
    """Windows' reader in the person's own language, or None"""
    from winrt.windows.media.ocr import OcrEngine
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:                        # none of theirs can be read: any Windows does have still beats nothing
        for lang in OcrEngine.available_recognizer_languages:
            engine = OcrEngine.try_create_from_language(lang)
            if engine:
                break
    return engine


def engine():
    global _engine, _tried
    with _lock:
        if not _tried:
            _tried = True
            if os.name == "nt":
                try:
                    _engine = _load()
                except Exception:             # packages not installed, or a Windows without the feature
                    _engine = None
        return _engine


def available():
    return engine() is not None


def read(im):
    """the words in a Pillow picture, one line of the picture per line"""
    from PIL import Image
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    eng = engine()
    if eng is None:
        return ""
    if im.mode in ("RGBA", "LA", "P"):        # see-through parts are white, as they are on a page
        im = im.convert("RGBA")
        page = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(page, im)
    most = min(int(OcrEngine.max_image_dimension), 2600)      # plenty for a page of small print, and quick
    if max(im.size) > most:
        im = im.convert("RGB")
        im.thumbnail((most, most))
    if min(im.size) < 40:                     # too small to hold a line of text
        return ""
    data = im.convert("RGBA").tobytes("raw", "BGRA")
    bitmap = SoftwareBitmap.create_copy_from_buffer(data, BitmapPixelFormat.BGRA8, im.width, im.height)
    return "\n".join(line.text for line in eng.recognize_async(bitmap).get().lines)


def read_file(path, limit=2000):
    """the words in a picture file, or in a PDF made of scanned pages; "" if there are none or it can't be read"""
    from PIL import Image, ImageOps

    from .core import picture_formats
    try:
        if path.lower().endswith(".pdf"):
            return "\n".join(read(im) for im in _pages(path))[:limit]
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        with Image.open(path, formats=picture_formats()) as src:
            src.seek(0)
            im = ImageOps.exif_transpose(src)         # a photo taken sideways is read the right way up
        return read(im)[:limit]
    except Exception:
        return ""


def _pages(path, most=3):
    """the biggest picture on each of a PDF's first pages: on a scan, that's the page"""
    from pypdf import PdfReader
    with open(path, "rb") as f:
        for page in PdfReader(f).pages[:most]:
            pics = [p.image for p in page.images if p.image is not None]
            if pics:
                yield max(pics, key=lambda im: im.width * im.height)
