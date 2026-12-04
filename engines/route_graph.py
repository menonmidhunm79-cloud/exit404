"""
Route graph — the investigation navigation map, built from the real engine state.

Nodes are scenes with a map status derived from the engine:
    current     the scene being played
    completed   visited
    available   reachable by a choice the player can take right now
    locked      locked scene, or a choice to it is visible but gated
    unexplored  unlocked but not reachable from the current scene
    hidden      undiscovered hidden scene (title masked)
plus their kind (standard / shared / optional / hidden).
Edges are the scenario's choices:
    path        a transition the player actually made
    available   a choice the player can take right now
    structural  the rest of the forward branching structure
Undiscovered hidden scenes are masked, and no edge reveals them.

Layout comes from data/scenarios/layouts/<scenario_id>.json when present
(hand-tuned grid positions), otherwise from an automatic layered layout.
"""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config
from engines.evidence_network import Graph, GraphEdge, GraphNode
from engines.investigation_state import InvestigationState
from engines.scenario_engine import ScenarioEngine

ENDING_NODE = "__verdict__"
CANVAS_WIDTH = 1000
ROW_UNITS = 104


def layouts_dir() -> Path:
    return config.SCENARIOS_DIR / "layouts"


def load_layout(scenario_id: str) -> Optional[Dict[str, Any]]:
    path = layouts_dir() / f"{scenario_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def validate_layout(layout: Dict[str, Any], engine: ScenarioEngine) -> List[str]:
    errors: List[str] = []
    where = f"layout '{layout.get('scenario_id', '?')}'"
    positions = layout.get("positions", {})
    cols, rows = layout.get("columns"), layout.get("rows")
    if not isinstance(cols, int) or not isinstance(rows, int) or cols < 1 or rows < 1:
        errors.append(f"{where}: 'columns' and 'rows' must be positive integers")
        return errors
    scenes = set(engine.scenario.scenes)
    for scene_id in sorted(scenes - set(positions)):
        errors.append(f"{where}: no position for scene '{scene_id}'")
    for scene_id in sorted(set(positions) - scenes):
        errors.append(f"{where}: position for unknown scene '{scene_id}'")
    seen: Dict[Tuple[float, float], str] = {}
    for scene_id, pos in positions.items():
        if not (isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, (int, float)) for v in pos)):
            errors.append(f"{where}: position of '{scene_id}' must be [column, row]")
            continue
        col, row = pos
        if not (0 <= col < cols and 0 <= row < rows):
            errors.append(f"{where}: '{scene_id}' is outside the {cols}x{rows} grid")
        key = (float(col), float(row))
        if key in seen:
            errors.append(f"{where}: '{scene_id}' overlaps '{seen[key]}'")
        seen[key] = scene_id
    return errors


def auto_layout(engine: ScenarioEngine) -> Dict[str, Any]:
    """Layered layout: column = shortest distance from the entry, row = order within the column."""
    scenario = engine.scenario
    depth = {scenario.entry_scene: 0}
    queue = deque([scenario.entry_scene])
    while queue:
        current = queue.popleft()
        for choice in scenario.scenes[current].choices:
            if choice.next_scene in scenario.scenes and choice.next_scene not in depth:
                depth[choice.next_scene] = depth[current] + 1
                queue.append(choice.next_scene)
    for scene_id in scenario.scene_order:   # unreachable scenes go last
        depth.setdefault(scene_id, max(depth.values()) + 1)
    route_order = {r: i for i, r in enumerate(scenario.routes)} if scenario.routes else {}
    columns: Dict[int, List[str]] = {}
    for scene_id in scenario.scene_order:
        columns.setdefault(depth[scene_id], []).append(scene_id)
    rows = max(len(v) for v in columns.values())
    positions = {}
    for col, scene_ids in columns.items():
        scene_ids.sort(key=lambda s: (route_order.get(scenario.scenes[s].route, 99), scenario.scene_order.index(s)))
        offset = (rows - len(scene_ids)) / 2
        for i, scene_id in enumerate(scene_ids):
            positions[scene_id] = [col, offset + i]
    return {"scenario_id": scenario.scenario_id, "columns": max(columns) + 1, "rows": rows, "positions": positions}


def build_route_graph(engine: ScenarioEngine, state: InvestigationState,
                      layout: Optional[Dict[str, Any]] = None, ending_title: Optional[str] = None) -> Graph:
    scenario = engine.scenario
    layout = layout or load_layout(scenario.scenario_id) or auto_layout(engine)
    if validate_layout(layout, engine):
        layout = auto_layout(engine)
    cols, rows = layout["columns"] + 1, layout["rows"]   # +1 column for the verdict node
    height = max(320, rows * ROW_UNITS)
    status = {row["scene_id"]: row for row in engine.route_map(state)}
    positions = layout["positions"]
    reachable, gated = set(), set()
    for view in engine.choice_views(state):
        target = view.choice.next_scene
        if view.choice.is_terminal or not target:
            continue
        if view.available:
            reachable.add(target)
        elif view.visible:
            gated.add(target)

    def map_status(scene_id: str) -> str:
        engine_status = status[scene_id]["status"]
        if engine_status in ("current", "hidden"):
            return engine_status
        if engine_status == "visited":
            return "completed" if scene_id not in reachable else "available"
        if scene_id in reachable:
            return "available"
        if engine_status == "locked" or scene_id in gated:
            return "locked"
        return "unexplored"

    nodes: List[GraphNode] = []
    for scene_id in scenario.scene_order:
        scene = scenario.scenes[scene_id]
        row = status[scene_id]
        col, r = positions[scene_id]
        nodes.append(GraphNode(
            node_id=scene_id, kind="scene", label=row["title"],
            sublabel="" if row["status"] == "hidden" else scenario.routes.get(scene.route, scene.route.title()),
            status=map_status(scene_id), optional=scene.kind == "optional",
            meta={"scene_kind": "hidden" if row["status"] == "hidden" else scene.kind, "engine_status": row["status"],
                  "shared": scene.kind == "shared", "visits": state.visit_counts.get(scene_id, 0)},
            x=(col + 0.5) / cols, y=(r + 0.5) / rows))

    # Verdict node: where terminal choices lead.
    terminal_sources = [s.scene_id for s in scenario.scenes.values() if any(c.is_terminal for c in engine.scene_choices(s))]
    verdict_status = "visited" if state.is_complete else "locked"
    nodes.append(GraphNode(node_id=ENDING_NODE, kind="verdict", label=ending_title or "Verdict",
                           sublabel="Case closed" if state.is_complete else "Ending",
                           status=verdict_status, meta={"scene_kind": "verdict"},
                           x=(cols - 0.5) / cols, y=0.5))

    hidden = {sid for sid, row in status.items() if row["status"] == "hidden"}
    path = state.path()
    traversed = set(zip(path, path[1:]))
    if state.is_complete and path:
        traversed.add((path[-1], ENDING_NODE))
    available_targets = set()
    if not state.is_complete:
        for choice in engine.available_choices(state):
            available_targets.add(ENDING_NODE if choice.is_terminal else choice.next_scene)

    edges: Dict[Tuple[str, str], GraphEdge] = {}
    pos_x = {n.node_id: n.x for n in nodes}
    for scene in scenario.scenes.values():
        if scene.scene_id in hidden:
            continue
        for choice in engine.scene_choices(scene):
            target = ENDING_NODE if choice.is_terminal else choice.next_scene
            if target in hidden or target not in pos_x:
                continue
            pair = (scene.scene_id, target)
            if pair in traversed:
                kind = "path"
            elif scene.scene_id == state.current_scene and target in available_targets:
                kind = "available"
            elif pos_x[target] > pos_x[scene.scene_id]:
                kind = "structural"
            else:
                continue   # back-edges are drawn only when used or currently available
            existing = edges.get(pair)
            rank = {"structural": 0, "available": 1, "path": 2}
            if existing is None or rank[kind] > rank[existing.kind]:
                edges[pair] = GraphEdge(scene.scene_id, target, kind, highlight=kind != "structural")

    counts = {s: sum(1 for n in nodes if n.status == s) for s in ("completed", "available", "locked", "unexplored", "hidden")}
    return Graph(nodes=nodes, edges=list(edges.values()), height=height,
                 meta={"columns": cols, "rows": rows, "current": state.current_scene, **counts})
