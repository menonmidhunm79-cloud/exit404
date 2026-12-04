"""
Culprit Reveal Cinematic (Phase 9, universal since Phase 9.2) — policy, video lookup, the truth.

    RevealCatalog.load()            reads data/reveals/case_reveals.json
    catalog.is_eligible(result)     Phase 9.2 policy "any_completed_ending": True for the closed
                                    evaluation of ANY ending of a mapped case. The reveal is a
                                    storytelling and educational feature, not a reward, so grade,
                                    score, accusation accuracy and outcome class play no part
    case_truth(data, case_id)       the authored explanation and key evidence (case.json)
    catalog.video(case_id)          VideoAsset: where the supplied video is and whether it is
                                    usable. Only stats the file and reads its 12-byte header;
                                    the video itself is never loaded here
    culprit_identity(data, case_id) the culprit as authored in case.json → solution.culprit_id
                                    and characters.json (the single source of truth)
    validate_reveals(catalog, data) errors / warnings for verify_project.py and the tests

The supplied videos are read-only assets: nothing in the game renames, re-encodes,
moves or writes them. A missing or unreadable video never stops the game.

No Streamlit import.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import config

REVEALS_FILE: Path = config.REVEALS_DIR / "case_reveals.json"

# ISO Base Media (MP4) files start with a box whose type is 'ftyp'.
# Large files still play (Streamlit serves media over HTTP), but are flagged for the release notes.
LARGE_VIDEO_BYTES = 250 * 1024 * 1024


class RevealConfigError(ValueError):
    """case_reveals.json is missing or malformed."""


# The only supported availability policy (Phase 9.2). Kept as data so the policy is visible and validated.
POLICY_ANY_COMPLETED_ENDING = "any_completed_ending"
SUPPORTED_POLICIES = (POLICY_ANY_COMPLETED_ENDING,)


@dataclass(frozen=True)
class RevealRules:
    policy: str


@dataclass(frozen=True)
class VideoAsset:
    case_id: str
    filename: str
    path: Path
    exists: bool
    size_bytes: int
    container: str          # "mp4" when the header is an ISO-BMFF ftyp box, else ""
    brand: str
    problem: str            # "" when playable as far as we can tell

    @property
    def playable(self) -> bool:
        return not self.problem

    @property
    def size_label(self) -> str:
        mb = self.size_bytes / (1024 * 1024)
        return f"{mb:.1f} MB" if mb >= 0.1 else f"{self.size_bytes} bytes"


@dataclass(frozen=True)
class CulpritIdentity:
    case_id: str
    case_number: str
    case_title: str
    codename: str
    character_id: str
    name: str
    title: str
    accent: str
    portrait_asset: Optional[str]
    accomplice_name: str


def _read_header(path: Path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(12)


def inspect_video(case_id: str, filename: str, video_dir: Path) -> VideoAsset:
    path = Path(video_dir) / filename
    if not path.is_file():
        return VideoAsset(case_id, filename, path, False, 0, "", "", "missing")
    try:
        size = path.stat().st_size
        header = _read_header(path)
    except OSError as exc:
        return VideoAsset(case_id, filename, path, True, 0, "", "", f"unreadable ({type(exc).__name__})")
    if size == 0:
        return VideoAsset(case_id, filename, path, True, 0, "", "", "empty file")
    if len(header) < 12 or header[4:8] != b"ftyp":
        return VideoAsset(case_id, filename, path, True, size, "", "", "not an MP4 container")
    # Any ISO-BMFF brand is accepted; whether the codec plays is the browser's decision.
    brand = header[8:12].decode("latin-1").strip()
    return VideoAsset(case_id, filename, path, True, size, "mp4", brand, "")


class RevealCatalog:
    def __init__(self, rules: RevealRules, videos: Mapping[str, str], video_dir: Path):
        self.rules = rules
        self.videos: Dict[str, str] = dict(videos)
        self.video_dir = Path(video_dir)

    # ------------------------------------------------------------------ loading
    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], video_dir: Optional[Path] = None) -> "RevealCatalog":
        if not isinstance(raw, Mapping):
            raise RevealConfigError("case_reveals.json must be an object")
        availability = raw.get("availability")
        videos = raw.get("videos")
        if not isinstance(availability, Mapping) or not isinstance(videos, Mapping):
            raise RevealConfigError("case_reveals.json needs 'availability' and 'videos' objects")
        policy = str(availability.get("policy") or "")
        if policy not in SUPPORTED_POLICIES:
            raise RevealConfigError(f"availability.policy must be one of {SUPPORTED_POLICIES}")
        return cls(RevealRules(policy), {str(k): str(v) for k, v in videos.items()}, video_dir or config.REVEAL_VIDEOS_DIR)

    @classmethod
    def load(cls, path: Optional[Path] = None, video_dir: Optional[Path] = None) -> "RevealCatalog":
        target = Path(path or REVEALS_FILE)
        try:
            raw = json.loads(target.read_text(encoding=config.JSON_ENCODING))
        except (OSError, json.JSONDecodeError) as exc:
            raise RevealConfigError(f"cannot read {target.name}: {type(exc).__name__}") from exc
        return cls.from_dict(raw, video_dir)

    # ------------------------------------------------------------------ rules
    def is_eligible(self, result: Any) -> bool:
        """Any completed ending of a mapped case (Phase 9.2). Performance is deliberately ignored:
        only "is this a closed evaluation, and does its case have a reveal?" matters."""
        if result is None or not getattr(result, "ending_id", None):
            return False
        return getattr(result, "case_id", None) in self.videos

    # ------------------------------------------------------------------ assets
    def video(self, case_id: str) -> Optional[VideoAsset]:
        filename = self.videos.get(case_id)
        if not filename:
            return None
        return inspect_video(case_id, filename, self.video_dir)

    def all_videos(self) -> List[VideoAsset]:
        return [self.video(case_id) for case_id in sorted(self.videos)]


def culprit_identity(data: Any, case_id: str) -> Optional[CulpritIdentity]:
    """The authored culprit — from case.json → solution and characters.json only."""
    case = (getattr(data, "cases", {}) or {}).get(case_id)
    if not case:
        return None
    solution = case.get("solution") or {}
    culprit_id = solution.get("culprit_id")
    character = (getattr(data, "characters", {}) or {}).get(culprit_id) if culprit_id else None
    if not character:
        return None
    accomplice = (getattr(data, "characters", {}) or {}).get(solution.get("accomplice_id")) if solution.get("accomplice_id") else None
    return CulpritIdentity(
        case_id=case_id, case_number=str(case.get("case_number", "")), case_title=str(case.get("title", "")),
        codename=str(case.get("codename", "")), character_id=str(culprit_id), name=str(character.get("name", "")),
        title=str(character.get("title", "")), accent=str(character.get("accent_color") or "#F05252"),
        portrait_asset=character.get("portrait_asset"), accomplice_name=str((accomplice or {}).get("name", "")),
    )


@dataclass(frozen=True)
class CaseTruth:
    explanation: str
    key_evidence: Tuple[str, ...]        # evidence titles, in solution.key_evidence order


def case_truth(data: Any, case_id: str) -> Optional[CaseTruth]:
    """What really happened, as authored: solution.explanation and the titles of solution.key_evidence."""
    case = (getattr(data, "cases", {}) or {}).get(case_id)
    if not case:
        return None
    solution = case.get("solution") or {}
    evidence = getattr(data, "evidence", {}) or {}
    titles = tuple(str(evidence[e].get("title", e)) for e in solution.get("key_evidence") or () if e in evidence)
    return CaseTruth(explanation=str(solution.get("explanation", "")), key_evidence=titles)


def validate_reveals(catalog: RevealCatalog, data: Any) -> Tuple[List[str], List[str]]:
    """(errors, warnings). Missing video files are warnings: the game must keep working without them."""
    errors: List[str] = []
    warnings: List[str] = []
    if catalog.rules.policy not in SUPPORTED_POLICIES:
        errors.append(f"reveals: unsupported availability policy '{catalog.rules.policy}'")
    cases = getattr(data, "cases", {}) or {}
    for case_id, filename in sorted(catalog.videos.items()):
        if case_id not in cases:
            errors.append(f"reveals: video mapped to unknown case '{case_id}'")
        if Path(filename).name != filename or not filename.lower().endswith(".mp4"):
            errors.append(f"reveals: {case_id} → '{filename}' must be a plain .mp4 file name")
        expected = f"{case_id}.mp4"
        if filename != expected:
            errors.append(f"reveals: {case_id} must map to '{expected}', found '{filename}'")
        if culprit_identity(data, case_id) is None:
            errors.append(f"reveals: {case_id} has no authored culprit in case.json/characters.json")
        truth = case_truth(data, case_id)
        if truth is None or not truth.explanation or not truth.key_evidence:
            errors.append(f"reveals: {case_id} needs solution.explanation and resolvable solution.key_evidence")
    for case_id in sorted(cases):
        if case_id not in catalog.videos:
            warnings.append(f"reveals: {case_id} has no reveal video mapped")
    for asset in catalog.all_videos():
        if asset and asset.problem:
            warnings.append(f"reveals: {asset.case_id} video {asset.filename}: {asset.problem}")
    return errors, warnings
