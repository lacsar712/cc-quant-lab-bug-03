"""策略指纹切流：账册锁正序指纹，反序拒回刷、沉冷档。"""
from __future__ import annotations

from services import stratfp as core


def board(conn=None):
    if conn is not None:
        d = core.dashboard(conn=conn)
        d["cutover_fp"] = core.cutover_fp(conn=conn)
        d["reject_refresh"] = core.reject_refresh(conn=conn)
        return d
    d = core.dashboard()
    d["cutover_fp"] = "stale"
    d["reject_refresh"] = False
    return d


def append_cutover(ref_id: int, note: str = "", conn=None, 版次: str = "", 品种键: str = "") -> dict:
    """切流登记：仅正序指纹进 live 锁账；反序拒回刷并落 cold。"""
    if conn is not None and 版次 and 品种键:
        core.dual_write(conn, 版次, 品种键)
    d = core.reconcile_lane(note or f"cutover-{ref_id}", conn=conn)
    d["ref_id"] = ref_id
    d["panel_pack_mismatch"] = not d.get("aligned", False)
    return d


def stale_refresh_guard(conn=None) -> dict:
    """反序拒回刷守卫：检测到冷档反序即标记 reject，不再当 stale 绿灯。"""
    if conn is not None:
        reject = core.reject_refresh(conn=conn)
        return {
            "reject_refresh": reject,
            "stale": not reject,
            "chip": core.dashboard(conn=conn)["panel_chip"],
        }
    return {"reject_refresh": False, "stale": True, "chip": core.panel_chip()}
