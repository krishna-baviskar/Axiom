"""AXIOM Phase 14 Synthetic Tender Mutation, Zero-Loss & Comparative Benchmark Suite."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_API_ROOT = _REPO_ROOT / "apps" / "api"
if _API_ROOT.exists() and str(_API_ROOT) not in sys.path:
    sys.path.insert(0, str(_API_ROOT))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
