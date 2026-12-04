"""
EXIT 404 V2.0 — Digital Detective Simulator
Centralized project configuration: metadata, paths, theme and feature flags.

Every module should import paths and settings from here instead of
hard-coding them, so the project can be moved or restructured safely.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

# ---------------------------------------------------------------------------
# Application metadata
# ---------------------------------------------------------------------------
APP_NAME: str = "EXIT 404"
APP_SUBTITLE: str = "Digital Detective Simulator"
APP_VERSION: str = "2.0.0"
APP_PHASE: str = "Phase 9 — Final Integration, QA & Release"
APP_TAGLINE: str = "Every system has a way out. Find it before they do."
PAGE_ICON: str = "🕵️"  # Emoji icon keeps the app free of remote assets.
LAYOUT: str = "wide"
INITIAL_SIDEBAR_STATE: str = "collapsed"

# ---------------------------------------------------------------------------
# Paths (all absolute, resolved relative to this file)
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent

PAGES_DIR: Path = BASE_DIR / "pages"
ENGINES_DIR: Path = BASE_DIR / "engines"
COMPONENTS_DIR: Path = BASE_DIR / "components"
SCREENS_DIR: Path = BASE_DIR / "screens"

DATA_DIR: Path = BASE_DIR / "data"
CASES_DIR: Path = DATA_DIR / "cases"
SCENARIOS_DIR: Path = DATA_DIR / "scenarios"
CHARACTERS_DIR: Path = DATA_DIR / "characters"
HANDBOOKS_DIR: Path = DATA_DIR / "handbooks"
DATASETS_DIR: Path = DATA_DIR / "datasets"
PLAYER_DIR: Path = DATA_DIR / "player"
INTERACTIONS_DIR: Path = DATA_DIR / "interactions"   # Phase 4: character conversations
ANALYSIS_DIR: Path = DATA_DIR / "analysis"           # Phase 5: Analysis Lab configuration
LIBRARY_DIR: Path = DATA_DIR / "library"             # Phase 6: Detective's Library books
EVALUATION_DIR: Path = DATA_DIR / "evaluation"       # Phase 7: case evaluation & scoring rules
PROGRESSION_DIR: Path = DATA_DIR / "progression"     # Phase 8: ranks, XP rewards, achievements, unlock rules
REVEALS_DIR: Path = DATA_DIR / "reveals"             # Phase 9: culprit reveal cinematics (eligibility + video mapping)

ASSETS_DIR: Path = BASE_DIR / "assets"
BACKGROUNDS_DIR: Path = ASSETS_DIR / "backgrounds"
CHARACTER_ASSETS_DIR: Path = ASSETS_DIR / "characters"
EVIDENCE_ASSETS_DIR: Path = ASSETS_DIR / "evidence"
ICONS_DIR: Path = ASSETS_DIR / "icons"
FONTS_DIR: Path = ASSETS_DIR / "fonts"
SOUNDS_DIR: Path = ASSETS_DIR / "sounds"
VIDEOS_DIR: Path = ASSETS_DIR / "videos"
REVEAL_VIDEOS_DIR: Path = VIDEOS_DIR / "case_reveals"  # Phase 9: supplied case-reconstruction videos (never modified)

DATABASE_DIR: Path = BASE_DIR / "database"
STYLES_DIR: Path = BASE_DIR / "styles"
REPORTS_DIR: Path = BASE_DIR / "reports"

# Database file reserved for a later phase (not created in Phase 1).
DATABASE_PATH: Path = DATABASE_DIR / "exit404.db"

# Directories that must exist for the app to run.
REQUIRED_DIRS: Tuple[Path, ...] = (
    PAGES_DIR, ENGINES_DIR, COMPONENTS_DIR, SCREENS_DIR,
    CASES_DIR, SCENARIOS_DIR, CHARACTERS_DIR, HANDBOOKS_DIR, DATASETS_DIR, PLAYER_DIR, INTERACTIONS_DIR, ANALYSIS_DIR, LIBRARY_DIR, EVALUATION_DIR, PROGRESSION_DIR, REVEALS_DIR,
    BACKGROUNDS_DIR, CHARACTER_ASSETS_DIR, EVIDENCE_ASSETS_DIR, ICONS_DIR, FONTS_DIR, SOUNDS_DIR, REVEAL_VIDEOS_DIR,
    DATABASE_DIR, STYLES_DIR, REPORTS_DIR,
)

# CSS files are loaded in this exact order (later files override earlier ones).
CSS_FILES: Tuple[str, ...] = (
    "main.css",
    "layout.css",
    "components.css",
    "screens.css",
    "investigation.css",
    "graphs.css",
    "interactions.css",   # Phase 4: Interview Room & Evidence Vault
    "lab.css",            # Phase 5: Digital Analysis Lab
    "library.css",        # Phase 6: Detective's Library
    "evaluation.css",     # Phase 7: case evaluation report
    "progression.css",    # Phase 8: ranks, XP, achievements, saves
    "reveal.css",         # Phase 9: culprit reveal cinematic
    "intro.css",
    "animations.css",
    "typography.css",   # final authority on font families
    "responsive.css",
)

# Data file naming conventions.
CASE_FILE_NAME: str = "case.json"
EVIDENCE_FILE_NAME: str = "evidence.json"
EXAMINATIONS_FILE_NAME: str = "examinations.json"   # Phase 4: evidence examination
CHARACTERS_FILE_NAME: str = "characters.json"
PLAYER_PROFILE_FILE: Path = PLAYER_DIR / "profile.json"
DEFAULT_CASE_ID: str = "case_001"
JSON_ENCODING: str = "utf-8"

# ---------------------------------------------------------------------------
# Theme — Dark Cinematic Cyber-Noir
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Theme:
    midnight_navy: str = "#0B1020"
    deep_slate: str = "#151E32"
    raised_slate: str = "#1D2940"
    electric_blue: str = "#2389FF"
    cyber_cyan: str = "#18C8D9"
    alert_red: str = "#F05252"
    signal_amber: str = "#E6AA48"
    soft_white: str = "#E8EEF7"

    def as_css_variables(self) -> Dict[str, str]:
        """Map theme values to the CSS custom properties used in styles/."""
        return {
            "--midnight-navy": self.midnight_navy,
            "--deep-slate": self.deep_slate,
            "--raised-slate": self.raised_slate,
            "--electric-blue": self.electric_blue,
            "--cyber-cyan": self.cyber_cyan,
            "--alert-red": self.alert_red,
            "--signal-amber": self.signal_amber,
            "--soft-white": self.soft_white,
        }


THEME = Theme()

# ---------------------------------------------------------------------------
# Gameplay constants (consumed by future phases; defined centrally now)
# ---------------------------------------------------------------------------
DIFFICULTY_LEVELS: Tuple[str, ...] = ("rookie", "analyst", "specialist", "elite")
EVIDENCE_TYPES: Tuple[str, ...] = (
    "log_file", "email", "chat_transcript", "network_capture",
    "file_metadata", "financial_record", "screenshot", "device_image",
)
CHARACTER_ROLES: Tuple[str, ...] = ("ally", "suspect", "witness", "victim", "informant")
CASE_STATUSES: Tuple[str, ...] = ("locked", "available", "in_progress", "solved", "cold")

# Display labels (Phase 2 interface)
DIFFICULTY_LABELS: Dict[str, Tuple[str, int]] = {   # id -> (label, pips out of 4)
    "rookie": ("Rookie", 1), "analyst": ("Analyst", 2),
    "specialist": ("Specialist", 3), "elite": ("Elite", 4),
}
STATUS_LABELS: Dict[str, str] = {
    "locked": "Classified", "available": "Open", "in_progress": "Active",
    "solved": "Closed", "cold": "Cold Case",
}
ROLE_LABELS: Dict[str, str] = {
    "ally": "Ally", "suspect": "Person of Interest", "witness": "Witness",
    "victim": "Victim", "informant": "Informant",
}

# Rank ladder: (rank_id, title, xp threshold). Phase 8: loaded from
# data/progression/ranks.json (the single source of truth used by the XP engine);
# the built-in tuple is only a fallback if that file is missing or unreadable.
_FALLBACK_RANKS: Tuple[Tuple[str, str, int], ...] = (
    ("rank_01", "Trainee Detective", 0),
    ("rank_02", "Junior Investigator", 300),
    ("rank_03", "Field Investigator", 900),
    ("rank_04", "Cyber Detective", 1700),
    ("rank_05", "Senior Cyber Detective", 2600),
    ("rank_06", "Special Investigation Officer", 3600),
    ("rank_07", "Elite Cyber Investigator", 4400),
    ("rank_08", "Master Detective", 5200),
)


def _load_ranks() -> Tuple[Tuple[str, str, int], ...]:
    import json
    try:
        with open(DATA_DIR / "progression" / "ranks.json", encoding="utf-8") as fh:
            ranks = json.load(fh)["ranks"]
        return tuple(sorted(((str(r["rank_id"]), str(r["title"]), int(r["xp"])) for r in ranks), key=lambda r: r[2]))
    except (OSError, ValueError, KeyError, TypeError):
        return _FALLBACK_RANKS


RANKS: Tuple[Tuple[str, str, int], ...] = _load_ranks()

# ---------------------------------------------------------------------------
# Screens (session-state navigation)
# ---------------------------------------------------------------------------
SCREENS: Dict[str, str] = {
    "menu": "Main Menu",
    "hq": "Cybercrime Headquarters",
    "library": "Case Library",
    "handbook": "Detective's Library",
    "profile": "Player Profile",
    "briefing": "Mission Briefing",
    "investigation": "Investigation Console",
    "intro": "Intro",
    "vault": "Evidence Vault",
    "interview": "Interview Room",
    "lab": "Analysis Lab",
}
DEFAULT_SCREEN: str = "menu"
# Screens shown in the in-game top navigation bar, in order.
NAV_SCREENS: Tuple[str, ...] = ("hq", "library", "vault", "lab", "handbook", "profile")

# ---------------------------------------------------------------------------
# Typography — all fonts are embedded from assets/fonts (no web-font CDNs).
#
#   Role      Preferred        Bundled fallback (used now)   Use
#   display   Orbitron         Tektur                        logo, major titles, cinematic headings
#   ui        Rajdhani         Jura                          navigation, interface headings, buttons, labels
#   body      Sora             Outfit                        dialogue, descriptions, readable text
#   mono      IBM Plex Mono    (bundled)                     terminal text, IPs, timestamps, logs, IDs
#
# Orbitron, Rajdhani and Sora were not available offline at build time.
# Drop their files into assets/fonts (any listed filename) and they are
# embedded and used automatically — no code change needed.
# ---------------------------------------------------------------------------
def _faces(family: str, weight: int, *stems: str) -> Dict[str, object]:
    files = tuple(f"{stem}{ext}" for stem in stems for ext in (".woff2", ".woff", ".ttf"))
    return {"family": family, "weight": weight, "files": files}


FONT_FACES: Tuple[Dict[str, object], ...] = (
    # Preferred families (picked up when their files are added)
    _faces("Orbitron", 500, "Orbitron-Medium", "Orbitron-VariableFont_wght"),
    _faces("Orbitron", 700, "Orbitron-Bold", "Orbitron-VariableFont_wght"),
    _faces("Rajdhani", 500, "Rajdhani-Medium"),
    _faces("Rajdhani", 600, "Rajdhani-SemiBold"),
    _faces("Rajdhani", 700, "Rajdhani-Bold"),
    _faces("Sora", 400, "Sora-Regular", "Sora-VariableFont_wght"),
    _faces("Sora", 600, "Sora-SemiBold", "Sora-VariableFont_wght"),
    # Bundled fallbacks
    _faces("Tektur", 400, "Tektur-Regular"),
    _faces("Tektur", 500, "Tektur-Medium"),
    _faces("Jura", 300, "Jura-Light"),
    _faces("Jura", 500, "Jura-Medium"),
    _faces("Outfit", 400, "Outfit-Regular"),
    _faces("Outfit", 700, "Outfit-Bold"),
    _faces("IBM Plex Mono", 400, "IBMPlexMono-Regular"),
    _faces("IBM Plex Mono", 700, "IBMPlexMono-Bold"),
)
# Faces that ship with the project; the others are optional upgrades.
BUNDLED_FONT_FAMILIES: Tuple[str, ...] = ("Tektur", "Jura", "Outfit", "IBM Plex Mono")
PREFERRED_FONT_FAMILIES: Tuple[str, ...] = ("Orbitron", "Rajdhani", "Sora")

FONT_STACKS: Dict[str, str] = {
    "--font-display": '"Orbitron", "Tektur", "Segoe UI", system-ui, sans-serif',
    "--font-ui": '"Rajdhani", "Jura", "Segoe UI", system-ui, sans-serif',
    "--font-body": '"Sora", "Outfit", "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif',
    "--font-mono": '"IBM Plex Mono", "Cascadia Code", Consolas, Menlo, monospace',
    # Phase 2 alias kept so older rules keep working: body text.
    "--font-sans": '"Sora", "Outfit", "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif',
}

# ---------------------------------------------------------------------------
# Feature flags — keep future-phase features switched off
# ---------------------------------------------------------------------------
FEATURES: Dict[str, bool] = {
    "show_system_diagnostics": True,
    "enable_sound": False,        # Phase 3+
    "enable_database": True,      # Phase 8: SQLite progress, XP, achievements, saves
    "enable_reports": False,      # Phase 3+
    "enable_case_board": False,   # Phase 3+
    "enable_gameplay": True,      # Phase 3: scenario engine & branching play
    "enable_culprit_reveal": True,  # Phase 9: REVEAL THE CULPRIT cinematic after a successful resolution
}


def ensure_directories() -> None:
    """Create any missing runtime directories (safe to call repeatedly)."""
    for directory in REQUIRED_DIRS:
        directory.mkdir(parents=True, exist_ok=True)


def summary() -> Dict[str, str]:
    """Small, serialisable snapshot of the config for diagnostics."""
    return {
        "app": f"{APP_NAME} v{APP_VERSION}",
        "phase": APP_PHASE,
        "base_dir": str(BASE_DIR),
        "css_files": str(len(CSS_FILES)),
    }
