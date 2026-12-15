"""Reference numbers people can read out over the phone: IN-, KA-, FC-, AL- or SL-YYMMDD-XXXX."""

import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
_NAIROBI = ZoneInfo("Africa/Nairobi")


_PREFIX = {"incident": "IN", "claim": "KA", "factcheck": "FC", "alert": "AL", "lead": "SL"}


def make_ref(kind: str, now: datetime | None = None) -> str:
    now = (now or datetime.now(_NAIROBI)).astimezone(_NAIROBI)
    suffix = "".join(secrets.choice(_ALPHABET) for _ in range(4))
    return f"{_PREFIX.get(kind, 'KA')}-{now:%y%m%d}-{suffix}"
