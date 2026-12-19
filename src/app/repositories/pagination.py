"""Pagination shared by prompt queries."""

# Far beyond any real page count, small enough that page * per_page fits a database integer.
# Without it, ?page=99999999999999999999 reached the database and returned 500 (NFR-04).
MAX_PAGE = 100_000


def paginate_query(query, page=1, per_page=12, *, default_per_page=12):
    """Paginate a query and clamp out-of-range page numbers to the final page."""
    try:
        clean_page = min(max(1, int(page)), MAX_PAGE)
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
