"""Universal token and connection synchronizer for an AI gateway.

Universal credential keeper, auto-healer and connection synchronization
service for the AI gateway it is paired with.
"""

import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .identity import PRODUCT_NAME


def _pyproject_version() -> str:
    """For a source tree that was not installed: the version written in pyproject.toml."""
    try:
        text = (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "0+desconhecida"
    found = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    return found.group(1) if found else "0+desconhecida"


# The version has a single source, pyproject.toml: read from the installed
# package metadata or, when not installed, from the file itself.
try:
    __version__ = version(PRODUCT_NAME)
except PackageNotFoundError:
    __version__ = _pyproject_version()

__author__ = "Eliel Sousa"
__email__ = "eliel@pathbit.co"

__all__ = ["__version__", "__author__", "__email__"]
