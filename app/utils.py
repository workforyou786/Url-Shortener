import string
from datetime import datetime, timezone
from typing import Optional

ALPHABET = string.digits + string.ascii_letters  # 0-9, A-Z, a-z (62 chars)

def to_base62(n: int) -> str:
    if n == 0:
        return ALPHABET[0]
    base = len(ALPHABET)
    s = []
    while n > 0:
        n, r = divmod(n, base)
        s.append(ALPHABET[r])
    return ''.join(reversed(s))

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

def is_expired(expires_at: Optional[datetime]) -> bool:
    return expires_at is not None and expires_at <= now_utc()
