"""
Graph rendering for the Evidence Network and the Investigation Map.

A graph renders as one positioned canvas:
  * edges: an SVG (data URI) stretched over the canvas, with animated dashes
    (CSS inside the SVG, so it animates without JavaScript);
  * nodes: absolutely positioned HTML at x/y percentages from the engine graph.
Both use the same coordinate space, so they stay aligned at any width.
"""

from __future__ import annotations

import base64
from html import escape
from typing import Dict, List

from components.assets import icon, img, portrait
from engines.evidence_network import Graph, GraphEdge, GraphNode
from engines.route_graph import ENDING_NODE

EDGE_STYLE = """<style>
.e{fill:none;vector-effect:non-scaling-stroke;stroke-linecap:round}
.structural{stroke:#2389FF;stroke-opacity:.22;stroke-width:1.4;stroke-dasharray:3 6}
.uncovered{stroke:#2389FF;stroke-opacity:.55;stroke-width:1.8;stroke-dasharray:6 7;animation:flow 2.6s linear infinite}
.linked{stroke:#18C8D9;stroke-opacity:.42;stroke-width:1.6;stroke-dasharray:4 8;animation:flow 3.4s linear infinite}
.contradicts{stroke:#F05252;stroke-opacity:.85;stroke-width:2.2;stroke-dasharray:2 5;animation:flow 1.6s linear infinite}
.path{stroke:#18C8D9;stroke-opacity:.9;stroke-width:2.6;stroke-dasharray:10 6;animation:flow 1.8s linear infinite}
.available{stroke:#E6AA48;stroke-opacity:.85;stroke-width:2.2;stroke-dasharray:5 6;animation:flow 1.2s linear infinite,pulse 2s ease-in-out infinite}
.hl{stroke-opacity:1;stroke-width:3}
.glow{stroke:#18C8D9;stroke-opacity:.16;stroke-width:9}
.in{animation:fade .9s ease both}
@keyframes flow{to{stroke-dashoffset:-56}}
@keyframes pulse{0%,100%{stroke-opacity:.45}50%{stroke-opacity:1}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
</style>"""


def _edge_path(a: GraphNode, b: GraphNode, width: int, height: int) -> str:
    x1, y1, x2, y2 = a.x * width, a.y * height, b.x * width, b.y * height
    dx = max(abs(x2 - x1) * 0.45, 40)
    if x2 < x1:  # back-edge: arc below the nodes
        mid = max(y1, y2) + height * 0.12
        return f"M{x1:.1f} {y1:.1f} C{x1:.1f} {mid:.1f} {x2:.1f} {mid:.1f} {x2:.1f} {y2:.1f}"
    return f"M{x1:.1f} {y1:.1f} C{x1 + dx:.1f} {y1:.1f} {x2 - dx:.1f} {y2:.1f} {x2:.1f} {y2:.1f}"


def edges_svg_uri(graph: Graph) -> str:
    nodes = {n.node_id: n for n in graph.nodes}
    order = {"structural": 0, "linked": 1, "uncovered": 2, "contradicts": 3, "available": 4, "path": 5}
    parts = []
    for i, edge in enumerate(sorted(graph.edges, key=lambda e: (order.get(e.kind, 0), e.highlight))):
        a, b = nodes.get(edge.source), nodes.get(edge.target)
        if not a or not b:
            continue
        d = _edge_path(a, b, graph.width, graph.height)
        if edge.highlight and edge.kind in ("path", "uncovered", "linked"):
            parts.append(f'<path class="e glow" d="{d}"/>')
        parts.append(f'<path class="e {edge.kind}{" hl" if edge.highlight else ""} in" style="animation-delay:{min(i, 20) * 0.04:.2f}s" d="{d}"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {graph.width} {graph.height}" '
           f'preserveAspectRatio="none">{EDGE_STYLE}{"".join(parts)}</svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _pos(node: GraphNode, index: int) -> str:
    return f"left:{node.x * 100:.2f}%;top:{node.y * 100:.2f}%;--i:{index}"


# --- evidence network --------------------------------------------------------------
TYPE_ICON = {"log_file": "stat_evidence", "email": "alert", "chat_transcript": "clue", "network_capture": "ach_network",
             "financial_record": "stat_cases", "file_metadata": "nav_cases", "screenshot": "stat_accuracy",
             "device_image": "lock"}
ROLE_LABEL = {"suspect": "Person of interest", "ally": "Ally", "witness": "Witness", "victim": "Victim", "informant": "Informant"}


def _evidence_node(node: GraphNode, i: int) -> str:
    cls = [f"x-gnode x-gnode--{node.kind}", f"is-{node.status}"]
    if node.optional:
        cls.append("is-optional")
    if node.meta.get("related"):
        cls.append("is-related")
    title = escape(node.label)
    if node.kind == "evidence":
        tag = '<span class="x-gnode__tag x-gnode__tag--new">New</span>' if node.status == "new" else ""
        if node.optional:
            tag += '<span class="x-gnode__tag x-gnode__tag--opt">Optional</span>'
        done, total = node.meta.get("examined", (0, 0)) or (0, 0)
        if total:
            tag += f'<span class="x-gnode__exam{" is-done" if done >= total else ""}">{done}/{total}</span>'
        inner = (f'<span class="x-gnode__icon">{img(icon(TYPE_ICON.get(node.meta.get("type"), "stat_evidence")))}</span>'
                 f'<span class="x-gnode__body"><span class="x-gnode__id">{escape(node.sublabel)}</span>'
                 f'<span class="x-gnode__label">{title}</span></span>{tag}')
        tooltip = f'{node.sublabel} · {node.label} · {node.meta.get("clues", 0)} clue(s)'
    elif node.kind == "person":
        role = node.meta.get("role", "")
        inner = (f'<span class="x-gnode__face" style="--accent:{escape(node.meta.get("accent", "#18C8D9"))}">'
                 f'{img(portrait(node.meta.get("portrait")))}</span>'
                 f'<span class="x-gnode__body"><span class="x-gnode__label">{title}</span>'
                 f'<span class="x-gnode__sub x-gnode__sub--{escape(role)}">{escape(ROLE_LABEL.get(role, role.title()))}</span></span>')
        if node.meta.get("contradictions"):
            n = node.meta["contradictions"]
            inner += f'<span class="x-gnode__tag x-gnode__tag--contra">{n} contradiction{"s" if n != 1 else ""}</span>'
        tooltip = f'{node.label} — {ROLE_LABEL.get(role, role)}'
    elif node.kind == "event":
        inner = (f'<span class="x-gnode__icon">{img(icon("location"))}</span>'
                 f'<span class="x-gnode__body"><span class="x-gnode__label">{title}</span>'
                 f'<span class="x-gnode__sub">{escape(node.sublabel)}</span></span>')
        tooltip = f'Scene: {node.label}'
    else:  # sealed
        opt = '<span class="x-gnode__tag x-gnode__tag--opt">Optional lead</span>' if node.optional else ""
        inner = (f'<span class="x-gnode__icon">{img(icon("lock"))}</span>'
                 f'<span class="x-gnode__body"><span class="x-gnode__label">Sealed</span>'
                 f'<span class="x-gnode__sub">Not yet discovered</span></span>{opt}')
        tooltip = "Sealed evidence — keep investigating"
    return f'<div class="{" ".join(cls)}" style="{_pos(node, i)}" title="{escape(tooltip)}">{inner}</div>'


def evidence_network_html(graph: Graph) -> str:
    nodes = "".join(_evidence_node(n, i) for i, n in enumerate(graph.nodes))
    cols = ('<div class="x-graph-cols"><span class="x-graph-col" style="left:15%">Events</span>'
            '<span class="x-graph-col" style="left:50%">Evidence</span><span class="x-graph-col" style="left:85%">Persons</span></div>')
    legend = ('<div class="x-graph-legend"><span class="lg-new">New</span><span class="lg-found">Discovered</span>'
              '<span class="lg-opt">Optional</span><span class="lg-sealed">Sealed</span>'
              '<span class="lg-edge-uncovered">Uncovered in</span><span class="lg-edge-linked">Linked to</span>'
              '<span class="lg-edge-contra">Contradicts</span></div>')
    return (f'<div class="x-graph-wrap">{cols}<div class="x-graph-scroll"><div class="x-graph x-graph--evidence" '
            f'style="aspect-ratio:{graph.width}/{graph.height}"><img class="x-graph__edges" src="{edges_svg_uri(graph)}" alt=""/>'
            f'{nodes}</div></div>{legend}</div>')


# --- investigation map ---------------------------------------------------------------
STATUS_LABEL = {"current": "Current", "completed": "Completed", "available": "Available", "locked": "Locked",
                "unexplored": "Unexplored", "hidden": "Undiscovered", "visited": "Closed"}


def _map_node(node: GraphNode, i: int) -> str:
    kind = node.meta.get("scene_kind", "standard")
    cls = ["x-mnode", f"is-{node.status}", f"kind-{kind}"]
    tags = []
    if kind == "shared":
        tags.append('<span class="x-mnode__tag x-mnode__tag--shared">Shared</span>')
    if kind == "optional":
        tags.append('<span class="x-mnode__tag x-mnode__tag--opt">Optional</span>')
    if kind == "hidden" and node.status != "hidden":
        tags.append('<span class="x-mnode__tag x-mnode__tag--hidden">Hidden</span>')
    visits = node.meta.get("visits", 0)
    if visits > 1:
        tags.append(f'<span class="x-mnode__tag">×{visits}</span>')
    if node.node_id == ENDING_NODE:
        cls.append("x-mnode--verdict")
    label = "?" if node.status == "hidden" else node.label
    tooltip = f'{node.label} — {STATUS_LABEL.get(node.status, node.status)}'
    return (f'<div class="{" ".join(cls)}" style="{_pos(node, i)}" title="{escape(tooltip)}">'
            f'<span class="x-mnode__dot"></span><span class="x-mnode__body">'
            f'<span class="x-mnode__title">{escape(label)}</span>'
            f'<span class="x-mnode__meta">{escape(node.sublabel)}</span>{"".join(tags)}</span></div>')


def route_map_graph_html(graph: Graph) -> str:
    nodes = "".join(_map_node(n, i) for i, n in enumerate(graph.nodes))
    legend = ('<div class="x-graph-legend x-graph-legend--map"><span class="lg-current">Current</span>'
              '<span class="lg-completed">Completed</span><span class="lg-available">Available</span>'
              '<span class="lg-locked">Locked</span><span class="lg-unexplored">Unexplored</span>'
              '<span class="lg-hidden">Undiscovered</span><span class="lg-shared">Shared point</span>'
              '<span class="lg-optional">Optional</span><span class="lg-edge-path">Your path</span>'
              '<span class="lg-edge-available">Open move</span></div>')
    return (f'<div class="x-graph-wrap"><div class="x-graph-scroll"><div class="x-graph x-graph--route" '
            f'style="aspect-ratio:{graph.width}/{graph.height}"><img class="x-graph__edges" src="{edges_svg_uri(graph)}" alt=""/>'
            f'{nodes}</div></div>{legend}</div>')


def graph_stats_html(items: List[tuple]) -> str:
    cells = "".join(f'<div class="x-graph-head__cell x-graph-head__cell--{escape(v)}"><span class="x-graph-head__value">{escape(str(n))}</span>'
                    f'<span class="x-graph-head__label">{escape(k)}</span></div>' for k, n, v in items)
    return f'<div class="x-graph-head">{cells}</div>'
