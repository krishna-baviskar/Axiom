"""Safe allowlisted frontend navigation & filter UI action tools."""

from __future__ import annotations

from typing import Any

from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime


def _nav_result(tool_name: str, action: CopilotUIAction, summary: str) -> CopilotToolResult:
    return CopilotToolResult(
        tool_name=tool_name,
        family="navigation",
        summary=summary,
        data=action.model_dump(mode="json"),
        actions=[action],
        fact_kind="extracted_fact",
        record_count=1,
    )


def _tool_open_pump_details(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    pid = str(args.get("pump_id") or runtime.context.page_context.selected_pump_id or "").strip()
    if not tid or not pid:
        return CopilotToolResult(tool_name="open_pump_details", family="navigation", success=False, summary="Missing tender or pump ID.", error="missing_ids")
    return _nav_result(
        "open_pump_details",
        CopilotUIAction(action_id=f"nav-pump-{pid[:8]}", label="View Pump Details", action_type="navigate", target_route=f"/tenders/{tid}/pumps/{pid}"),
        f"Prepared navigation to pump detail {pid[:8]}.",
    )


def _tool_open_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    doc_id = str(args.get("document_id") or runtime.context.page_context.selected_document_id or "").strip()
    page = args.get("page_number") or runtime.context.page_context.current_pdf_page
    if not tid:
        return CopilotToolResult(tool_name="open_evidence", family="navigation", success=False, summary="No tender selected.", error="missing_tender_id")
    q = f"?doc={doc_id}" if doc_id else ""
    if page:
        q += f"{'&' if q else '?'}page={int(page)}"
    return _nav_result(
        "open_evidence",
        CopilotUIAction(action_id="nav-evidence", label="Open Evidence Explorer", action_type="navigate", target_route=f"/tenders/{tid}/evidence{q}"),
        "Prepared navigation to Evidence Explorer.",
    )


def _tool_open_document_page(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_open_evidence(runtime, args)


def _tool_open_compliance_condition(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    if not tid:
        return CopilotToolResult(tool_name="open_compliance_condition", family="navigation", success=False, summary="No tender selected.", error="missing_tender_id")
    return _nav_result(
        "open_compliance_condition",
        CopilotUIAction(action_id="nav-compliance", label="View Commercial Condition", action_type="navigate", target_route=f"/tenders/{tid}/compliance"),
        "Prepared navigation to Compliance Center.",
    )


def _tool_open_engineering_finding(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    if not tid:
        return CopilotToolResult(tool_name="open_engineering_finding", family="navigation", success=False, summary="No tender selected.", error="missing_tender_id")
    return _nav_result(
        "open_engineering_finding",
        CopilotUIAction(action_id="nav-engineering", label="Inspect Engineering Issue", action_type="navigate", target_route=f"/tenders/{tid}/engineering"),
        "Prepared navigation to Engineering Laboratory.",
    )


def _tool_open_revision(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    if not tid:
        return CopilotToolResult(tool_name="open_revision", family="navigation", success=False, summary="No tender selected.", error="missing_tender_id")
    return _nav_result(
        "open_revision",
        CopilotUIAction(action_id="nav-revisions", label="Compare Revisions", action_type="navigate", target_route=f"/tenders/{tid}/revisions"),
        "Prepared navigation to Tender Time Machine.",
    )


def _tool_open_zero_loss_fragment(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    if not tid:
        return CopilotToolResult(tool_name="open_zero_loss_fragment", family="navigation", success=False, summary="No tender selected.", error="missing_tender_id")
    return _nav_result(
        "open_zero_loss_fragment",
        CopilotUIAction(action_id="nav-zeroloss", label="Show Residual Fragment", action_type="navigate", target_route=f"/tenders/{tid}/zero-loss"),
        "Prepared navigation to Zero-Loss Auditor.",
    )


def _tool_apply_supported_dashboard_filter(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = runtime.tender_id
    filter_key = str(args.get("filter_key") or "lifecycle").strip()
    filter_val = str(args.get("filter_value") or "new_equipment").strip()
    target = f"/tenders/{tid}/pumps?{filter_key}={filter_val}" if tid else f"/tenders?{filter_key}={filter_val}"
    return _nav_result(
        "apply_supported_dashboard_filter",
        CopilotUIAction(
            action_id=f"filter-{filter_key}-{filter_val}",
            label=f"Apply Filter ({filter_key}: {filter_val})",
            action_type="apply_filter",
            target_route=target,
            params={filter_key: filter_val},
        ),
        f"Prepared safe UI filter {filter_key}={filter_val}.",
    )


def register_navigation_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("open_pump_details", "Generate navigation action to open a pump datasheet view.", {"type": "object", "properties": {"pump_id": {"type": "string"}}}, _tool_open_pump_details),
        ("open_evidence", "Generate navigation action to open Evidence Explorer.", {"type": "object", "properties": {"document_id": {"type": "string"}, "page_number": {"type": "integer"}}}, _tool_open_evidence),
        ("open_document_page", "Generate navigation action to jump to a document page.", {"type": "object", "properties": {"document_id": {"type": "string"}, "page_number": {"type": "integer"}}}, _tool_open_document_page),
        ("open_compliance_condition", "Generate navigation action to Compliance Center.", empty_obj, _tool_open_compliance_condition),
        ("open_engineering_finding", "Generate navigation action to Engineering Laboratory.", empty_obj, _tool_open_engineering_finding),
        ("open_revision", "Generate navigation action to Tender Time Machine revisions.", empty_obj, _tool_open_revision),
        ("open_zero_loss_fragment", "Generate navigation action to Zero-Loss Auditor.", empty_obj, _tool_open_zero_loss_fragment),
        ("apply_supported_dashboard_filter", "Generate safe filter state action.", {"type": "object", "properties": {"filter_key": {"type": "string"}, "filter_value": {"type": "string"}}}, _tool_apply_supported_dashboard_filter),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="navigation",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="navigation",
                estimated_cost="free_deterministic",
            ),
            fn,
        )
