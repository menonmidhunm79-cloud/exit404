"""
Evidence network — builds the investigation's evidence graph from real data.

Columns: EVENTS (scenes where evidence was uncovered) → EVIDENCE → PERSONS
(characters linked to discovered evidence). Undiscovered evidence appears
only as anonymous "sealed" placeholders: no id, title, type or clue text
of locked evidence ever enters the graph.

Pure Python: reads GameData, the scenario and InvestigationState; never
changes them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set

from engines.data_loader import GameData
from engines.investigation_state import InvestigationState
from engines.scenario_engine import ScenarioEngine

CANVAS_WIDTH = 1000
COLUMN_X = {"event": 0.15, "evidence": 0.5, "person": 0.85}
ROW_HEIGHT = 96
CANVAS_PADDING = 30
MIN_HEIGHT = 340


@dataclass
class GraphNode:
    node_id: str
    kind: str               # event | evidence | person | sealed
    label: str
    sublabel: str = ""
    status: str = "discovered"   # discovered | new | sealed | current
    optional: bool = False
    meta: Dict[str, Any] = field(default_factory=dict)
    x: float = 0.0           # 0..1 of canvas width
    y: float = 0.0           # 0..1 of canvas height


@dataclass
class GraphEdge:
    source: str
    target: str
    kind: str                # uncovered | linked | contradicts | path | available | structural
    highlight: bool = False


@dataclass
class Graph:
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    width: int = CANVAS_WIDTH
    height: int = MIN_HEIGHT
    meta: Dict[str, Any] = field(default_factory=dict)

    def node(self, node_id: str) -> Optional[GraphNode]:
        return next((n for n in self.nodes if n.node_id == node_id), None)


def short_evidence_id(evidence_id: str) -> str:
    """'ev_005_vpn_capture' -> 'EV-005'."""
    parts = evidence_id.split("_")
    return f"EV-{parts[1]}" if len(parts) > 1 and parts[1].isdigit() else evidence_id.upper()


def evidence_sources(engine: ScenarioEngine) -> Dict[str, Set[str]]:
    """evidence_id -> kinds of scenes that can unlock it (standard/shared/optional/hidden)."""
    sources: Dict[str, Set[str]] = {}
    for scene in engine.scenario.scenes.values():
        for ev in scene.on_enter.unlock_evidence:
            sources.setdefault(ev, set()).add(scene.kind)
        for choice in scene.choices:
            for ev in choice.effects.unlock_evidence:
                sources.setdefault(ev, set()).add(scene.kind)
    return sources


def is_optional_evidence(evidence_id: str, sources: Dict[str, Set[str]]) -> bool:
    kinds = sources.get(evidence_id, set())
    return bool(kinds) and kinds <= {"optional", "hidden"}


def evidence_origin(state: InvestigationState) -> Dict[str, str]:
    """
    evidence_id -> where it was logged: a scene id, or (Phase 4) an external
    source such as 'conversation:<character_id>' / 'examination:<evidence_id>'.
    """
    origin: Dict[str, str] = {}
    scene = state.history[0].get("scene_id") if state.history else state.current_scene
    external: Optional[str] = None
    for event in state.history:
        kind = event.get("type")
        if kind == "enter":
            scene, external = event.get("scene_id", scene), None
        elif kind == "choice":
            external = None
        elif kind == "external":
            external = event.get("source")
        elif kind == "evidence":
            origin.setdefault(event["evidence_id"], external or scene)
    return origin


def _spread(items: List[GraphNode], column: str, height: int) -> None:
    usable = height - 2 * CANVAS_PADDING
    for i, node in enumerate(items):
        node.x = COLUMN_X[column]
        node.y = (CANVAS_PADDING + (usable * (i + 0.5) / max(len(items), 1))) / height


def _source_node(origin: str, data: GameData) -> Optional[GraphNode]:
    """Event node for evidence found outside a scene (Phase 4: interviews, examinations)."""
    if origin.startswith("conversation:"):
        cid = origin.split(":", 1)[1]
        name = data.characters.get(cid, {}).get("name", cid)
        return GraphNode(node_id=f"event:{origin}", kind="event", label=f"Interview — {name}", sublabel="Conversation",
                         meta={"source": origin, "scene_kind": "external"})
    if origin.startswith("examination:"):
        ev = origin.split(":", 1)[1]
        return GraphNode(node_id=f"event:{origin}", kind="event", label=f"Examination — {short_evidence_id(ev)}",
                         sublabel="Evidence vault", meta={"source": origin, "scene_kind": "external"})
    return None


def build_evidence_network(data: GameData, engine: ScenarioEngine, state: InvestigationState,
                           new_evidence: Iterable[str] = (), selected: Optional[str] = None,
                           overlay: Optional[Dict[str, Any]] = None) -> Graph:
    """
    overlay (Phase 4, optional): {"examined": {evidence_id: (done, total)},
                                  "contradictions": [{"character_id", "evidence_id", "severity", "title"}]}
    Only discovered evidence is ever used from the overlay.
    """
    overlay = overlay or {}
    case_id = state.case_id
    case_evidence = [e["evidence_id"] for e in data.evidence_for_case(case_id)]
    discovered = [e for e in state.unlocked_evidence if e in case_evidence]
    sealed_ids = [e for e in case_evidence if e not in discovered]
    sources = evidence_sources(engine)
    origin = evidence_origin(state)
    new_set = set(new_evidence)

    events: List[GraphNode] = []
    evidence_nodes: List[GraphNode] = []
    persons: List[GraphNode] = []
    edges: List[GraphEdge] = []
    seen_events: Dict[str, GraphNode] = {}
    seen_people: Dict[str, GraphNode] = {}

    for ev_id in discovered:
        ev = data.evidence.get(ev_id, {})
        scene_id = origin.get(ev_id)
        node_id = f"evidence:{ev_id}"
        evidence_nodes.append(GraphNode(
            node_id=node_id, kind="evidence", label=ev.get("title", ev_id),
            sublabel=short_evidence_id(ev_id), status="new" if ev_id in new_set else "discovered",
            optional=is_optional_evidence(ev_id, sources),
            meta={"evidence_id": ev_id, "type": ev.get("type", ""), "clues": len(ev.get("clues", [])),
                  "examined": tuple(overlay.get("examined", {}).get(ev_id, (0, 0)))}))
        if scene_id and scene_id not in engine.scenario.scenes:
            if scene_id not in seen_events:
                source = _source_node(scene_id, data)
                if source:
                    seen_events[scene_id] = source
                    events.append(source)
            if scene_id in seen_events:
                edges.append(GraphEdge(f"event:{scene_id}", node_id, "uncovered", highlight=ev_id in new_set))
        elif scene_id and scene_id in engine.scenario.scenes:
            if scene_id not in seen_events:
                scene = engine.scenario.scenes[scene_id]
                seen_events[scene_id] = GraphNode(
                    node_id=f"event:{scene_id}", kind="event", label=scene.title,
                    sublabel=scene.location or engine.scenario.routes.get(scene.route, scene.route),
                    status="current" if scene_id == state.current_scene and not state.is_complete else "discovered",
                    optional=scene.kind in ("optional", "hidden"), meta={"scene_id": scene_id, "scene_kind": scene.kind})
                events.append(seen_events[scene_id])
            edges.append(GraphEdge(f"event:{scene_id}", node_id, "uncovered", highlight=ev_id in new_set))
        for char_id in ev.get("linked_characters", []):
            char = data.characters.get(char_id)
            if not char:
                continue
            if char_id not in seen_people:
                seen_people[char_id] = GraphNode(
                    node_id=f"person:{char_id}", kind="person", label=char.get("name", char_id),
                    sublabel=char.get("role", ""), meta={"character_id": char_id, "role": char.get("role", ""),
                                                          "portrait": char.get("portrait_asset"),
                                                          "accent": char.get("accent_color", "#18C8D9")})
                persons.append(seen_people[char_id])
            edges.append(GraphEdge(node_id, f"person:{char_id}", "linked", highlight=ev_id in new_set))

    # Phase 4: contradictions link a person's statement to discovered evidence.
    contradiction_count = 0
    for c in overlay.get("contradictions", []):
        ev_id, char_id = c.get("evidence_id"), c.get("character_id")
        if ev_id not in discovered or char_id not in data.characters:
            continue
        if char_id not in seen_people:
            char = data.characters[char_id]
            seen_people[char_id] = GraphNode(
                node_id=f"person:{char_id}", kind="person", label=char.get("name", char_id), sublabel=char.get("role", ""),
                meta={"character_id": char_id, "role": char.get("role", ""), "portrait": char.get("portrait_asset"),
                      "accent": char.get("accent_color", "#18C8D9")})
            persons.append(seen_people[char_id])
        seen_people[char_id].meta["contradictions"] = seen_people[char_id].meta.get("contradictions", 0) + 1
        edges.append(GraphEdge(f"evidence:{ev_id}", f"person:{char_id}", "contradicts", highlight=True))
        contradiction_count += 1

    sealed_nodes = [GraphNode(node_id=f"sealed:{i}", kind="sealed", label="Sealed evidence", sublabel="Not yet discovered",
                              status="sealed", optional=is_optional_evidence(ev_id, sources))
                    for i, ev_id in enumerate(sealed_ids, start=1)]

    rows = max(len(events), len(evidence_nodes) + len(sealed_nodes), len(persons), 1)
    height = max(MIN_HEIGHT, rows * ROW_HEIGHT + 2 * CANVAS_PADDING)
    _spread(events, "event", height)
    _spread(evidence_nodes + sealed_nodes, "evidence", height)
    _spread(persons, "person", height)

    if selected:
        touching = {selected} | {e.target for e in edges if e.source == selected} | {e.source for e in edges if e.target == selected}
        for edge in edges:
            if edge.source == selected or edge.target == selected:
                edge.highlight = True
        for node in events + evidence_nodes + persons:
            node.meta["related"] = node.node_id in touching

    return Graph(nodes=events + evidence_nodes + sealed_nodes + persons, edges=edges, height=height,
                 meta={"discovered": len(discovered), "sealed": len(sealed_ids), "total": len(case_evidence),
                       "persons": len(persons), "events": len(events), "selected": selected,
                       "contradictions": contradiction_count})


def evidence_details(data: GameData, engine: ScenarioEngine, state: InvestigationState, evidence_id: str) -> Optional[Dict[str, Any]]:
    """Detail view for one DISCOVERED evidence item (None for locked or unknown ids)."""
    if evidence_id not in state.unlocked_evidence:
        return None
    ev = data.evidence.get(evidence_id)
    if not ev:
        return None
    origin = evidence_origin(state).get(evidence_id)
    scene = engine.scenario.scenes.get(origin) if origin else None
    source = _source_node(origin, data) if origin and not scene else None
    related = []
    linked = set(ev.get("linked_characters", []))
    for other in state.unlocked_evidence:
        if other != evidence_id and linked & set(data.evidence.get(other, {}).get("linked_characters", [])):
            related.append({"evidence_id": other, "title": data.evidence[other].get("title", other)})
    return {
        "evidence_id": evidence_id, "short_id": short_evidence_id(evidence_id), "title": ev.get("title", ""),
        "type": ev.get("type", ""), "source": ev.get("source", ""), "collected_at": ev.get("collected_at"),
        "summary": ev.get("summary", ""), "integrity_hash": ev.get("integrity_hash", ""),
        "clues": ev.get("clues", []),
        "persons": [data.characters[c] for c in ev.get("linked_characters", []) if c in data.characters],
        "uncovered_in": scene.title if scene else (source.label if source else None),
        "optional": is_optional_evidence(evidence_id, evidence_sources(engine)),
        "related": related,
    }
