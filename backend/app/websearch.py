"""Reverse image search with Google Cloud Vision Web Detection: where else a photo appears online.

A photo that was online before the report was sent is probably being recycled from another time or
place. Vision returns pages that use the same or a similar picture, and its best guess at what the
picture is. It doesn't give dates: the desk opens the pages to see when they were published.

Only the cleaned photo is sent (no metadata, no report text, no contact details).
"""

import base64
import json
import logging
import urllib.error
import urllib.request
from functools import lru_cache
from urllib.parse import urlparse

from fastapi import Depends

from .config import Settings, get_settings

log = logging.getLogger(__name__)

VISION_URL = "https://vision.googleapis.com/v1/images:annotate"
MAX_PAGES = 15


class WebSearchUnavailable(Exception):
    """Reverse image search isn't set up or failed. The message is safe to show the desk."""


def _safe_url(url: str | None) -> str | None:
    """Only plain web links are passed to the desk."""
    if not url or not isinstance(url, str):
        return None
    return url if urlparse(url).scheme in ("http", "https") else None


def summarise(web: dict) -> dict:
    """The parts of a Web Detection answer the desk needs, as plain data."""
    pages = []
    for p in web.get("pagesWithMatchingImages") or []:
        url = _safe_url(p.get("url"))
        if not url:
            continue
        pages.append(
            {
                "url": url,
                "site": urlparse(url).netloc.removeprefix("www."),
                "title": (p.get("pageTitle") or "").replace("<b>", "").replace("</b>", "")[:200] or None,
                "match": "full" if p.get("fullMatchingImages") else "partial",
            }
        )
    pages.sort(key=lambda p: p["match"] != "full")  # exact matches first
    entities = [
        {"name": e["description"], "score": round(float(e.get("score", 0)), 2)}
        for e in web.get("webEntities") or []
        if e.get("description")
    ][:8]
    return {
        "best_guess": [g["label"] for g in web.get("bestGuessLabels") or [] if g.get("label")][:3],
        "entities": entities,
        "pages": pages[:MAX_PAGES],
        "pages_total": len(pages),
        "full_matches": len(web.get("fullMatchingImages") or []),
        "partial_matches": len(web.get("partialMatchingImages") or []),
        "similar": [
            u for u in (_safe_url(i.get("url")) for i in web.get("visuallySimilarImages") or []) if u
        ][:6],
    }


class GoogleVision:
    provider = "google-vision-web-detection"

    def __init__(self, api_key: str):
        self._key = api_key

    def search(self, image: bytes) -> dict:
        body = {
            "requests": [
                {
                    "image": {"content": base64.b64encode(image).decode()},
                    "features": [{"type": "WEB_DETECTION", "maxResults": 30}],
                    "imageContext": {"webDetectionParams": {"includeGeoResults": False}},
                }
            ]
        }
        request = urllib.request.Request(
            VISION_URL,
            data=json.dumps(body).encode(),
            # The key goes in a header, not the address, so it never ends up in logs.
            headers={"Content-Type": "application/json", "X-Goog-Api-Key": self._key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403):
                log.warning("Google Vision refused the request: %s", e.code)
                raise WebSearchUnavailable(
                    "Google refused the request. Check KWELI_GOOGLE_VISION_API_KEY and that the Cloud Vision "
                    "API and billing are turned on for its project."
                ) from None
            if e.code == 429:
                raise WebSearchUnavailable("Google's limit was reached. Try again later.") from None
            raise WebSearchUnavailable(f"Google returned an error ({e.code}). Try again later.") from None
        except (urllib.error.URLError, TimeoutError):
            raise WebSearchUnavailable(
                "Couldn't reach Google. Check the server's internet connection."
            ) from None
        except ValueError:
            raise WebSearchUnavailable("Google's answer couldn't be read. Try again.") from None
        result = (data.get("responses") or [{}])[0]
        if "error" in result:
            log.warning("Google Vision error: %s", result["error"])
            raise WebSearchUnavailable("Google couldn't search this photo. Try again later.")
        return summarise(result.get("webDetection") or {})


@lru_cache
def _client(api_key: str) -> GoogleVision:
    return GoogleVision(api_key)


def get_vision(settings: Settings = Depends(get_settings)) -> GoogleVision | None:
    if not settings.google_vision_api_key:
        return None
    return _client(settings.google_vision_api_key)


def require_vision(vision: GoogleVision | None) -> GoogleVision:
    if vision is None:
        raise WebSearchUnavailable(
            "Reverse image search isn't set up on this server. Add KWELI_GOOGLE_VISION_API_KEY to turn it on."
        )
    return vision
