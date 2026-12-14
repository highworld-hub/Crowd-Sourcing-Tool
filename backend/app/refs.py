"""Reference numbers people can read out over the phone: IN-YYMMDD-XXXX or KA-YYMMDD-XXXX."""

import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
_NAIROBI = ZoneInfo("Africa/Nairobi")


def make_ref(kind: str, now: datetime | None = None) -> str:
    now = (now or datetime.now(_NAIROBI)).astimezone(_NAIROBI)
    suffix = "".join(secrets.choice(_ALPHABET) for _ in range(4))
    return f"{'IN' if kind == 'incident' else 'KA'}-{now:%y%m%d}-{suffix}"
