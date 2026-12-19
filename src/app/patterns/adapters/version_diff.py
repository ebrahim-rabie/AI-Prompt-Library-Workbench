"""Translate difflib edits into plain text spans for the two version panels."""
import re
from difflib import SequenceMatcher


# Keep placeholders intact and preserve spaces, newlines and punctuation.
_TOKEN = re.compile(r"\{\{[A-Za-z_][A-Za-z_0-9]*\}\}|\w+|\s+|[^\w\s]")


def diff_template(before, after):
    """Return (changed, text) spans on each side. Jinja handles all HTML escaping."""
    left = _TOKEN.findall(before)
    right = _TOKEN.findall(after)
    old_spans, new_spans = [], []
    for operation, i1, i2, j1, j2 in SequenceMatcher(None, left, right).get_opcodes():
        changed = operation != "equal"
        if i1 < i2:
            old_spans.append((changed, "".join(left[i1:i2])))
        if j1 < j2:
            new_spans.append((changed, "".join(right[j1:j2])))
    return old_spans, new_spans
