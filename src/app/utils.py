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


def paginate_query(query, page=1, per_page=12, *, default_per_page=12):
    """Paginate a query and clamp out-of-range page numbers to the final page."""
    try:
        clean_page = max(1, int(page))
    except (TypeError, ValueError):
        clean_page = 1

    try:
        clean_per_page = int(per_page)
    except (TypeError, ValueError):
        clean_per_page = default_per_page
    if clean_per_page < 1:
        clean_per_page = default_per_page

    results = query.paginate(page=clean_page, per_page=clean_per_page, error_out=False)
    if clean_page > results.pages and results.pages:
        results = query.paginate(page=results.pages, per_page=clean_per_page, error_out=False)
    return results
