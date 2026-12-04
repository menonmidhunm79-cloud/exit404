"""
Cinematic intro sequence (CSS-timed, no JavaScript needed for the visuals).

Timeline (seconds)
  0.0  interference + "incoming encrypted transmission", scrambling hex
  2.3  investigator room fades in (slow push-in), scan beam sweeps
  3.2  terminal lines type out: secure channel, handshake, trace, decrypt, identity
  6.9  EXIT 404 logo glitch reveal
  8.0  tagline types: THE TRUTH IS HIDDEN IN THE DATA.
  9.2  PRESS ENTER TO BEGIN (Streamlit button, see screens/intro.py)

The only JavaScript is keyboard_bridge_html(): a zero-height component that
lets Enter press the Begin button. Everything degrades to plain buttons.
"""

from __future__ import annotations

from html import escape
from typing import List, Tuple

import config

TAGLINE = "THE TRUTH IS HIDDEN IN THE DATA."

TERMINAL_LINES: List[Tuple[str, str]] = [
    ("> INITIALISING SECURE CHANNEL ......", "OK"),
    ("> HANDSHAKE NODE-404 // TLS 1.3 ....", "OK"),
    ("> TRACE 185.220.101.47 .............", "MASKED"),
    ("> DECRYPTING CASE FILES [##########]", "100%"),
    ("> IDENTITY [REDACTED] // CLEARANCE .", "GRANTED"),
]
TERMINAL_START = 3.2
TERMINAL_STEP = 0.66
CHAR_MS = 15


def _terminal_html() -> str:
    rows = []
    for i, (text, status) in enumerate(TERMINAL_LINES):
        delay = TERMINAL_START + i * TERMINAL_STEP
        n = len(text)
        variant = "warn" if status in ("MASKED",) else "ok"
        rows.append(
            f'<div class="x-intro__line" style="--n:{n};--d:{delay:.2f}s;--t:{n * CHAR_MS}ms">'
            f'<span class="x-intro__typed">{escape(text)}</span>'
            f'<span class="x-intro__status x-intro__status--{variant}" style="--sd:{delay + n * CHAR_MS / 1000 + 0.08:.2f}s">{escape(status)}</span></div>')
    return "".join(rows)


def intro_html(replay: bool = False) -> str:
    tag_n = len(TAGLINE)
    label = "Replaying transmission" if replay else "Incoming encrypted transmission"
    return f"""
    <section class="x-intro" aria-label="EXIT 404 introduction">
      <div class="x-intro__scene"></div>
      <div class="x-intro__shade"></div>
      <div class="x-intro__noise"></div>
      <div class="x-intro__beam"></div>
      <div class="x-intro__letterbox x-intro__letterbox--top"></div>
      <div class="x-intro__letterbox x-intro__letterbox--bottom"></div>
      <div class="x-intro__transmission">
        <p class="x-intro__signal"><span class="x-intro__dot"></span>{escape(label.upper())}</p>
        <p class="x-intro__hex"></p>
        <div class="x-intro__decrypt"><span></span></div>
        <p class="x-intro__origin">ORIGIN: UNKNOWN // ROUTE: 7 HOPS // NODE-404</p>
      </div>
      <div class="x-intro__terminal">{_terminal_html()}</div>
      <div class="x-intro__hud x-intro__hud--tl">SECURE LINK // AES-256</div>
      <div class="x-intro__hud x-intro__hud--tr">CASE FILES: 4 // PRIORITY: 001</div>
      <div class="x-intro__brand">
        <h1 class="x-intro__logo" data-text="{escape(config.APP_NAME)}">{escape(config.APP_NAME)}</h1>
        <div class="x-intro__rule"></div>
        <p class="x-intro__subtitle">{escape(config.APP_SUBTITLE.upper())}</p>
        <p class="x-intro__tagline" style="--n:{tag_n}">{escape(TAGLINE)}</p>
      </div>
    </section>
    """


def menu_fade_html() -> str:
    """Fade-from-black overlay used once when the intro hands over to the Main Menu."""
    return '<div class="x-boot-fade" aria-hidden="true"></div>'


KEYBOARD_BRIDGE = """
<script>
(function () {
  try {
    var P = window.parent;
    if (!P || P.__exit404KeyBridge) { return; }
    var s = P.document.createElement('script');
    s.id = 'exit404-key-bridge';
    s.textContent = "(function(){if(window.__exit404KeyBridge){return;}window.__exit404KeyBridge=true;" +
      "document.addEventListener('keydown',function(e){" +
      "if(e.key!=='Enter'||e.repeat||e.altKey||e.ctrlKey||e.metaKey){return;}" +
      "var t=e.target;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.isContentEditable)){return;}" +
      "var b=document.querySelector('.st-key-intro_begin button');" +
      "if(b&&!b.disabled){e.preventDefault();b.click();}});})();";
    P.document.head.appendChild(s);
  } catch (err) { /* cross-origin or blocked: the on-screen buttons still work */ }
})();
</script>
"""


def keyboard_bridge_html() -> str:
    return KEYBOARD_BRIDGE
