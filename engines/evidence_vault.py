"""
Evidence Vault & examination engine.

data/cases/<case_id>/examinations.json describes, per evidence item:
  category, importance, relevance  — vault metadata
  view                             — what the player inspects (email, log,
                                     table, chat, record)
  findings                         — inspection points; each reveals a
                                     finding, can require other findings /
                                     evidence, highlights parts of the view
                                     and may apply external effects (lead
                                     flags, evidence or scene unlocks)

Undiscovered evidence is never listed, viewed or examined: every entry
point checks InvestigationState.unlocked_evidence first.

Pure Python: no Streamlit.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

import config
from engines.data_loader import GameData
from engines.dialogue_engine import (
    DialogueEngine,
    InteractionError,
    InteractionResult,
    StaleInteractionError,
    UnavailableError,
)
from engines.evidence_network import evidence_origin, short_evidence_id
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState

CATEGORY_BY_TYPE = {
    "log_file": "Access logs", "email": "Communications", "chat_transcript": "Communications",
    "network_capture": "Network captures", "financial_record": "Financial records",
    "file_metadata": "Account records", "screenshot": "Media", "device_image": "Device images",
}
IMPORTANCE_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
STATUS_LABELS = {"unexamined": "Unexamined", "in_progress": "Partially examined", "complete": "Fully examined"}
VIEW_KINDS = ("email", "log", "table", "chat", "record")


class LockedEvidenceError(InteractionError):
    """The evidence has not been discovered in this investigation."""


class DuplicateFindingError(InteractionError):
    """The finding has already been revealed."""


@dataclass(frozen=True)
class Finding:
    finding_id: str
    action: str
    text: str
    requires: Optional[Mapping[str, Any]] = None
    locked_hint: str = ""
    highlight: Tuple[str, ...] = ()
    effects: Mapping[str, Any] = field(default_factory=dict)
    significance: str = "supporting"      # key | supporting | context

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Finding":
        return cls(finding_id=str(d.get("finding_id", "")), action=str(d.get("action", "")), text=str(d.get("text", "")),
                   requires=d.get("requires"), locked_hint=str(d.get("locked_hint", "")),
                   highlight=tuple(d.get("highlight", [])), effects=dict(d.get("effects", {})),
                   significance=str(d.get("significance", "supporting")))


@dataclass(frozen=True)
class ExamEntry:
    evidence_id: str
    category: str
    importance: str
    relevance: str
    view: Mapping[str, Any]
    findings: Tuple[Finding, ...]

    @classmethod
    def from_dict(cls, evidence_id: str, d: Mapping[str, Any]) -> "ExamEntry":
        return cls(evidence_id=evidence_id, category=str(d.get("category", "")), importance=str(d.get("importance", "")),
                   relevance=str(d.get("relevance", "")), view=dict(d.get("view", {})),
                   findings=tuple(Finding.from_dict(f) for f in d.get("findings", [])))


@dataclass(frozen=True)
class ExaminationCatalog:
    case_id: str
    entries: Dict[str, ExamEntry]

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "ExaminationCatalog":
        return cls(case_id=str(d.get("case_id", "")),
                   entries={eid: ExamEntry.from_dict(eid, e) for eid, e in dict(d.get("evidence", {})).items()})

    @classmethod
    def empty(cls, case_id: str) -> "ExaminationCatalog":
        return cls(case_id=case_id, entries={})


@dataclass(frozen=True)
class FindingView:
    finding: Finding
    revealed: bool
    available: bool
    reason: str = ""


class ExaminationEngine:
    def __init__(self, catalog: ExaminationCatalog, dialogue: DialogueEngine, data: GameData):
        self.catalog = catalog
        self.dialogue = dialogue
        self.data = data

    # --- guards ----------------------------------------------------------------------
    @staticmethod
    def _require_discovered(inv: InvestigationState, evidence_id: str) -> None:
        if evidence_id not in inv.unlocked_evidence:
            raise LockedEvidenceError("That evidence has not been discovered")

    # --- metadata ----------------------------------------------------------------------
    def category(self, evidence_id: str) -> str:
        entry = self.catalog.entries.get(evidence_id)
        if entry and entry.category:
            return entry.category
        return CATEGORY_BY_TYPE.get(self.data.evidence.get(evidence_id, {}).get("type", ""), "Case files")

    def importance(self, evidence_id: str) -> str:
        entry = self.catalog.entries.get(evidence_id)
        if entry and entry.importance:
            return entry.importance
        clues = self.data.evidence.get(evidence_id, {}).get("clues", [])
        return "high" if any(c.get("is_critical") for c in clues) else "medium"

    def relevance(self, evidence_id: str) -> str:
        entry = self.catalog.entries.get(evidence_id)
        return entry.relevance if entry and entry.relevance else self.data.evidence.get(evidence_id, {}).get("summary", "")

    # --- findings ------------------------------------------------------------------------
    def finding_views(self, inv: InvestigationState, ist: InteractionState, evidence_id: str) -> List[FindingView]:
        self._require_discovered(inv, evidence_id)
        entry = self.catalog.entries.get(evidence_id)
        revealed = ist.findings.get(evidence_id, [])
        views = []
        for f in (entry.findings if entry else ()):
            if f.finding_id in revealed:
                views.append(FindingView(f, revealed=True, available=False))
            elif self.dialogue._eval(f.requires, inv, ist):
                views.append(FindingView(f, revealed=False, available=True))
            else:
                views.append(FindingView(f, revealed=False, available=False, reason=f.locked_hint or "Needs another lead first"))
        return views

    def status(self, inv: InvestigationState, ist: InteractionState, evidence_id: str) -> str:
        entry = self.catalog.entries.get(evidence_id)
        total = len(entry.findings) if entry else 0
        done = len(ist.findings.get(evidence_id, []))
        if total == 0 or done == 0:
            return "unexamined"
        return "complete" if done >= total else "in_progress"

    def examine(self, inv: InvestigationState, ist: InteractionState, evidence_id: str, finding_id: str,
                expected_seq: Optional[int] = None) -> InteractionResult:
        if expected_seq is not None and expected_seq != ist.seq:
            raise StaleInteractionError(f"Examination for action {expected_seq} ignored; vault is at {ist.seq}")
        self._require_discovered(inv, evidence_id)
        view = next((v for v in self.finding_views(inv, ist, evidence_id) if v.finding.finding_id == finding_id), None)
        if view is None:
            raise UnavailableError(f"'{finding_id}' is not an inspection point of this evidence")
        if view.revealed:
            raise DuplicateFindingError(f"'{finding_id}' has already been examined")
        if not view.available:
            raise UnavailableError(f"'{finding_id}' is not available: {view.reason}")
        f = view.finding
        ist.findings.setdefault(evidence_id, []).append(finding_id)
        ist.log.append({"seq": ist.seq, "type": "finding", "evidence_id": evidence_id, "finding_id": finding_id})
        result = InteractionResult(kind="examination", evidence_id=evidence_id, finding_id=finding_id,
                                   prompt=f.action, lines=[f.text])
        self.dialogue._apply_external(inv, ist, f.effects, f"examination:{evidence_id}", result)
        result.new_contradictions = self.dialogue.detect_contradictions(inv, ist)
        ist.seq += 1
        return result

    def grant_finding(self, inv: InvestigationState, ist: InteractionState, evidence_id: str, finding_id: str,
                      source: str) -> Optional[InteractionResult]:
        """
        Phase 5: reveal a finding produced elsewhere (e.g. an Analysis Lab result).
        Same rules as examine(): evidence must be discovered, the finding must exist,
        not be revealed yet and have its requirements met; otherwise nothing happens.
        """
        if evidence_id not in inv.unlocked_evidence:
            return None
        try:
            view = next((v for v in self.finding_views(inv, ist, evidence_id) if v.finding.finding_id == finding_id), None)
        except LockedEvidenceError:
            return None
        if view is None or view.revealed or not view.available:
            return None
        f = view.finding
        ist.findings.setdefault(evidence_id, []).append(finding_id)
        ist.log.append({"seq": ist.seq, "type": "finding", "evidence_id": evidence_id, "finding_id": finding_id, "source": source})
        result = InteractionResult(kind="examination", evidence_id=evidence_id, finding_id=finding_id, prompt=f.action, lines=[f.text])
        self.dialogue._apply_external(inv, ist, f.effects, f"examination:{evidence_id}", result)
        return result

    # --- view ---------------------------------------------------------------------------
    def view(self, inv: InvestigationState, ist: InteractionState, evidence_id: str) -> Dict[str, Any]:
        """View data plus highlight tokens from revealed findings."""
        self._require_discovered(inv, evidence_id)
        entry = self.catalog.entries.get(evidence_id)
        if not entry or not entry.view:
            ev = self.data.evidence.get(evidence_id, {})
            view: Dict[str, Any] = {"kind": "record", "fields": [["Summary", ev.get("summary", "")], ["Source", ev.get("source", "")]]}
        else:
            view = dict(entry.view)
        if view.get("kind") == "log" and view.get("dataset_file"):
            view = {**view, **load_dataset(view["dataset_file"])}
        revealed = set(ist.findings.get(evidence_id, []))
        view["highlights"] = sorted({h for f in (entry.findings if entry else ()) if f.finding_id in revealed for h in f.highlight})
        return view

    # --- vault listing -------------------------------------------------------------------
    def entries(self, inv: InvestigationState, ist: InteractionState) -> List[Dict[str, Any]]:
        case_evidence = [e["evidence_id"] for e in self.data.evidence_for_case(inv.case_id)]
        origin = evidence_origin(inv)
        steps = {}
        for event in inv.history:
            if event.get("type") == "evidence":
                steps.setdefault(event["evidence_id"], event.get("step", 0))
        out = []
        for order, ev_id in enumerate(e for e in inv.unlocked_evidence if e in case_evidence):
            ev = self.data.evidence.get(ev_id, {})
            entry = self.catalog.entries.get(ev_id)
            revealed = ist.findings.get(ev_id, [])
            out.append({
                "evidence_id": ev_id, "short_id": short_evidence_id(ev_id), "title": ev.get("title", ev_id),
                "type": ev.get("type", ""), "category": self.category(ev_id), "importance": self.importance(ev_id),
                "relevance": self.relevance(ev_id), "summary": ev.get("summary", ""), "source": ev.get("source", ""),
                "collected_at": ev.get("collected_at"), "discovered_step": steps.get(ev_id, 0),
                "discovered_via": describe_origin(origin.get(ev_id), self.data, self.dialogue.scenario_engine),
                "discovery_order": order, "status": self.status(inv, ist, ev_id),
                "findings_done": len(revealed), "findings_total": len(entry.findings) if entry else 0,
                "revealed_text": " ".join(f.text for f in (entry.findings if entry else ()) if f.finding_id in revealed),
                "persons": [self.data.characters[c]["name"] for c in ev.get("linked_characters", []) if c in self.data.characters],
            })
        return out

    def sealed_count(self, inv: InvestigationState) -> int:
        case_evidence = [e["evidence_id"] for e in self.data.evidence_for_case(inv.case_id)]
        return len([e for e in case_evidence if e not in inv.unlocked_evidence])


def describe_origin(origin: Optional[str], data: GameData, scenario_engine) -> str:
    if not origin:
        return "Case file"
    if origin.startswith("conversation:"):
        cid = origin.split(":", 1)[1]
        return f"Interview — {data.characters.get(cid, {}).get('name', cid)}"
    if origin.startswith("examination:"):
        return f"Examination — {short_evidence_id(origin.split(':', 1)[1])}"
    scene = scenario_engine.scenario.scenes.get(origin)
    return f"Scene — {scene.title}" if scene else origin


def filter_entries(entries: List[Dict[str, Any]], query: str = "", category: Optional[str] = None,
                   status: Optional[str] = None, sort: str = "discovery") -> List[Dict[str, Any]]:
    q = (query or "").strip().lower()
    out = []
    for e in entries:
        if category and e["category"] != category:
            continue
        if status and e["status"] != status:
            continue
        if q:
            haystack = " ".join(str(e.get(k, "")) for k in ("evidence_id", "short_id", "title", "summary", "source",
                                                            "category", "relevance", "revealed_text")).lower()
            haystack += " " + " ".join(e["persons"]).lower()
            if q not in haystack:
                continue
        out.append(e)
    if sort == "importance":
        out.sort(key=lambda e: (IMPORTANCE_ORDER.get(e["importance"], 9), e["discovery_order"]))
    elif sort == "id":
        out.sort(key=lambda e: e["evidence_id"])
    else:
        out.sort(key=lambda e: e["discovery_order"])
    return out


def load_dataset(filename: str, limit: int = 200) -> Dict[str, Any]:
    from engines.datasets import DatasetError, resolve_dataset_path  # Phase 5: safe file access
    try:
        path = resolve_dataset_path(filename)
    except DatasetError:
        return {"columns": [], "rows": []}
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    return {"columns": rows[0] if rows else [], "rows": rows[1:limit + 1]}
