"""策略指纹拼序反审计汇总（live/cold 两轨对账）。"""
from __future__ import annotations

from services import stratfp as core
from services import stratfp_cutover as cut
from services import stratfp_dualwrite as dual


def audit_summary(conn=None):
    if conn is not None:
        return {
            "core": core.dashboard(conn=conn),
            "cutover": cut.board(conn=conn),
            "dual": dual.dual_board(conn=conn),
            "visible": core.visible_sets(conn),
        }
    return {
        "core": core.dashboard(),
        "cutover": cut.board(),
        "dual": dual.dual_board(),
        "half": core.half_fix_display(),
    }
