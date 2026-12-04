"""Character dossier cards (full and compact)."""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Optional

import config
from components.assets import img, portrait
from components.ui import ROLE_VARIANT, chip, chips


def character_card_html(char: Dict[str, Any], *, compact: bool = False, label: Optional[str] = None,
                        show_trust: bool = True) -> str:
    role = char.get("role", "")
    accent = char.get("accent_color", "#18C8D9")
    role_label = label or config.ROLE_LABELS.get(role, role.title())
    pic = img(portrait(char.get("portrait_asset")), "x-char-card__portrait", "")
    age = char.get("age")
    age_txt = f" · {age}" if isinstance(age, int) and age > 0 else ""
    if compact:
        return f"""
        <div class="x-char-card is-compact" style="--accent:{escape(accent)}">
          <div class="x-char-card__frame">{pic}</div>
          <div class="x-char-card__info">
            <span class="x-char-card__role">{escape(role_label)}</span>
            <p class="x-char-card__name">{escape(char.get("name", "Unknown"))}</p>
            <p class="x-char-card__title">{escape(char.get("title", ""))}</p>
          </div>
        </div>
        """
    trust = char.get("trust_level", 0)
    trust_bar = (f'<div class="x-meter" title="Trust {trust}/100"><span class="x-meter__label">Trust</span>'
                 f'<span class="x-meter__track"><span class="x-meter__fill" style="width:{int(trust)}%"></span></span>'
                 f'<span class="x-meter__value">{int(trust)}</span></div>') if show_trust else ""
    return f"""
    <article class="x-char-card" style="--accent:{escape(accent)}">
      <div class="x-char-card__frame">{pic}</div>
      <div class="x-char-card__info">
        {chip(role_label, ROLE_VARIANT.get(role, ""))}
        <p class="x-char-card__name">{escape(char.get("name", "Unknown"))}<span class="x-muted">{escape(age_txt)}</span></p>
        <p class="x-char-card__title">{escape(char.get("title", ""))}</p>
        <p class="x-char-card__bio">{escape(char.get("bio", ""))}</p>
        <div class="x-chip-row">{chips(char.get("traits", []))}</div>
        {trust_bar}
      </div>
    </article>
    """
