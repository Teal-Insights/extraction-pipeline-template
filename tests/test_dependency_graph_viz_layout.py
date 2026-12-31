from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.dependency_graph_viz import (
    build_cytoscape_structure_payload,
    graph_topology_metrics,
    graphviz_layout_enabled,
    write_dependency_graph_site,
)


def test_graph_topology_metrics_includes_per_sheet_breakdown(synthetic_graph) -> None:
    metrics = graph_topology_metrics(synthetic_graph)

    assert metrics["node_count"] == 6
    assert metrics["edge_count"] == 6
    assert "sheets" in metrics
    assert metrics["sheets"]["Engine"]["node_count"] >= 1
    assert metrics["sheets"]["Engine"]["edge_count"] >= 0


@pytest.mark.parametrize(
    ("layout", "node_count", "edge_count", "expected"),
    [
        ("always", 100_000, 200_000, True),
        ("never", 1, 1, False),
        ("auto", 5, 4, True),
        ("auto", 10_001, 4, False),
        ("auto", 5, 50_001, False),
    ],
)
def test_graphviz_layout_enabled(
    monkeypatch: pytest.MonkeyPatch,
    layout: str,
    node_count: int,
    edge_count: int,
    expected: bool,
) -> None:
    monkeypatch.setenv("GRAPHVIZ_LAYOUT", layout)
    metrics = {"node_count": node_count, "edge_count": edge_count}
    assert graphviz_layout_enabled(metrics) is expected


def test_small_graph_writes_graphviz_preset_layout(
    synthetic_graph,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "graph-site"
    meta = write_dependency_graph_site(synthetic_graph, output_dir)

    payload = json.loads(
        (output_dir / "dependency-graph.json").read_text(encoding="utf-8")
    )
    cell_nodes = [
        node for node in payload["elements"]["nodes"] if node["data"]["type"] == "cell"
    ]
    assert cell_nodes
    assert all("position" in node for node in cell_nodes)
    assert meta["layout_mode"] == "graphviz_preset"

    topology = json.loads(
        (output_dir / "graph-topology.json").read_text(encoding="utf-8")
    )
    assert topology["layout_mode"] == "graphviz_preset"
    assert topology["graphviz_layout_enabled"] is True
    assert topology["dot_byte_size"] > 0
    assert topology["sheets"]["Engine"]["node_count"] >= 1
    assert (output_dir / "dependencies.dot").is_file()


def test_large_graph_skips_graphviz_layout(
    synthetic_graph,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GRAPHVIZ_LAYOUT", "auto")
    monkeypatch.setenv("GRAPHVIZ_NODE_LIMIT", "3")

    output_dir = tmp_path / "graph-site"
    meta = write_dependency_graph_site(synthetic_graph, output_dir)

    payload = json.loads(
        (output_dir / "dependency-graph.json").read_text(encoding="utf-8")
    )
    cell_nodes = [
        node for node in payload["elements"]["nodes"] if node["data"]["type"] == "cell"
    ]
    assert cell_nodes
    assert all("position" not in node for node in cell_nodes)
    assert payload["meta"]["layout"] == "structure_only"
    assert meta["layout_mode"] == "structure_only"

    html = (output_dir / "index.html").read_text(encoding="utf-8")
    assert "Graphviz layout skipped" in html

    topology = json.loads(
        (output_dir / "graph-topology.json").read_text(encoding="utf-8")
    )
    assert topology["graphviz_layout_enabled"] is False


def test_graphviz_layout_always_forces_preset_layout(
    synthetic_graph,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GRAPHVIZ_LAYOUT", "always")
    monkeypatch.setenv("GRAPHVIZ_NODE_LIMIT", "1")

    output_dir = tmp_path / "graph-site"
    meta = write_dependency_graph_site(synthetic_graph, output_dir)

    payload = json.loads(
        (output_dir / "dependency-graph.json").read_text(encoding="utf-8")
    )
    cell_nodes = [
        node for node in payload["elements"]["nodes"] if node["data"]["type"] == "cell"
    ]
    assert all("position" in node for node in cell_nodes)
    assert meta["layout_mode"] == "graphviz_preset"


def test_build_cytoscape_structure_payload_clusters_by_sheet(synthetic_graph) -> None:
    payload = build_cytoscape_structure_payload(synthetic_graph)

    cluster_nodes = [
        node
        for node in payload["elements"]["nodes"]
        if node["data"]["type"] == "cluster"
    ]
    cell_nodes = [
        node for node in payload["elements"]["nodes"] if node["data"]["type"] == "cell"
    ]
    assert cluster_nodes
    assert cell_nodes
    assert all("position" not in node for node in cell_nodes)
    assert payload["meta"]["layout"] == "structure_only"
    assert payload["meta"]["node_count"] == 6


def _compact_range_viz_graph():
    from excel_grapher.grapher import (
        Compare,
        DependencyGraph,
        GuardCellRef,
        Literal,
        Node,
    )

    graph = DependencyGraph()
    graph.add_node(
        Node(
            sheet="Out",
            column="A",
            row=1,
            formula="=IF(In!B1=1,SUM(Data!A1:A5),0)",
            normalized_formula="=IF(In!B1=1,SUM(Data!A1:A5),0)",
            value=15,
            is_leaf=False,
            metadata={},
        )
    )
    graph.add_node(
        Node(
            sheet="In",
            column="B",
            row=1,
            formula=None,
            normalized_formula=None,
            value=1,
            is_leaf=True,
            metadata={},
        )
    )
    for row in range(1, 6):
        graph.add_node(
            Node(
                sheet="Data",
                column="A",
                row=row,
                formula=None,
                normalized_formula=None,
                value=row,
                is_leaf=True,
                metadata={},
            )
        )
    guard = Compare(GuardCellRef("In!B1"), "=", Literal(1))
    graph.add_edge("Out!A1", "In!B1", guard=guard)
    graph.add_range_edge("Out!A1", "Data!A1:A5", guard=guard)
    return graph


def _forbid_get_dependencies(monkeypatch: pytest.MonkeyPatch, graph) -> None:
    def _fail(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("get_dependencies must not be called")

    monkeypatch.setattr(graph, "get_dependencies", _fail)


def test_graph_topology_metrics_uses_sheet_graph_without_expanding_ranges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    graph = _compact_range_viz_graph()
    _forbid_get_dependencies(monkeypatch, graph)

    metrics = graph_topology_metrics(graph)

    assert metrics["node_count"] == 7
    assert metrics["edge_count"] == 6
    assert metrics["stored_edge_count"] == 2
    assert metrics["range_edge_count"] == 1
    assert metrics["sheets"]["Data"] == {"node_count": 5, "edge_count": 5}
    assert metrics["sheets"]["In"] == {"node_count": 1, "edge_count": 1}
    assert metrics["sheets"]["Out"] == {"node_count": 1, "edge_count": 0}


def test_build_cytoscape_structure_payload_emits_compact_range_nodes_and_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    graph = _compact_range_viz_graph()
    _forbid_get_dependencies(monkeypatch, graph)

    payload = build_cytoscape_structure_payload(graph)

    nodes = payload["elements"]["nodes"]
    edges = payload["elements"]["edges"]
    range_nodes = [node for node in nodes if node["data"]["type"] == "range"]
    assert len(range_nodes) == 1
    assert range_nodes[0]["data"]["range_key"] == "Data!A1:A5"
    assert range_nodes[0]["data"]["sheet"] == "Data"
    assert range_nodes[0]["data"]["member_count"] == 5

    assert len(edges) == 2
    by_source = {edge["data"]["source"]: edge["data"] for edge in edges}
    assert by_source["In!B1"]["target"] == "Out!A1"
    assert by_source["In!B1"]["guarded"] is True
    range_node_id = range_nodes[0]["data"]["id"]
    assert by_source[range_node_id]["target"] == "Out!A1"
    assert by_source[range_node_id]["guarded"] is True


def test_write_dependency_graph_site_structure_only_skips_dot_expansion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.dependency_graph_viz as viz_mod

    graph = _compact_range_viz_graph()
    _forbid_get_dependencies(monkeypatch, graph)

    def _forbid_full_dot(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("build_dot_with_clusters must not run when layout skipped")

    monkeypatch.setattr(viz_mod, "build_dot_with_clusters", _forbid_full_dot)
    monkeypatch.setenv("GRAPHVIZ_LAYOUT", "never")

    output_dir = tmp_path / "graph-site"
    meta = write_dependency_graph_site(graph, output_dir)

    assert meta["layout_mode"] == "structure_only"
    dot_text = (output_dir / "dependencies.dot").read_text(encoding="utf-8")
    assert "digraph sheet_dependencies" in dot_text

    payload = json.loads(
        (output_dir / "dependency-graph.json").read_text(encoding="utf-8")
    )
    assert payload["meta"]["layout"] == "structure_only"
    assert any(node["data"]["type"] == "range" for node in payload["elements"]["nodes"])
    topology = json.loads(
        (output_dir / "graph-topology.json").read_text(encoding="utf-8")
    )
    assert topology["layout_mode"] == "structure_only"
    assert topology["stored_edge_count"] == 2
    assert topology["range_edge_count"] == 1


def test_write_dependency_graph_site_sheet_quotient_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.dependency_graph_viz as viz_mod

    graph = _compact_range_viz_graph()
    _forbid_get_dependencies(monkeypatch, graph)

    def _forbid_full_dot(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("build_dot_with_clusters must not run when layout skipped")

    monkeypatch.setattr(viz_mod, "build_dot_with_clusters", _forbid_full_dot)
    monkeypatch.setenv("GRAPHVIZ_LAYOUT", "never")
    monkeypatch.setenv("CYTOSCAPE_NODE_LIMIT", "3")

    output_dir = tmp_path / "graph-site"
    meta = write_dependency_graph_site(graph, output_dir)

    assert meta["layout_mode"] == "sheet_quotient"
    dot_text = (output_dir / "dependencies.dot").read_text(encoding="utf-8")
    assert "digraph sheet_dependencies" in dot_text

    payload = json.loads(
        (output_dir / "dependency-graph.json").read_text(encoding="utf-8")
    )
    assert payload["meta"]["layout"] == "sheet_quotient"
    sheet_nodes = [
        node for node in payload["elements"]["nodes"] if node["data"]["type"] == "sheet"
    ]
    assert {node["data"]["id"] for node in sheet_nodes} == {"Data", "In", "Out"}
    assert len(payload["elements"]["edges"]) == 2

    html = (output_dir / "index.html").read_text(encoding="utf-8")
    assert "sheet quotient" in html.lower()

    topology = json.loads(
        (output_dir / "graph-topology.json").read_text(encoding="utf-8")
    )
    assert topology["layout_mode"] == "sheet_quotient"
    assert topology["graphviz_layout_enabled"] is False
    assert topology["stored_edge_count"] == 2
    assert topology["range_edge_count"] == 1
