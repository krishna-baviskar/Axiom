"""Knowledge graph neighbor, dependency & cross-document trace tools."""

from __future__ import annotations

from typing import Any

from axiom.api.routes.tender_workspace import get_graph_summary
from axiom.api.routes.tenders import get_graph_neighborhood
from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime


def _tool_get_entity_neighbors(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_entity_neighbors", family="graph", success=False, summary="No tender selected.", error="missing_tender_id")
    node_id = str(args.get("node_id") or runtime.context.page_context.selected_pump_id or runtime.context.page_context.selected_requirement_id or "").strip()
    if not node_id:
        summary = get_graph_summary(runtime.tender_id, db=runtime.db)
        return CopilotToolResult(
            tool_name="get_entity_neighbors",
            family="graph",
            summary=f"Knowledge graph has {summary.total_nodes} node(s) and {summary.total_edges} edge(s).",
            data=summary.model_dump(mode="json"),
            fact_kind="extracted_fact",
            record_count=summary.total_nodes,
        )
    hood = get_graph_neighborhood(runtime.tender_id, node_id=node_id, depth=min(max(int(args.get("depth") or 2), 1), 3), db=runtime.db)
    return CopilotToolResult(
        tool_name="get_entity_neighbors",
        family="graph",
        summary=f"Graph neighborhood around {node_id[:8]}: {len(hood.nodes)} nodes, {len(hood.edges)} edges.",
        data=hood.model_dump(mode="json"),
        fact_kind="extracted_fact",
        record_count=len(hood.nodes),
        actions=[
            CopilotUIAction(
                action_id="open-graph",
                label="Open Knowledge Graph",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/graph",
            )
        ],
    )


def _tool_find_requirement_relationships(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_entity_neighbors(runtime, {"node_id": args.get("requirement_id") or runtime.context.page_context.selected_requirement_id})


def _tool_trace_cross_document_reference(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_entity_neighbors(runtime, {"node_id": args.get("document_id") or runtime.context.page_context.selected_document_id})


def _tool_explain_requirement_dependencies(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_entity_neighbors(runtime, args)


def _tool_get_affected_dependency_nodes(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_entity_neighbors(runtime, args)


def register_graph_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("get_entity_neighbors", "Inspect knowledge graph neighborhood around a pump, document, or requirement.", {"type": "object", "properties": {"node_id": {"type": "string"}, "depth": {"type": "integer"}}}, _tool_get_entity_neighbors),
        ("find_requirement_relationships", "Find graph edges linking a requirement to documents, findings, and pumps.", {"type": "object", "properties": {"requirement_id": {"type": "string"}}}, _tool_find_requirement_relationships),
        ("trace_cross_document_reference", "Trace cross-document relationships originating from a document.", {"type": "object", "properties": {"document_id": {"type": "string"}}}, _tool_trace_cross_document_reference),
        ("explain_requirement_dependencies", "Explain upstream and downstream graph dependencies for an item.", {"type": "object", "properties": {"node_id": {"type": "string"}}}, _tool_explain_requirement_dependencies),
        ("get_affected_dependency_nodes", "List graph nodes connected to a changed or conflicting requirement.", {"type": "object", "properties": {"node_id": {"type": "string"}}}, _tool_get_affected_dependency_nodes),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="graph",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
