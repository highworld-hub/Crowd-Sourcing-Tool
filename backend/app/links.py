"""Links people paste with claim reports: the post or video where they saw the claim.

Links are only stored and shown to the desk, never fetched by the server. Each is reduced to a
standard form, so the same post shared with different tracking codes, mobile addresses or short
links (where the platform's format allows) is recognised as one, and the desk can see how many
reports point to it.
"""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_LENGTH = 500

# Host (without www./m./mobile.) -> platform
PLATFORMS = {
    "tiktok.com": "tiktok",
    "vm.tiktok.com": "tiktok",
    "vt.tiktok.com": "tiktok",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "fb.watch": "facebook",
    "web.facebook.com": "facebook",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "music.youtube.com": "youtube",
    "x.com": "x",
    "twitter.com": "x",
    "t.co": "x",
    "instagram.com": "instagram",
    "whatsapp.com": "whatsapp",
    "chat.whatsapp.com": "whatsapp",
    "wa.me": "whatsapp",
    "api.whatsapp.com": "whatsapp",
    "t.me": "telegram",
    "telegram.me": "telegram",
    "threads.net": "threads",
}
PLATFORM_NAMES = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "youtube": "YouTube",
    "x": "X (Twitter)",
    "instagram": "Instagram",
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "threads": "Threads",
    "other": "Website",
}
# Query parameters that identify the post; everything else (tracking codes) is dropped.
KEEP_PARAMS = {
    "youtube": {"v", "list"},
    "facebook": {"story_fbid", "id", "v", "fbid"},
}


class BadLink(ValueError):
    pass


def clean(raw: str) -> str:
    """The link as pasted, trimmed, with https:// added to a bare address. Raises BadLink."""
    url = (raw or "").strip()
    if not url:
        raise BadLink("empty")
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        raise BadLink("not a web link")
    if len(url) > MAX_LENGTH:
        raise BadLink("too long")
    if parts.username or parts.password:  # never keep anything like a password from a link
        url = urlunsplit(
            (
                parts.scheme,
                parts.hostname + (f":{parts.port}" if parts.port else ""),
                parts.path,
                parts.query,
                parts.fragment,
            )
        )
    return url


def _host(hostname: str) -> str:
    h = hostname.lower().rstrip(".")
    for prefix in ("www.", "m.", "mobile.", "web."):
        if h.startswith(prefix) and h[len(prefix) :] in PLATFORMS:
            return h[len(prefix) :]
    return h.removeprefix("www.")


def platform_of(url: str) -> str:
    host = _host(urlsplit(url).hostname or "")
    if host in PLATFORMS:
        return PLATFORMS[host]
    parent = ".".join(host.split(".")[-2:])
    return PLATFORMS.get(parent, "other")


def canonical(url: str) -> str:
    """The standard form used to spot the same post across reports."""
    parts = urlsplit(url)
    host = _host(parts.hostname or "")
    platform = platform_of(url)
    path = parts.path.rstrip("/") or "/"
    if platform == "youtube" and host == "youtu.be":
        host, query = "youtube.com", urlencode({"v": path.strip("/")})
        path = "/watch"
    elif platform == "x" and host == "twitter.com":
        host = "x.com"
    keep = KEEP_PARAMS.get(platform)
    if not (platform == "youtube" and parts.hostname and parts.hostname.endswith("youtu.be")):
        pairs = [(k, v) for k, v in parse_qsl(parts.query) if keep and k in keep]
        query = urlencode(sorted(pairs))
    return urlunsplit(("https", host, path, query, ""))


def describe(raw: str) -> dict:
    """{"link", "canonical", "platform"} for a pasted link. Raises BadLink."""
    url = clean(raw)
    return {"link": url, "canonical": canonical(url), "platform": platform_of(url)}
