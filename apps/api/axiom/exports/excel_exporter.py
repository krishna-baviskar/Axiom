"""Compatibility wrapper delegating exclusively to canonical excel_export module."""

from axiom.exports.excel_export import build_tender_excel_bytes, safe_excel_cell

__all__ = ["build_tender_excel_bytes", "safe_excel_cell"]
