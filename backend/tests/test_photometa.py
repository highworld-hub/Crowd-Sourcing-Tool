import base64
import io
from datetime import UTC, datetime, timedelta

from PIL import Image

from app import photometa
from app.photometa import _c2pa_summary, gps_check

from .helpers import incident, jpeg_b64
from .test_desk import actions, send

NAIROBI_CBD = (-1.2864, 36.8172)
KISUMU = (-0.0917, 34.7680)


def _rational(x: float):
    d = int(abs(x))
    m = int((abs(x) - d) * 60)
    s = round(((abs(x) - d) * 60 - m) * 60, 2)
    return (float(d), float(m), float(s))


def camera_jpeg(
    lat: float | None = None,
    lon: float | None = None,
    taken: datetime | None = None,
    software: str | None = None,
) -> bytes:
    """A small JPEG carrying camera, date, software and GPS metadata, as a phone would write it."""
    img = Image.new("RGB", (640, 480), (120, 90, 60))
    exif = Image.Exif()
    exif[0x010F] = "TECNO"  # Make
    exif[0x0110] = "TECNO SPARK 20"  # Model
    if software:
        exif[0x0131] = software
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken.strftime("%Y:%m:%d %H:%M:%S")  # DateTimeOriginal
    if lat is not None:
        gps = exif.get_ifd(0x8825)
        gps[1] = "S" if lat < 0 else "N"
        gps[2] = _rational(lat)
        gps[3] = "W" if lon < 0 else "E"
        gps[4] = _rational(lon)
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_gps_county_check():
    assert gps_check(*NAIROBI_CBD, "Nairobi")["status"] == "matches"
    assert gps_check(*KISUMU, "Kisumu") == {"status": "matches", "county": "Kisumu"}
    other = gps_check(*KISUMU, "Nairobi")
    assert (
        other["status"] == "other_county" and other["county"] == "Kisumu" and other["km_from_reported"] > 100
    )
    assert gps_check(3.119, 35.597, "Turkana")["status"] == "matches"  # Lodwar
    assert gps_check(0.3476, 32.5825, "Busia")["status"] == "outside_kenya"  # Kampala


def test_content_credentials_summary_flags_ai():
    store = {
        "active_manifest": "urn:1",
        "manifests": {
            "urn:1": {
                "claim_generator": "Some AI Image Tool/2.0",
                "signature_info": {"issuer": "Example AI Inc."},
                "assertions": [
                    {
                        "label": "c2pa.actions.v2",
                        "data": {
                            "actions": [
                                {
                                    "action": "c2pa.created",
                                    "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/"
                                    "trainedAlgorithmicMedia",
                                }
                            ]
                        },
                    }
                ],
            }
        },
        "_validation_state": "ValidationState.VALID",
    }
    s = _c2pa_summary(store)
    assert s["ai_generated"] is True and s["signed_by"] == "Example AI Inc." and s["actions"] == ["created"]
    assert s["image_match_checked"] is False
    summary = photometa.summarise({}, store, "Nairobi", datetime.now(UTC))
    assert any("generative AI" in f["text"] for f in summary["findings"])


def test_form_metadata_is_read_summarised_and_encrypted(client, desk_headers):
    taken = datetime.now(UTC) - timedelta(hours=3)
    original = camera_jpeg(*NAIROBI_CBD, taken=taken)
    photo = {
        "name": "a.jpg",
        "mime": "image/jpeg",
        "data": jpeg_b64(),
        "meta": base64.b64encode(original).decode(),
    }
    ref = send(client, incident(photos=[photo]))

    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
    meta = att["metadata"]
    assert meta["camera"] == "TECNO SPARK 20" and meta["has_gps"] is True
    assert meta["gps_check"] == {"status": "matches", "county": "Nairobi"}
    texts = " ".join(f["text"] for f in meta["findings"])
    assert "in Nairobi, as reported" in texts and "around the time of the report" in texts
    assert "36.8" not in str(meta) and "-1.28" not in str(meta)  # no coordinates in the open summary
    assert att["has_full_metadata"] is True

    full = client.get(f"/v1/desk/attachments/{att['id']}/metadata", headers=desk_headers).json()
    tags = full["exiftool"]
    assert (
        abs(tags["Composite:GPSLatitude"] - NAIROBI_CBD[0]) < 0.001
        and abs(tags["Composite:GPSLongitude"] - 36.8172) < 0.001
    )
    assert tags["IFD0:Make"] == "TECNO"
    assert "attachment.metadata_viewed" in actions(ref)

    # The stored photo itself is still clean.
    stored = client.get(att["url"], headers=desk_headers).content
    with Image.open(io.BytesIO(stored)) as im:
        assert not im.getexif()


def test_warnings_for_wrong_county_old_and_edited(client, desk_headers):
    old = datetime.now(UTC) - timedelta(days=40)
    original = camera_jpeg(*KISUMU, taken=old, software="Adobe Photoshop 25.0")
    # An API client may send the original photo itself: its metadata is read from the upload.
    ref = send(
        client,
        incident(county="Nairobi", photos=[{"name": "b.jpg", "data": base64.b64encode(original).decode()}]),
    )
    meta = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["metadata"]
    texts = " ".join(f["text"] for f in meta["findings"])
    assert "in Kisumu, not Nairobi" in texts
    assert "40 days before" in texts or "39 days before" in texts
    assert "Edited with Adobe Photoshop" in texts
    assert {f["level"] for f in meta["findings"]} == {"warn"}


def test_no_metadata_is_explained_not_flagged(client, desk_headers):
    ref = send(client, incident(photos=[{"name": "c.jpg", "data": jpeg_b64()}]))
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
    meta = att["metadata"]
    assert meta["has_gps"] is False and meta["findings"][0]["level"] == "info"
    assert "WhatsApp" in meta["findings"][0]["text"]
    assert att["has_full_metadata"] is False
    assert client.get(f"/v1/desk/attachments/{att['id']}/metadata", headers=desk_headers).status_code == 404


def test_bad_metadata_never_blocks_a_report(client, desk_headers):
    photo = {"name": "d.jpg", "data": jpeg_b64(), "meta": "not base64!!"}
    ref = send(client, incident(photos=[photo]))
    assert client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["metadata"]
