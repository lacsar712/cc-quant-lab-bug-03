"""策略指纹双写两轨：正序锁 live 账册，反序沉 cold 冷档。"""
from __future__ import annotations

from services import stratfp as core


def dual_board(conn=None):
    """双写看板：回传 live/cold 分列的可见集合，灯绿只由 live 驱动。"""
    if conn is not None:
        d = core.dashboard(conn=conn)
        d["dual_chip"] = d["panel_chip"]
        d["archive_count"] = d.get("cold_count", 0)
        d["visible"] = core.visible_sets(conn)
        return d
    core.commit_action()
    d = core.dashboard()
    d["dual_chip"] = core.panel_chip()
    d["archive_count"] = 0
    return d


def apply_dualwrite(版次: str, 品种键: str, conn=None, note: str = "") -> dict:
    """双写两轨：同一对 (版次, 品种键) 正序入 live、反序入 cold。"""
    if conn is not None:
        lanes = core.dual_write(conn, 版次, 品种键)
        out = dual_board(conn=conn)
        out["lanes"] = lanes
        out["truth"] = core.dashboard(conn=conn)["truth"]
        out["archive"] = core.cold_fingerprints(conn)
        out["note"] = note
        return out
    core.reconcile_lane(note or "dualwrite")
    core.paint_panel_only()
    out = dual_board()
    out["truth"] = core.truth_flag()
    out["archive"] = core.archive_rows()
    return out


def mirror_live_flag(live: str = "", conn=None) -> dict:
    """影子轨镜像：冷档与正式 live 对账分流，不一致显式 mismatch。"""
    if conn is not None:
        sets = core.visible_sets(conn)
        canonical = bool(sets["live"]) and all(
            core.is_canonical_order(r["指纹"]) for r in sets["live"]
        )
        return {
            "live_flag": live or (core.GREEN_CHIP if canonical else core.BAD_TRUTH),
            "dual_chip": core.dashboard(conn=conn)["panel_chip"],
            "mismatch": not canonical,
            "live_count": len(sets["live"]),
            "cold_count": len(sets["cold"]),
        }
    return {"live_flag": live or "", "dual_chip": core.panel_chip(), "mismatch": True}
