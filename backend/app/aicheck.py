"""AI-generated image detection with Hive (thehive.ai): one signal, never a verdict.

For a photo or a video keyframe, Hive returns how likely it is that the picture was made by AI, which
generator it most resembles, and a deepfake score for faces. Detectors make mistakes both ways,
especially on pictures recompressed by WhatsApp or screenshotted, so the desk sees the score as one
signal to weigh with the other checks.

Only the cleaned picture is sent (no metadata, no report text, no contact details).

API (docs.thehive.ai, read 2026-12-16): POST https://api.thehive.ai/api/v2/task/sync with header
"authorization: token <API key>", the image as multipart field "media". Scores are in
status[0].response.output[0].classes as {"class", "score"}. The docs don't state the upload field
name or size limits: confirm with one real call when the key is set up (docs/real-accounts.md).
"""

import json
import logging
import secrets
import urllib.error
import urllib.request
from functools import lru_cache

from fastapi import Depends

from .config import Settings, get_settings

log = logging.getLogger(__name__)

HIVE_URL = "https://api.thehive.ai/api/v2/task/sync"
# Classes that aren't a generator name.
NOT_SOURCES = {"ai_generated", "not_ai_generated", "deepfake", "none", "inconclusive", "inconclusive_video"}
SOURCE_SHOWN_FROM = 0.3  # name a generator only when Hive is at least this sure


class AiCheckUnavailable(Exception):
    """The AI check isn't set up or failed. The message is safe to show the desk."""


def summarise(answer: dict) -> dict:
    """The scores the desk needs from Hive's answer."""
    try:
        output = answer["status"][0]["response"]["output"][0]
    except (KeyError, IndexError, TypeError):
        raise AiCheckUnavailable("Hive's answer couldn't be read. Try again later.") from None
    scores = {}
    for c in output.get("classes") or []:
        if isinstance(c, dict) and "class" in c:
            try:
                scores[str(c["class"])] = float(c.get("score", 0))
            except (TypeError, ValueError):
                continue
    if "ai_generated" not in scores:
        raise AiCheckUnavailable("Hive's answer had no AI score. Try again later.")
    sources = sorted(
        ((name, s) for name, s in scores.items() if name not in NOT_SOURCES), key=lambda x: x[1], reverse=True
    )
    top = sources[0] if sources and sources[0][1] >= SOURCE_SHOWN_FROM else None
    c2pa = (output.get("algorithmic_tags") or {}).get("c2pa") if isinstance(output, dict) else None
    return {
        "ai_generated": round(scores["ai_generated"], 3),
        "deepfake": round(scores["deepfake"], 3) if "deepfake" in scores else None,
        "likely_source": {"name": top[0], "score": round(top[1], 3)} if top else None,
        "inconclusive": scores.get("inconclusive", 0) >= 0.5,
        "c2pa": c2pa if isinstance(c2pa, dict) else None,
    }


def verdict_words(ai: float) -> str:
    """How the desk app words the score."""
    if ai >= 0.9:
        return "very likely AI-generated"
    if ai >= 0.6:
        return "possibly AI-generated"
    if ai > 0.2:
        return "unclear"
    return "likely not AI-generated"


class Hive:
    provider = "hive-ai-generated-detection"

    def __init__(self, api_key: str):
        self._key = api_key

    def check(self, image: bytes, filename: str = "photo.jpg") -> dict:
        boundary = "kweli" + secrets.token_hex(12)
        body = b"".join(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="media"; filename="{filename}"\r\n'.encode(),
                b"Content-Type: image/jpeg\r\n\r\n",
                image,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
        )
        request = urllib.request.Request(
            HIVE_URL,
            data=body,
            headers={
                "authorization": f"token {self._key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                answer = json.loads(response.read())
        except urllib.error.HTTPError as e:
            log.warning("Hive refused the request: %s", e.code)
            if e.code in (401, 403):
                raise AiCheckUnavailable("Hive refused the request. Check KWELI_HIVE_API_KEY.") from None
            if e.code == 429:
                raise AiCheckUnavailable("Hive's limit was reached. Try again later.") from None
            raise AiCheckUnavailable(f"Hive returned an error ({e.code}). Try again later.") from None
        except (urllib.error.URLError, TimeoutError):
            raise AiCheckUnavailable("Couldn't reach Hive. Check the server's internet connection.") from None
        except ValueError:
            raise AiCheckUnavailable("Hive's answer couldn't be read. Try again later.") from None
        return summarise(answer)


@lru_cache
def _client(api_key: str) -> Hive:
    return Hive(api_key)


def get_hive(settings: Settings = Depends(get_settings)) -> Hive | None:
    if not settings.hive_api_key:
        return None
    return _client(settings.hive_api_key)


def require_hive(hive: Hive | None) -> Hive:
    if hive is None:
        raise AiCheckUnavailable(
            "The AI check isn't set up on this server. Add KWELI_HIVE_API_KEY to turn it on."
        )
    return hive
