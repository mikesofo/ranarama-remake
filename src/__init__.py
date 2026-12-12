from __future__ import annotations

from importlib import metadata

__version__ = "1.0.0"


def _version_parts(value: str) -> tuple[int, ...] | None:
    parts: list[int] = []
    for chunk in value.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            return None
        parts.append(int(digits))
    return tuple(parts)


def package_version() -> str:
    """Return the newest known version, preferring newer installed metadata."""
    try:
        installed = metadata.version("ranarama-remake")
    except metadata.PackageNotFoundError:
        return __version__
    installed_parts = _version_parts(installed)
    current_parts = _version_parts(__version__)
    if (
        installed_parts is not None
        and current_parts is not None
        and installed_parts >= current_parts
    ):
        return installed
    return __version__
