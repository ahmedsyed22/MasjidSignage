"""Masjid logo processing.

From one uploaded logo (PNG/JPG/WebP) we keep two PNGs in static/uploads/branding/:
  * logo_<hash>.png          – the logo, trimmed, for light backgrounds (admin portal)
  * logo_on_dark_<hash>.png  – a white silhouette of the logo for the TVs' dark background
Logos on a plain white/solid background are made transparent first.
"""
import hashlib
import io
import os

from PIL import Image, ImageChops

MAX_EDGE = 1024


def _to_rgba_with_transparency(img):
    img = img.convert("RGBA")
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] < 250:
        return img  # already has transparency
    # Opaque logo: treat the corner colour as background and fade pixels close to it.
    bg = img.getpixel((0, 0))[:3]
    rgb = img.convert("RGB")
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg)).convert("L")
    new_alpha = diff.point(lambda v: 0 if v < 12 else min(255, v * 3))
    img.putalpha(new_alpha)
    return img


def _trim(img, pad_ratio=0.04):
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not bbox:
        return img
    img = img.crop(bbox)
    pad = int(max(img.size) * pad_ratio)
    canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    canvas.paste(img, (pad, pad))
    return canvas


def make_logo_variants(data):
    """Returns (logo_png_bytes, on_dark_png_bytes). Raises ValueError for unreadable images."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # Pillow raises several exception types
        raise ValueError("That file is not a readable image.") from exc
    img = _trim(_to_rgba_with_transparency(img))
    img.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)

    on_dark = Image.new("RGBA", img.size, (255, 255, 255, 0))
    on_dark.putalpha(img.getchannel("A"))

    out = []
    for im in (img, on_dark):
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        out.append(buf.getvalue())
    return out[0], out[1]


def save_logo(data, branding_dir):
    """Writes both variants and returns (logo_filename, on_dark_filename)."""
    logo, on_dark = make_logo_variants(data)
    digest = hashlib.sha256(logo).hexdigest()[:12]
    os.makedirs(branding_dir, exist_ok=True)
    names = (f"logo_{digest}.png", f"logo_on_dark_{digest}.png")
    for name, content in zip(names, (logo, on_dark)):
        with open(os.path.join(branding_dir, name), "wb") as fh:
            fh.write(content)
    return names


def remove_files(branding_dir, *names):
    for name in names:
        if name:
            path = os.path.join(branding_dir, os.path.basename(name))
            if os.path.exists(path):
                os.remove(path)
