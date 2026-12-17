"""Adapter pattern wrapping Werkzeug's secure_filename utility (Bonus 1D).

Target interface:
    FilenameSanitizer.build_export_filename(title, version_number, extension, fallback_id)

Adaptee (third-party library):
    werkzeug.utils.secure_filename(filename) -> str

Isolating Werkzeug behind FilenameSanitizer keeps business services decoupled from
the third-party API, enforces safe length caps and fallbacks when secure_filename()
returns an empty string (e.g., symbol-only or non-ASCII titles), and makes filename
generation trivial to stub in unit tests or swap to another sanitizer library.
"""

from abc import ABC, abstractmethod

from werkzeug.utils import secure_filename as _werkzeug_secure_filename


class FilenameSanitizer(ABC):
    """Domain interface for constructing safe download filenames."""

    @abstractmethod
    def build_export_filename(self, *, title, version_number, extension, fallback_id):
        """Return a safe filename such as ``My_Prompt-v2.json``."""


class WerkzeugFilenameAdapter(FilenameSanitizer):
    """Adapts third-party ``werkzeug.utils.secure_filename`` to FilenameSanitizer."""

    def __init__(self, max_stem_length=80, sanitizer_fn=_werkzeug_secure_filename):
        self._max_stem_length = max(1, int(max_stem_length))
        self._sanitizer_fn = sanitizer_fn

    def build_export_filename(self, *, title, version_number, extension, fallback_id):
        raw_stem = self._sanitizer_fn(title or "")
        stem = raw_stem[: self._max_stem_length].strip("._-") if raw_stem else ""
        if not stem:
            stem = f"prompt-{fallback_id}"
        clean_ext = self._sanitizer_fn(extension or "").lstrip(".") or "txt"
        return f"{stem}-v{version_number}.{clean_ext}"


DEFAULT_FILENAME_SANITIZER = WerkzeugFilenameAdapter()
