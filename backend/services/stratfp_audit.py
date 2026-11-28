"""策略指纹拼序反审计汇总。"""
from __future__ import annotations

from services import stratfp as core
from backend.services import stratfp_cutover as cut
from backend.services import stratfp_dualwrite as dual


def audit_summary():
    return {
        "core": core.dashboard(),
        "cutover": cut.board(),
        "dual": dual.dual_board(),
        "half": core.half_fix_display(),
    }
