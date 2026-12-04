"""
Local asset helpers.

Assets are embedded as base64 data URIs so they render inside st.markdown
HTML without a static file server and without any remote request.
Results are cached per process (assets are static at runtime).
"""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path
from typing import Optional

import config

_MIME = {
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf",
}


@lru_cache(maxsize=128)
def data_uri(path_str: str) -> str:
    """Return a data URI for a local file, or '' if it does not exist."""
    path = Path(path_str)
    if not path.is_file():
        return ""
    mime = _MIME.get(path.suffix.lower(), "application/octet-stream")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _asset(directory: Path, filename: Optional[str]) -> str:
    return data_uri(str(directory / filename)) if filename else ""


def icon(name: str) -> str:
    """Icon by file stem or filename, e.g. icon('stat_time') or icon('ach_eye.svg')."""
    filename = name if name.endswith(".svg") else f"{name}.svg"
    return _asset(config.ICONS_DIR, filename)


def background(filename: Optional[str]) -> str:
    return _asset(config.BACKGROUNDS_DIR, filename)


def portrait(filename: Optional[str]) -> str:
    return _asset(config.CHARACTER_ASSETS_DIR, filename)


def img(src: str, cls: str = "", alt: str = "") -> str:
    """<img> tag for a data URI; empty string when the asset is missing."""
    if not src:
        return ""
    return f'<img class="{cls}" src="{src}" alt="{alt}" loading="lazy" />'


def compact(markup: str) -> str:
    """
    Flatten HTML for st.markdown: Markdown treats indented lines as code
    blocks and blank lines as block breaks, so strip both.
    """
    return "".join(line.strip() for line in markup.splitlines() if line.strip())
