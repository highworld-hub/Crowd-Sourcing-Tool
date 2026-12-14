"""Photo checks: accept only real images, strip all metadata, fingerprint them."""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs


class PhotoError(ValueError):
    pass


@dataclass(frozen=True)
class CleanPhoto:
    data: bytes
    width: int
    height: int
    sha256: str
    dhash: str


def clean_photo(raw: bytes, *, max_bytes: int, max_edge: int) -> CleanPhoto:
    """Decode, re-encode as JPEG without any metadata (location, camera, editing app), and fingerprint.

    The form already strips metadata, but anything can be posted to an API, so it is done again here.
    """
    if not raw or len(raw) > max_bytes:
        raise PhotoError("size")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in {"JPEG", "PNG", "WEBP"}:
                raise PhotoError("type")
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)  # keep the picture the right way up once metadata is gone
        img = img.convert("RGB")
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise PhotoError("decode") from exc

    if max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    img.save(out, "JPEG", quality=88, optimize=True)  # no exif= argument: nothing carried over
    data = out.getvalue()
    return CleanPhoto(
        data=data,
        width=img.width,
        height=img.height,
        sha256=hashlib.sha256(data).hexdigest(),
        dhash=dhash(img),
    )


def dhash(img: Image.Image) -> str:
    """64-bit difference hash. Near-identical pictures differ in only a few bits."""
    small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = list(small.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            left = px[row * 9 + col]
            right = px[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")
