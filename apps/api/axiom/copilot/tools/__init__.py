"""Master registry builder wiring all 13 AXIOM Copilot tool families."""

from __future__ import annotations

from axiom.copilot.tool_registry import CopilotToolRegistry
from axiom.copilot.tools.benchmark_tools import register_benchmark_tools
from axiom.copilot.tools.compliance_tools import register_compliance_tools
from axiom.copilot.tools.document_tools import register_document_tools
from axiom.copilot.tools.engineering_tools import register_engineering_tools
from axiom.copilot.tools.evidence_tools import register_evidence_tools
from axiom.copilot.tools.export_tools import register_export_tools
from axiom.copilot.tools.graph_tools import register_graph_tools
from axiom.copilot.tools.navigation_tools import register_navigation_tools
from axiom.copilot.tools.performance_tools import register_performance_tools
from axiom.copilot.tools.pump_tools import register_pump_tools
from axiom.copilot.tools.revision_tools import register_revision_tools
from axiom.copilot.tools.tender_tools import register_tender_tools
from axiom.copilot.tools.zero_loss_tools import register_zero_loss_tools


def build_default_tool_registry() -> CopilotToolRegistry:
    registry = CopilotToolRegistry()
    register_tender_tools(registry)
    register_pump_tools(registry)
    register_document_tools(registry)
    register_evidence_tools(registry)
    register_compliance_tools(registry)
    register_engineering_tools(registry)
    register_revision_tools(registry)
    register_zero_loss_tools(registry)
    register_graph_tools(registry)
    register_performance_tools(registry)
    register_benchmark_tools(registry)
    register_export_tools(registry)
    register_navigation_tools(registry)
    return registry
