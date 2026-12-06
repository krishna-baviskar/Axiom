"""Compatibility wrapper delegating exclusively to canonical report_export module."""

from axiom.exports.report_export import build_tender_pdf_bytes, build_tender_printable_html

__all__ = ["build_tender_pdf_bytes", "build_tender_printable_html"]
