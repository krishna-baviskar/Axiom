"""Formats ContextUnits into provenance-tagged untrusted blocks for AI escalation."""

from __future__ import annotations

from axiom.intelligence.chunk_builder import ContextUnit
from axiom.intelligence.prompt_registry import wrap_untrusted_context


def format_context_unit_for_prompt(unit: ContextUnit) -> str:
    """Serialize fragments with explicit fragment IDs and structural context."""
    lines = [
        f"DOCUMENT: {unit.document_filename} | ROLE: {unit.document_role.value} | "
        f"AUTHORITY_RANK: {unit.authority_rank} | SECTION: {unit.section_label}"
    ]
    for frag in unit.fragments:
        loc_bits = [f"FRAG:{frag.fragment_id}", f"page={frag.page_number}"]
        if frag.sheet_name:
            loc_bits.append(f"sheet={frag.sheet_name}")
        if frag.cell_range:
            loc_bits.append(f"cells={frag.cell_range.a1_notation}")
        if frag.clause_ref:
            loc_bits.append(f"clause={frag.clause_ref}")
        if frag.associated_table_headers:
            loc_bits.append(f"headers={'; '.join(frag.associated_table_headers[:6])}")
        lines.append(f"[{' | '.join(loc_bits)}]\n{frag.original_text}")

    if unit.referenced_context_texts:
        lines.append("REFERENCED CONTEXT:\n" + "\n".join(unit.referenced_context_texts))

    return wrap_untrusted_context("\n\n".join(lines))
