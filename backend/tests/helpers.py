import base64
import io

from PIL import Image


def jpeg_b64(color=(40, 160, 120), size=(800, 600), exif_model: str | None = None) -> str:
    img = Image.new("RGB", size, color)
    for x in range(0, size[0], 40):  # some structure so the fingerprint isn't flat
        for y in range(size[1]):
            img.putpixel((x, y), (255, 255, 255))
    buf = io.BytesIO()
    if exif_model:
        exif = Image.Exif()
        exif[0x0110] = exif_model  # camera model tag
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def incident(**overrides) -> dict:
    body = {
        "v": 1,
        "type": "incident",
        "lang": "en",
        "text": "Many people in our estate have diarrhoea and vomiting since yesterday.",
        "county": "Nairobi",
        "place": "Mathare North",
        "category": "illness",
        "started": "today",
        "affected": 12,
        "contact": "0712 345 678",
        "consent": True,
        "photos": [],
        "meta": {"hp": "", "elapsedMs": 45000, "embeddedOn": "willowhealthmedia.org"},
    }
    body.update(overrides)
    return body


def claim(**overrides) -> dict:
    body = {
        "v": 1,
        "type": "claim",
        "lang": "sw",
        "text": "Chanjo mpya ya malaria inasababisha homa kali kwa watoto.",
        "county": "Kisumu",
        "channel": "facebook",
        "contact": "",
        "consent": True,
        "photos": [],
        "meta": {"hp": "", "elapsedMs": 30000, "embeddedOn": ""},
    }
    body.update(overrides)
    return body
