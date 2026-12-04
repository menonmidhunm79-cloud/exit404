"""
Data loader — reads case, scenario, character, evidence and handbook JSON.

Kept free of Streamlit so it can be unit-tested and reused by future
engines (case engine, scoring, reports). The UI layer adds caching.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import config


class DataLoadError(Exception):
    """Raised when a data file is missing or is not valid JSON."""


def load_json(path: Path) -> Any:
    """Load a JSON file, raising DataLoadError with a readable message."""
    path = Path(path)
    if not path.is_file():
        raise DataLoadError(f"File not found: {path}")
    try:
        with path.open("r", encoding=config.JSON_ENCODING) as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise DataLoadError(
            f"Invalid JSON in {path.name} (line {exc.lineno}, col {exc.colno}): {exc.msg}"
        ) from exc


@dataclass
class GameData:
    """Everything loaded from data/, indexed by ID."""

    cases: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    evidence: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    scenarios: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    characters: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    handbooks: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    player: Dict[str, Any] = field(default_factory=dict)
    interactions: Dict[str, Dict[str, Any]] = field(default_factory=dict)   # case_id -> dialogue script
    examinations: Dict[str, Dict[str, Any]] = field(default_factory=dict)   # case_id -> examination catalog
    analysis: Dict[str, Dict[str, Any]] = field(default_factory=dict)       # case_id -> Analysis Lab config
    library: Dict[str, Dict[str, Any]] = field(default_factory=dict)        # book_id -> Detective's Library book
    evaluation: Dict[str, Dict[str, Any]] = field(default_factory=dict)     # case_id -> evaluation & scoring rules
    errors: List[str] = field(default_factory=list)
    files_loaded: int = 0

    def get_case(self, case_id: str) -> Dict[str, Any] | None:
        return self.cases.get(case_id)

    def evidence_for_case(self, case_id: str) -> List[Dict[str, Any]]:
        return [e for e in self.evidence.values() if e.get("_case_id") == case_id]

    def characters_for_case(self, case_id: str) -> List[Dict[str, Any]]:
        case = self.get_case(case_id) or {}
        return [self.characters[c] for c in case.get("characters", []) if c in self.characters]

    def cases_in_order(self) -> List[Dict[str, Any]]:
        """Cases sorted by their 'sequence' field (falls back to case_id)."""
        return sorted(self.cases.values(), key=lambda c: (c.get("sequence", 999), c.get("case_id", "")))

    def discoveries_for_evidence(self, evidence_ids: List[str]) -> List[Dict[str, Any]]:
        """Clues from specific evidence, most recently unlocked first."""
        found: List[Dict[str, Any]] = []
        for evidence_id in reversed(evidence_ids):
            ev = self.evidence.get(evidence_id)
            for clue in (ev or {}).get("clues", []):
                found.append({**clue, "evidence_id": evidence_id, "evidence_title": ev.get("title")})
        return found

    def discoveries_for_case(self, case_id: str) -> List[Dict[str, Any]]:
        """Clues from evidence that is unlocked at case start (no gameplay progress yet)."""
        found: List[Dict[str, Any]] = []
        for ev in self.evidence_for_case(case_id):
            if ev.get("unlocked_by_default"):
                for clue in ev.get("clues", []):
                    found.append({**clue, "evidence_id": ev.get("evidence_id"), "evidence_title": ev.get("title")})
        return found


def _load_into(target: Dict[str, Dict[str, Any]], records: List[Dict[str, Any]],
               id_key: str, data: GameData, source: Path, extra: Dict[str, Any] | None = None) -> None:
    for record in records:
        record_id = record.get(id_key) if isinstance(record, dict) else None
        if not record_id:
            data.errors.append(f"{source.name}: record without '{id_key}' skipped")
            continue
        if record_id in target:
            data.errors.append(f"{source.name}: duplicate {id_key} '{record_id}'")
            continue
        if extra:
            record = {**record, **extra}
        target[record_id] = record


def _safe_load(path: Path, data: GameData) -> Any:
    try:
        payload = load_json(path)
        data.files_loaded += 1
        return payload
    except DataLoadError as exc:
        data.errors.append(str(exc))
        return None


def load_game_data(data_dir: Path | None = None) -> GameData:
    """
    Load all game data. Problems are collected in GameData.errors
    instead of raising, so the UI can show a diagnostic instead of crashing.
    """
    root = Path(data_dir) if data_dir else config.DATA_DIR
    cases_dir = root / "cases"
    data = GameData()

    # Cases: data/cases/<case_id>/case.json (+ evidence.json)
    if cases_dir.is_dir():
        for case_dir in sorted(p for p in cases_dir.iterdir() if p.is_dir()):
            case_path = case_dir / config.CASE_FILE_NAME
            case = _safe_load(case_path, data)
            if isinstance(case, dict):
                _load_into(data.cases, [case], "case_id", data, case_path)

            exam_path = case_dir / config.EXAMINATIONS_FILE_NAME
            if exam_path.is_file():
                catalog = _safe_load(exam_path, data)
                if isinstance(catalog, dict):
                    data.examinations[catalog.get("case_id") or case_dir.name] = catalog

            evidence_path = case_dir / config.EVIDENCE_FILE_NAME
            if evidence_path.is_file():
                bundle = _safe_load(evidence_path, data)
                if isinstance(bundle, dict):
                    _load_into(data.evidence, bundle.get("evidence", []), "evidence_id",
                               data, evidence_path, extra={"_case_id": bundle.get("case_id")})

    # Scenarios: one file per scenario
    for path in sorted((root / "scenarios").glob("*.json")):
        scenario = _safe_load(path, data)
        if isinstance(scenario, dict):
            _load_into(data.scenarios, [scenario], "scenario_id", data, path)

    # Characters: any *.json containing a "characters" list
    for path in sorted((root / "characters").glob("*.json")):
        bundle = _safe_load(path, data)
        if isinstance(bundle, dict):
            _load_into(data.characters, bundle.get("characters", []), "character_id", data, path)

    # Handbooks: one file per handbook
    for path in sorted((root / "handbooks").glob("*.json")):
        handbook = _safe_load(path, data)
        if isinstance(handbook, dict):
            _load_into(data.handbooks, [handbook], "handbook_id", data, path)

    # Character interactions: one file per case
    for path in sorted((root / "interactions").glob("*.json")):
        script = _safe_load(path, data)
        if isinstance(script, dict):
            case_id = script.get("case_id")
            if not case_id:
                data.errors.append(f"{path.name}: interaction file without 'case_id'")
            elif case_id in data.interactions:
                data.errors.append(f"{path.name}: duplicate interactions for '{case_id}'")
            else:
                data.interactions[case_id] = script

    # Analysis Lab configuration: one file per case (Phase 5)
    for path in sorted((root / "analysis").glob("*.json")):
        lab = _safe_load(path, data)
        if isinstance(lab, dict):
            case_id = lab.get("case_id")
            if not case_id or case_id in data.analysis:
                data.errors.append(f"{path.name}: missing or duplicate case_id")
            else:
                data.analysis[case_id] = lab

    # Detective's Library: one file per book (Phase 6)
    for path in sorted((root / "library").glob("*.json")):
        book = _safe_load(path, data)
        if isinstance(book, dict):
            book_id = book.get("book_id")
            if not book_id or book_id in data.library:
                data.errors.append(f"{path.name}: missing or duplicate book_id")
            else:
                data.library[book_id] = book

    # Evaluation & scoring rules: one file per case (Phase 7)
    for path in sorted((root / "evaluation").glob("*.json")):
        rules = _safe_load(path, data)
        if isinstance(rules, dict):
            case_id = rules.get("case_id")
            if not case_id or case_id in data.evaluation:
                data.errors.append(f"{path.name}: missing or duplicate case_id")
            else:
                data.evaluation[case_id] = rules

    # Player profile: data/player/profile.json (single file)
    profile_path = root / "player" / config.PLAYER_PROFILE_FILE.name
    if profile_path.is_file():
        profile = _safe_load(profile_path, data)
        if isinstance(profile, dict):
            data.player = profile
    else:
        data.errors.append(f"File not found: {profile_path}")

    return data
