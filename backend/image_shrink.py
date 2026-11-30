"""Shrink photos before they're cached, so phones don't pull 2 MB originals.

Every photo on the site displays at roughly 120 CSS px, so a 600 px long
edge is plenty even on high-density screens. Anything that can't be decoded
(HEIC, an odd format, a corrupt file) is kept exactly as it came, so a photo
is never lost to this step.
"""
import io
import logging
import os

log = logging.getLogger(__name__)

MAX_EDGE = 600
JPEG_QUALITY = 80
SKIP_UNDER_BYTES = 120_000  # already small: leave alone

try:
    from PIL import Image, ImageOps
except ImportError:  # Pillow missing: behave as before, store originals
    Image = None


def shrink_bytes(content):
    """Return smaller image bytes in the same format, or the original bytes."""
    if Image is None or not content or len(content) < SKIP_UNDER_BYTES:
        return content
    try:
        im = Image.open(io.BytesIO(content))
        fmt = (im.format or "").upper()
        if fmt not in {"JPEG", "PNG", "WEBP"}:
            return content
        im = ImageOps.exif_transpose(im)  # keep phone photos the right way up
        im.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
        out = io.BytesIO()
        if fmt == "JPEG":
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
        elif fmt == "PNG":
            im.save(out, "PNG", optimize=True)
        else:
            im.save(out, "WEBP", quality=JPEG_QUALITY)
        smaller = out.getvalue()
        return smaller if len(smaller) < len(content) else content
    except Exception as exc:
        log.warning("could not shrink image, keeping original: %s", exc)
        return content


def shrink_file(path):
    """Shrink a cached file in place (for photos cached before this existed)."""
    try:
        if os.path.getsize(path) < SKIP_UNDER_BYTES:
            return
        with open(path, "rb") as f:
            original = f.read()
        smaller = shrink_bytes(original)
        if smaller is not original:
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(smaller)
            os.replace(tmp, path)
    except Exception as exc:
        log.warning("could not shrink %s: %s", path, exc)
