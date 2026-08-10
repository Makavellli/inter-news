"""Inter News project package."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("inter-news")
except PackageNotFoundError:  # pragma: no cover - editable install normally provides metadata
    __version__ = "0.0.0"

__all__ = ["__version__"]
