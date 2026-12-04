"""
Global style loader.

Builds one CSS bundle per rerun:
  1. @font-face rules for local fonts in assets/fonts (embedded, cached)
  2. every CSS file in config.CSS_FILES, in order
  3. theme colour variables, font stacks and background art from config.py
and injects it once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple

import streamlit as st

import config
from components.assets import background, data_uri

_FONT_FORMATS = {".woff2": "woff2", ".woff": "woff", ".ttf": "truetype", ".otf": "opentype"}


@dataclass
class CssLoadResult:
    loaded: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    total_bytes: int = 0
    fonts_loaded: List[str] = field(default_factory=list)
    fonts_missing: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


def theme_variables_css() -> str:
    """Theme colours, font stacks and art from config.py as a :root block."""
    variables = dict(config.THEME.as_css_variables())
    variables.update(config.FONT_STACKS)
    for var, filename in (("--bg-city", "city_night.svg"), ("--bg-investigator", "investigator_room.svg"),
                          ("--bg-ops", "ops_room.svg"), ("--bg-noise", "noise.svg")):
        uri = background(filename)
        if uri:
            variables[var] = f'url("{uri}")'
    body = "".join(f"{name}:{value};" for name, value in variables.items())
    return f":root{{{body}}}"


@lru_cache(maxsize=1)
def font_faces_css(fonts_dir_str: str) -> Tuple[str, Tuple[str, ...], Tuple[str, ...]]:
    """@font-face rules for every configured face whose file exists locally."""
    fonts_dir = Path(fonts_dir_str)
    rules, loaded, missing = [], [], []
    for face in config.FONT_FACES:
        label = f"{face['family']} {face['weight']}"
        found = next((fonts_dir / f for f in face["files"] if (fonts_dir / f).is_file()), None)
        if found is None:
            missing.append(label)
            continue
        fmt = _FONT_FORMATS.get(found.suffix.lower(), "woff")
        rules.append(
            f"@font-face{{font-family:'{face['family']}';font-style:normal;font-weight:{face['weight']};"
            f"font-display:swap;src:local('{face['family']}'),url({data_uri(str(found))}) format('{fmt}');}}"
        )
        loaded.append(label)
    return "".join(rules), tuple(loaded), tuple(missing)


def read_css_bundle(styles_dir: Path | None = None) -> tuple[str, CssLoadResult]:
    """Concatenate CSS files in configured order. Missing files are reported, not fatal."""
    directory = Path(styles_dir) if styles_dir else config.STYLES_DIR
    result = CssLoadResult()
    fonts_css, fonts_loaded, fonts_missing = font_faces_css(str(config.FONTS_DIR))
    result.fonts_loaded, result.fonts_missing = list(fonts_loaded), list(fonts_missing)
    parts = [fonts_css]
    for name in config.CSS_FILES:
        path = directory / name
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            parts.append(f"/* --- {name} --- */\n{text}")
            result.loaded.append(name)
            result.total_bytes += len(text.encode("utf-8"))
        else:
            result.missing.append(name)
    # Appended last so config.THEME overrides the fallback values in main.css.
    parts.append(theme_variables_css())
    return "\n".join(parts), result


def load_global_styles() -> CssLoadResult:
    """Inject the full CSS bundle into the page."""
    css, result = read_css_bundle()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    return result
