"""Photo metadata: what a photo's hidden data says about when, where and how it was made.

The report form sends each photo twice: a small cleaned copy (what the desk sees) and the original
file's metadata sections only (EXIF, GPS, XMP edit history, IPTC, Content Credentials), not the
picture itself. Here we read those sections with ExifTool and the C2PA library, then:

- keep a summary of plain findings, stored openly: camera, dates, editing software, whether GPS is
  present and whether it falls in the county the reporter named, Content Credentials;
- keep everything ExifTool and C2PA found, GPS coordinates included, encrypted with the same key as
  contact details. The desk can open it; every view is logged.

Many photos carry no metadata: WhatsApp, Facebook and screenshots remove it, and some phones remove
location when sharing. Missing metadata is common and not by itself a warning sign.
"""

import io
import json
import logging
import math
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta, timezone
from functools import lru_cache
from importlib.resources import files
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

_NAIROBI = ZoneInfo("Africa/Nairobi")
MAX_META_BYTES = 768 * 1024
NEAR_BORDER_KM = 3.0
OLD_PHOTO_DAYS = 7
# ExifTool groups describing the file we were given rather than the photo.
NOISE_GROUPS = {"System", "File", "ExifTool", "JFIF", "Composite"}

# Apps whose name in the Software tag means the picture was edited, not just taken.
EDITING_APPS = (
    "photoshop",
    "lightroom",
    "snapseed",
    "gimp",
    "picsart",
    "canva",
    "facetune",
    "meitu",
    "pixelmator",
    "affinity",
    "vsco",
    "photoroom",
    "remini",
    "fotor",
    "pixlr",
    "inshot",
    "capcut",
    "polarr",
    "airbrush",
    "paint.net",
    "photopea",
    "luminar",
    "befunky",
    "photo editor",
)
# C2PA digital source types meaning the content was made or changed by generative AI.
AI_SOURCE_TYPES = ("trainedalgorithmicmedia", "compositewithtrainedalgorithmicmedia", "algorithmicmedia")


# ---------- Reading ----------


def exiftool_available() -> bool:
    return shutil.which("exiftool") is not None


def read_exiftool(data: bytes, suffix: str = ".jpg", extra: tuple[str, ...] = ()) -> dict:
    """Every tag ExifTool can read, grouped by where it came from (e.g. "EXIF:Make", "GPS:GPSLatitude")."""
    if not exiftool_available():
        log.warning("exiftool is not installed; photo metadata is not being read")
        return {}
    with tempfile.NamedTemporaryFile(suffix=suffix) as f:
        f.write(data)
        f.flush()
        try:
            out = subprocess.run(
                ["exiftool", "-j", "-G1", "-a", "-n", "-struct", "-q", "-q", *extra, f.name],
                capture_output=True,
                timeout=60,
                check=False,
            )
        except subprocess.TimeoutExpired:
            log.warning("exiftool timed out")
            return {}
    try:
        tags = json.loads(out.stdout or b"[]")[0]
    except (ValueError, IndexError):
        return {}

    # Drop details of our own temporary file and of the encoding (size, JFIF header), which say
    # nothing about where or how the photo was made. Keep Composite GPS: it carries the N/S/E/W sign.
    def keep(k: str) -> bool:
        return k.split(":", 1)[0] not in NOISE_GROUPS or k.startswith("Composite:GPS")

    return {k: v for k, v in tags.items() if k != "SourceFile" and keep(k)}


def read_c2pa(data: bytes, mime: str = "image/jpeg") -> dict | None:
    """The Content Credentials manifest store, if the photo has one."""
    try:
        import c2pa
    except ImportError:
        log.warning("c2pa-python is not installed; Content Credentials are not being read")
        return None
    try:
        with c2pa.Reader(mime, io.BytesIO(data)) as reader:
            store = json.loads(reader.json())
            try:
                store["_validation_state"] = str(reader.get_validation_state())
            except Exception:
                pass
            return store
    except Exception as exc:  # no manifest, unsupported data, or a damaged manifest
        if "ManifestNotFound" not in type(exc).__name__ and "NotSupported" not in type(exc).__name__:
            log.info("No readable Content Credentials: %s", type(exc).__name__)
        return None


# ---------- Where: the GPS county check ----------


@lru_cache
def _counties() -> dict[str, list[list[list[float]]]]:
    raw = files("app").joinpath("data/county_shapes.json").read_text(encoding="utf-8")
    return json.loads(raw)["counties"]


def _inside(lon: float, lat: float, rings: list) -> bool:
    inside = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                inside = not inside
            j = i
    return inside


def _km_to_edge(lon: float, lat: float, rings: list) -> float:
    """Approximate distance in km from a point to the nearest edge of a county."""
    kx, ky = 111.32 * math.cos(math.radians(lat)), 110.57
    best = float("inf")
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
            ax, ay = (x1 - lon) * kx, (y1 - lat) * ky
            bx, by = (x2 - lon) * kx, (y2 - lat) * ky
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def county_of(lon: float, lat: float) -> str | None:
    for name, rings in _counties().items():
        if _inside(lon, lat, rings):
            return name
    return None


def gps_check(lat: float, lon: float, reported_county: str) -> dict:
    """Where the GPS point is, compared with the county the reporter named. No coordinates returned."""
    found = county_of(lon, lat)
    if found == reported_county:
        return {"status": "matches", "county": found}
    rings = _counties().get(reported_county)
    km = round(_km_to_edge(lon, lat, rings), 1) if rings else None
    if km is not None and km <= NEAR_BORDER_KM:
        return {"status": "near_border", "county": found, "km_from_reported": km}
    if found is None:
        return {"status": "outside_kenya", "county": None, "km_from_reported": km}
    return {"status": "other_county", "county": found, "km_from_reported": km}


# ---------- Summary ----------


def _first(tags: dict, *names: str):
    for n in names:
        for k, v in tags.items():
            if k.split(":", 1)[-1] == n and v not in (None, "", "0000:00:00 00:00:00"):
                return v
    return None


def _signed_gps(tags: dict) -> tuple[float | None, float | None]:
    """Latitude and longitude with their sign (south and west negative)."""
    lat, lon = tags.get("Composite:GPSLatitude"), tags.get("Composite:GPSLongitude")
    if isinstance(lat, int | float) and isinstance(lon, int | float):
        return float(lat), float(lon)
    lat, lon = _first(tags, "GPSLatitude"), _first(tags, "GPSLongitude")
    if not isinstance(lat, int | float) or not isinstance(lon, int | float):
        return None, None
    if str(_first(tags, "GPSLatitudeRef") or "").upper().startswith("S"):
        lat = -abs(lat)
    if str(_first(tags, "GPSLongitudeRef") or "").upper().startswith("W"):
        lon = -abs(lon)
    return float(lat), float(lon)


def _parse_date(value) -> datetime | None:
    """EXIF dates look like "2026:12:14 16:42:05", sometimes with an offset. No offset: Nairobi time."""
    if not isinstance(value, str) or len(value) < 19:
        return None
    try:
        base = datetime.strptime(value[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    rest = value[19:].lstrip(".0123456789")  # drop fractions of a second
    if rest.startswith("Z"):
        return base.replace(tzinfo=UTC)
    if len(rest) >= 6 and rest[0] in "+-":
        try:
            offset = timedelta(hours=int(rest[1:3]), minutes=int(rest[4:6]))
            return base.replace(tzinfo=timezone(offset if rest[0] == "+" else -offset))
        except ValueError:
            pass
    return base.replace(tzinfo=_NAIROBI)


def _c2pa_summary(store: dict | None) -> dict | None:
    if not store:
        return None
    manifests = store.get("manifests") or {}
    active = manifests.get(store.get("active_manifest") or "") or (next(iter(manifests.values()), None))
    if not active:
        return {"found": True, "readable": False}
    signer = (active.get("signature_info") or {}).get("issuer") or (active.get("signature_info") or {}).get(
        "common_name"
    )
    generator = active.get("claim_generator") or ", ".join(
        g.get("name", "") for g in active.get("claim_generator_info") or [] if isinstance(g, dict)
    )
    actions, ai = [], False
    for assertion in active.get("assertions") or []:
        label = assertion.get("label", "")
        if label.startswith("c2pa.actions"):
            for action in (assertion.get("data") or {}).get("actions") or []:
                name = str(action.get("action", "")).replace("c2pa.", "")
                actions.append(name)
                source = str(action.get("digitalSourceType", "")).lower()
                if any(t in source for t in AI_SOURCE_TYPES):
                    ai = True
    state = str(store.get("_validation_state") or "")
    return {
        "found": True,
        "readable": True,
        "signed_by": signer,
        "made_with": generator or None,
        "actions": list(dict.fromkeys(actions)),
        "ai_generated": ai,
        "validation": state.split(".")[-1].lower() or None,
        # Only the metadata was sent, so the credentials can't be matched to the exact pixels.
        "image_match_checked": False,
    }


def summarise(
    tags: dict,
    c2pa_store: dict | None,
    reported_county: str,
    received_at: datetime,
    *,
    explain_missing: bool = True,
) -> dict:
    """Plain findings for the desk. Contains no GPS coordinates."""
    make, model = _first(tags, "Make"), _first(tags, "Model")
    camera = " ".join(str(x) for x in (make, model) if x) or None
    if make and model and str(model).lower().startswith(str(make).lower()):
        camera = str(model)
    software = _first(tags, "Software", "CreatorTool", "ProcessingSoftware")
    taken = _parse_date(_first(tags, "DateTimeOriginal", "CreateDate", "DateCreated"))
    modified = _parse_date(_first(tags, "ModifyDate", "MetadataDate"))
    lat, lon = _signed_gps(tags)
    has_gps = isinstance(lat, int | float) and isinstance(lon, int | float) and not (lat == 0 and lon == 0)
    history = _first(tags, "History", "HistoryAction")
    c2 = _c2pa_summary(c2pa_store)

    findings: list[dict] = []

    def note(level: str, text: str) -> None:
        findings.append({"level": level, "text": text})

    gps = gps_check(float(lat), float(lon), reported_county) if has_gps else None
    if gps:
        if gps["status"] == "matches":
            note("good", f"Location in the photo is in {gps['county']}, as reported.")
        elif gps["status"] == "near_border":
            note(
                "info",
                f"Location is just outside {reported_county} ({gps['km_from_reported']} km from the border).",
            )
        elif gps["status"] == "other_county":
            note("warn", f"Location in the photo is in {gps['county']}, not {reported_county} as reported.")
        else:
            note("warn", "Location in the photo is outside Kenya.")
    if taken:
        days = (received_at - taken).total_seconds() / 86400
        if days > OLD_PHOTO_DAYS:
            note("warn", f"Taken {int(days)} days before the report was sent.")
        elif days < -1:
            note("warn", "The date taken is after the report was sent: the camera clock may be wrong.")
        else:
            note("good", "Taken around the time of the report.")
    if software and any(app in str(software).lower() for app in EDITING_APPS):
        note("warn", f"Edited with {software}.")
    if taken and modified and (modified - taken) > timedelta(minutes=2):
        note("info", "The file was changed after the photo was taken.")
    if history:
        note("info", "The photo has an editing history in its metadata.")
    if c2:
        if c2.get("ai_generated"):
            note("warn", "Content Credentials say this was made or changed with generative AI.")
        elif c2.get("readable"):
            by = c2.get("signed_by") or "an unknown signer"
            note("info", f"Has Content Credentials, signed by {by}.")
    if explain_missing and (not tags or (not camera and not taken and not has_gps)):
        note(
            "info",
            "No camera data. Common for screenshots and photos sent through WhatsApp or social media, "
            "so not suspicious by itself; ask the reporter for the original.",
        )

    return {
        "camera": camera,
        "software": str(software) if software else None,
        "taken_at": taken.isoformat() if taken else None,
        "modified_at": modified.isoformat() if modified else None,
        "has_gps": has_gps,
        "gps_check": gps,
        "content_credentials": c2,
        "findings": findings,
        "tags_found": len(tags),
    }


def analyse(
    data: bytes | None, reported_county: str, received_at: datetime
) -> tuple[dict | None, dict | None]:
    """(summary, full) for one photo's metadata. full holds everything, GPS included: encrypt it."""
    if not data:
        return None, None
    data = data[:MAX_META_BYTES]
    is_png = data[:4] == b"\x89PNG"
    tags = read_exiftool(data, ".png" if is_png else ".jpg")
    store = read_c2pa(data, "image/png" if is_png else "image/jpeg")
    if not tags and not store:
        return summarise({}, None, reported_county, received_at), None
    summary = summarise(tags, store, reported_county, received_at)
    full = {"exiftool": tags, "content_credentials": store}
    return summary, full


def analyse_video(
    data: bytes | None, reported_county: str, received_at: datetime, *, recorded_in_form: bool = False
) -> tuple[dict | None, dict | None]:
    """(summary, full) for a whole video file. Videos keep their dates in UTC; ExifTool is told so.

    Clips recorded in the form carry no camera data by nature, so "no camera data" isn't explained for them.
    """
    if not data:
        return None, None
    if data[:4] == b"\x1a\x45\xdf\xa3":
        suffix = ".webm"
    elif data[4:12] == b"ftypqt  ":
        suffix = ".mov"
    else:
        suffix = ".mp4"
    tags = read_exiftool(data, suffix, ("-api", "QuickTimeUTC=1"))
    store = read_c2pa(data, "video/mp4") if suffix == ".mp4" else None
    summary = summarise(tags, store, reported_county, received_at, explain_missing=not recorded_in_form)
    return summary, ({"exiftool": tags, "content_credentials": store} if tags or store else None)
