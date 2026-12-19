"""Small helpers shared by all layers."""
from datetime import datetime, timezone
from urllib.parse import urlsplit


def utcnow():
    """Current time in UTC (SRS 2.8: all times are stored in UTC).

    Returned without tzinfo because SQLite does not keep time zones;
    every stored datetime is UTC by convention.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def safe_next_url(target):
    """Allow only same-site relative paths so redirects cannot leave this host."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    if any(ord(char) < 32 or char.isspace() for char in target):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    return target
