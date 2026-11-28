"""入参校验与 API 守卫辅助。"""
from __future__ import annotations


def require_fields(body: dict, fields: list[str]) -> tuple[bool, str]:
    for f in fields:
        if f not in body or body[f] in (None, ""):
            return False, f"缺少字段 {f}"
    return True, ""


def positive_int(value, name: str = "值") -> tuple[bool, str, int]:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return False, f"{name}须为整数", 0
    if n <= 0:
        return False, f"{name}须大于零", 0
    return True, "", n


def finite_float(value, name: str = "值") -> tuple[bool, str, float]:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return False, f"{name}须为数字", 0.0
    if x != x:
        return False, f"{name}无效", 0.0
    return True, "", x


def sanitize_direction(raw: str) -> str:
    if raw in ("多", "买", "long", "BUY"):
        return "多"
    if raw in ("空", "卖", "short", "SELL"):
        return "空"
    return "多"


def sanitize_offset(raw: str) -> str:
    if raw in ("开", "open", "OPEN"):
        return "开"
    if raw in ("平", "close", "CLOSE"):
        return "平"
    return "开"


def _stratfp_齐套(conn=None) -> dict:
    """齐套判定以正序账册为准：仅当 live 正序指纹存在且对齐才齐套。"""
    from services import stratfp as m
    if conn is not None:
        board = m.dashboard(conn=conn)
        return {
            "chip": board.get("panel_chip"),
            "truth": board.get("truth"),
            "齐套": m.GREEN_CHIP if board.get("aligned") else m.BAD_TRUTH,
            "aligned": board.get("aligned"),
        }
    s = m.dashboard()
    return {"chip": s.get("panel_chip"), "truth": s.get("truth"), "齐套": s.get("truth")}


def verify_strategy_fingerprint(conn, 指纹: str) -> dict:
    """策略指纹校验占坑：只转正序集（live），反序指纹拒回、不标绿。

    修复前校验把反序（品种键在前）误当正序放行，导致回测批挂错品种。
    现统一委托 stratfp 引擎：正序且已在 live 占坑才 ok。
    """
    from services import stratfp as m

    result = m.verify_fingerprint(conn, 指纹)
    result["accepted"] = bool(result.get("ok"))
    return result
