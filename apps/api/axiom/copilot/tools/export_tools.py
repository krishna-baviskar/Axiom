"""Filtered export preparation & comparison report tools reusing axiom.exports."""

from __future__ import annotations

from typing import Any

from axiom.api.routes.tenders import _build_live_compliance_payload, list_prebid_clarifications
from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import query_pump_quantity_summary
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.exports import build_structured_json_export_dict


def _tool_prepare_filtered_json_export(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="prepare_filtered_json_export", family="export", success=False, summary="No tender selected.", error="missing_tender_id")
    payload = build_structured_json_export_dict(runtime.db, tender_id=runtime.tender_id)
    return CopilotToolResult(
        tool_name="prepare_filtered_json_export",
        family="export",
        summary=f"Prepared schema-validated JSON export preview (`{payload.get('schema_version', 'axiom-export-v2')}`).",
        data={
            "schema_version": payload.get("schema_version"),
            "requested_pumps_count": len(payload.get("requested_pumps") or []),
            "effective_requirements_count": len(payload.get("effective_technical_requirements") or []),
            "commercial_conditions_count": len(payload.get("commercial_conditions") or []),
        },
        fact_kind="effective_requirement",
        record_count=len(payload.get("requested_pumps") or []),
        actions=[
            CopilotUIAction(
                action_id="download-json-v2",
                label="Download JSON Export",
                action_type="download",
                target_route=f"/tenders/{runtime.tender_id}/export",
                requires_confirmation=True,
                confirmation_prompt="Open Export Center to download the audited JSON v2 export package?",
            )
        ],
    )


def _tool_prepare_filtered_excel_export(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="prepare_filtered_excel_export", family="export", success=False, summary="No tender selected.", error="missing_tender_id")
    return CopilotToolResult(
        tool_name="prepare_filtered_excel_export",
        family="export",
        summary="Ready to generate the 10-worksheet formula-safe Sales Engineer Excel workbook.",
        data={"export_format": "xlsx", "tender_id": runtime.tender_id},
        fact_kind="effective_requirement",
        record_count=1,
        actions=[
            CopilotUIAction(
                action_id="open-excel-export",
                label="Open Export Center (Excel)",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/export",
                requires_confirmation=True,
                confirmation_prompt="Navigate to Export Center to generate and download the Excel workbook?",
            )
        ],
    )


def _tool_prepare_clarification_report(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="prepare_clarification_report", family="export", success=False, summary="No tender selected.", error="missing_tender_id")
    clrs = list_prebid_clarifications(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="prepare_clarification_report",
        family="export",
        summary=f"Prepared {len(clrs.items)} pre-bid clarification question(s) ({clrs.open_count} open).",
        data={"open_count": clrs.open_count, "items": [c.model_dump(mode="json") for c in clrs.items[:15]]},
        fact_kind="unresolved",
        record_count=len(clrs.items),
        actions=[
            CopilotUIAction(
                action_id="open-clarifications",
                label="Open Clarification Center",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/clarifications",
            )
        ],
    )


def _tool_prepare_compliance_checklist(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="prepare_compliance_checklist", family="export", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = _build_live_compliance_payload(runtime.db, runtime.tender_id)
    return CopilotToolResult(
        tool_name="prepare_compliance_checklist",
        family="export",
        summary=f"Prepared compliance checklist with {len(rep.checklist.get('items', []))} item(s) ({rep.overall_eligibility_status}).",
        data={"overall_status": rep.overall_eligibility_status, "checklist": rep.checklist, "deadlines": rep.deadlines},
        fact_kind="effective_requirement",
        record_count=len(rep.checklist.get("items", [])),
    )


def _tool_prepare_pump_comparison_report(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="prepare_pump_comparison_report", family="export", success=False, summary="No tender selected.", error="missing_tender_id")
    summary = query_pump_quantity_summary(runtime.db, tender_id=runtime.tender_id)
    return CopilotToolResult(
        tool_name="prepare_pump_comparison_report",
        family="export",
        summary=f"Prepared pump comparison across {summary['requested_tag_count']} requested pump tag(s).",
        data={k: v for k, v in summary.items() if k != "citations"},
        citations=summary["citations"],
        fact_kind="effective_requirement",
        record_count=summary["requested_tag_count"],
    )


def register_export_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("prepare_filtered_json_export", "Prepare schema-validated axiom-export-v2 JSON summary.", empty_obj, _tool_prepare_filtered_json_export, True),
        ("prepare_filtered_excel_export", "Prepare multi-sheet Excel export action.", empty_obj, _tool_prepare_filtered_excel_export, True),
        ("prepare_clarification_report", "Prepare structured pre-bid clarification questions with evidence.", empty_obj, _tool_prepare_clarification_report, False),
        ("prepare_compliance_checklist", "Prepare bidder eligibility and document checklist summary.", empty_obj, _tool_prepare_compliance_checklist, False),
        ("prepare_pump_comparison_report", "Prepare consolidated requested pump comparison summary.", empty_obj, _tool_prepare_pump_comparison_report, False),
    ]
    for name, desc, schema, fn, confirm in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="export",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="export_io",
                requires_confirmation=confirm,
            ),
            fn,
        )
