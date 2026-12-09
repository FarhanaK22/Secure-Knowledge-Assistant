"""Export the compiled LangGraph as Mermaid and an SVG diagram.

Usage: python scripts/export_graph.py

Writes docs/graph.md and docs/graph.svg from the graph that ``build_graph``
compiles. No model server is required.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ska.agent.graph import build_graph  # noqa: E402
from ska.config import Settings  # noqa: E402

# Labels for conditional edges, in the order LangGraph records them.
_EDGE_NOTES = {
    ("route", "retrieve"): "knowledge question",
    ("route", "refuse"): "out of scope",
    ("grade", "generate"): "relevant",
    ("grade", "rewrite"): "weak, first try",
    ("grade", "refuse"): "weak, already rewritten",
    ("cite_check", "__end__"): "citations valid",
    ("cite_check", "refuse"): "missing or invalid citation",
}


def _node_id(node) -> str:
    return node.id if hasattr(node, "id") else str(node)


def _mermaid(drawable) -> str:
    lines = ["flowchart TD"]
    for node in drawable.nodes:
        nid = _node_id(node)
        if nid == "__start__":
            lines.append("    startNode([start])")
        elif nid == "__end__":
            lines.append("    endNode([end])")
        else:
            lines.append(f"    {nid}[{nid}]")
    for edge in drawable.edges:
        src = "startNode" if edge.source == "__start__" else edge.source
        dst = "endNode" if edge.target == "__end__" else edge.target
        note = _EDGE_NOTES.get((edge.source, edge.target))
        if note:
            lines.append(f"    {src} -->|{note}| {dst}")
        else:
            lines.append(f"    {src} --> {dst}")
    return "\n".join(lines)


_EXPECTED_EDGES = {
    ("__start__", "route"),
    ("route", "retrieve"),
    ("route", "refuse"),
    ("retrieve", "grade"),
    ("grade", "generate"),
    ("grade", "rewrite"),
    ("grade", "refuse"),
    ("rewrite", "retrieve"),
    ("generate", "cite_check"),
    ("cite_check", "__end__"),
    ("cite_check", "refuse"),
    ("refuse", "__end__"),
}

_AGENT_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="880" height="700" viewBox="0 0 880 700" role="img" aria-label="LangGraph agent">
<title>Secure Knowledge Assistant agent graph</title>
<style>
  text { font-family: Segoe UI, Arial, sans-serif; fill: #1c1917; }
  .box { fill: #f5f3ff; stroke: #5b4b8a; stroke-width: 1.6; }
  .term { fill: #efeaff; stroke: #5b4b8a; stroke-width: 1.6; }
  .edge { stroke: #44403c; stroke-width: 1.5; fill: none; marker-end: url(#arrow); }
  .lbl { font-size: 12px; fill: #44403c; }
  .node { font-size: 15px; }
</style>
<defs>
  <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
    <path d="M0,0 L8,3 L0,6 Z" fill="#44403c"/>
  </marker>
</defs>
<path class="edge" d="M420,58 L420,86"/>
<path class="edge" d="M420,134 L420,182"/>
<text class="lbl" x="432" y="168">knowledge question</text>
<path class="edge" d="M500,114 C820,114 840,300 782,469"/>
<text class="lbl" x="640" y="108">out of scope</text>
<path class="edge" d="M420,230 L420,286"/>
<path class="edge" d="M420,334 L420,400"/>
<text class="lbl" x="432" y="372">relevant</text>
<path class="edge" d="M500,314 L618,314"/>
<text class="lbl" x="508" y="306">weak, first try</text>
<path class="edge" d="M700,334 C760,380 760,250 500,210"/>
<path class="edge" d="M500,330 C560,400 620,430 680,470"/>
<text class="lbl" x="520" y="430">weak, already rewritten</text>
<path class="edge" d="M420,448 L420,494"/>
<path class="edge" d="M420,542 L420,602"/>
<text class="lbl" x="432" y="582">citations valid</text>
<path class="edge" d="M500,522 L618,490"/>
<text class="lbl" x="508" y="540">missing or invalid citation</text>
<path class="edge" d="M660,490 C540,560 480,590 420,602"/>
<rect class="term" x="340" y="16" width="160" height="42" rx="18"/>
<text class="node" x="420" y="42" text-anchor="middle">start</text>
<rect class="box" x="340" y="92" width="160" height="42" rx="6"/>
<text class="node" x="420" y="118" text-anchor="middle">route</text>
<rect class="box" x="340" y="188" width="160" height="42" rx="6"/>
<text class="node" x="420" y="214" text-anchor="middle">retrieve</text>
<rect class="box" x="340" y="292" width="160" height="42" rx="6"/>
<text class="node" x="420" y="318" text-anchor="middle">grade</text>
<rect class="box" x="620" y="292" width="160" height="42" rx="6"/>
<text class="node" x="700" y="318" text-anchor="middle">rewrite</text>
<rect class="box" x="340" y="406" width="160" height="42" rx="6"/>
<text class="node" x="420" y="432" text-anchor="middle">generate</text>
<rect class="box" x="340" y="500" width="160" height="42" rx="6"/>
<text class="node" x="420" y="526" text-anchor="middle">cite_check</text>
<rect class="box" x="620" y="448" width="160" height="42" rx="6"/>
<text class="node" x="700" y="474" text-anchor="middle">refuse</text>
<rect class="term" x="340" y="608" width="160" height="42" rx="18"/>
<text class="node" x="420" y="634" text-anchor="middle">end</text>
</svg>
"""


def _svg(drawable) -> str:
    """Fixed layout of the compiled graph, readable in a browser and on GitHub."""
    present = {_node_id(n) for n in drawable.nodes}
    missing = {src for pair in _EXPECTED_EDGES for src in pair} - present
    if missing:
        raise RuntimeError(f"graph is missing nodes: {sorted(missing)}")
    seen = {(e.source, e.target) for e in drawable.edges}
    missing_edges = _EXPECTED_EDGES - seen
    if missing_edges:
        raise RuntimeError(f"graph is missing edges: {sorted(missing_edges)}")
    return _AGENT_SVG


def main() -> int:
    graph = build_graph(retriever=None, llm=None, settings=Settings.from_env())  # type: ignore[arg-type]
    drawable = graph.get_graph()
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    body = _mermaid(drawable)
    (docs / "graph.md").write_text(
        "# Agent graph\n\n"
        "Generated by `scripts/export_graph.py` from the compiled LangGraph. "
        "The team never enters this graph: it is read from the API key in server code.\n\n"
        "```mermaid\n" + body + "\n```\n\n"
        "The same diagram is saved as [graph.svg](graph.svg).\n",
        encoding="utf-8",
    )
    (docs / "graph.svg").write_text(_svg(drawable), encoding="utf-8")
    png = docs / "graph.png"
    if png.exists():
        png.unlink()
    print(f"Wrote {docs / 'graph.md'}")
    print(f"Wrote {docs / 'graph.svg'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
