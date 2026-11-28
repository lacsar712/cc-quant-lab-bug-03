"""策略指纹引擎（quant-bug-03：指纹拼序反修复）。

修复前：指纹模板把「版次」与「品种键」拼序写反，反序指纹仍被校验放行，
回测批据此挂错品种，而面板灯靠 flag 强刷成“指纹已亮”（假绿）。

修复（账册分流 / 双写两轨）：
- 模板固定键序：版次 -> 品种键；正序指纹写 live 正序账册（锁正序、驱动绿灯）。
- 反序指纹不回刷正序，双写沉 cold 冷档（影子），永不驱动绿灯。
- 校验只转正序集（live），反序一律拒、不标绿。
- 账册带 version 做乐观并发（CAS），双改编并发互盖抛 FingerprintConflict。
"""
from __future__ import annotations

from app.db import get_db

_SLUG = "stratfp"
# 骨签：本缺陷与修复的唯一追溯标识。
BUG_TAG = "quant-bug-03-指纹拼序反"
GREEN_CHIP = "指纹已亮"
BAD_TRUTH = "拼序颠倒"
_OK = GREEN_CHIP
_BAD = BAD_TRUTH

LIVE_LANE = "live"
COLD_LANE = "cold"

# 指纹模板固定键序：版次在前、品种键在后（反序即缺陷，只能沉冷档）。
CANONICAL_KEY_ORDER = ("版次", "品种键")
_TABLE = "指纹账册"


class FingerprintConflict(RuntimeError):
    """乐观并发冲突：base_version 已过期，改写被拒，防止并发互盖。"""


# --------------------------------------------------------------------------
# 纯函数：拼序 / 解析 / 序向判定（不触库，便于单测）
# --------------------------------------------------------------------------
def pack_canonical(版次, 品种键) -> str:
    return f"版次={版次}|品种键={品种键}"


def pack_reversed(版次, 品种键) -> str:
    return f"品种键={品种键}|版次={版次}"


# 模板固定键序的对外拼接口。
def pack_fingerprint(版次, 品种键) -> str:
    return pack_canonical(版次, 品种键)


def parse_fingerprint(指纹: str) -> dict:
    out: dict[str, str] = {}
    for seg in str(指纹).split("|"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            out[k.strip()] = v
    return out


def is_canonical_order(指纹: str) -> bool:
    """正序：版次段位于品种键段之前。反序返回 False。"""
    s = str(指纹)
    i_rev = s.find("版次=")
    i_sym = s.find("品种键=")
    if i_rev < 0 or i_sym < 0:
        return False
    return i_rev < i_sym


def lane_of_fingerprint(指纹: str) -> str:
    return LIVE_LANE if is_canonical_order(指纹) else COLD_LANE


# --------------------------------------------------------------------------
# 账册存储：live 正序账册 / cold 反序冷档，双写两轨分流
# --------------------------------------------------------------------------
def _boot(conn) -> None:
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS {_TABLE}(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            指纹 TEXT NOT NULL,
            版次 TEXT NOT NULL,
            品种键 TEXT NOT NULL,
            车道 TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            更新时间 TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(指纹, 车道)
        )"""
    )
    # 旧半修面板仍使用的键值表（保留兼容）。
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 规则键值(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _kv_get(conn, k, default=""):
    _boot(conn)
    r = conn.execute("SELECT 值 FROM 规则键值 WHERE 键=?", (k,)).fetchone()
    return r[0] if r else default


def _kv_set(conn, k, v):
    _boot(conn)
    conn.execute(
        "INSERT INTO 规则键值(键,值) VALUES (?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (k, v),
    )


def _row_to_dict(r) -> dict:
    return {
        "指纹": r["指纹"],
        "版次": r["版次"],
        "品种键": r["品种键"],
        "车道": r["车道"],
        "lane": r["车道"],
        "version": r["version"],
    }


def register_fingerprint(conn, 指纹: str, lane: str | None = None) -> dict:
    """双写分流入口：按指纹串自身键序自动定车道。

    正序（版次在前）-> live 正序账册；反序（品种键在前）-> cold 冷档
    （影子，不回刷正序）。显式 lane 只允许与该指纹序向一致，
    防止反序强占正序轨。
    """
    _boot(conn)
    parsed = parse_fingerprint(指纹)
    版次 = parsed.get("版次", "")
    品种键 = parsed.get("品种键", "")
    order_lane = lane_of_fingerprint(指纹)
    target_lane = lane or order_lane

    if target_lane == LIVE_LANE and not is_canonical_order(指纹):
        raise ValueError("正序账册只接受 版次->品种键 正序指纹")
    if target_lane == COLD_LANE and is_canonical_order(指纹):
        raise ValueError("冷档只接受 品种键->版次 反序指纹")
    if target_lane not in (LIVE_LANE, COLD_LANE):
        raise ValueError(f"未知车道 {target_lane!r}")

    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute(
            f"SELECT id, version FROM {_TABLE} WHERE 指纹=? AND 车道=?",
            (指纹, target_lane),
        ).fetchone()
        if existing is None:
            cur = conn.execute(
                f"""INSERT INTO {_TABLE} (指纹, 版次, 品种键, 车道, version)
                    VALUES (?,?,?,?,1)""",
                (指纹, 版次, 品种键, target_lane),
            )
            row_id = cur.lastrowid
            version = 1
        else:
            row_id = existing["id"]
            version = existing["version"] + 1
            conn.execute(
                f"""UPDATE {_TABLE}
                    SET 版次=?, 品种键=?, version=?, 更新时间=datetime('now')
                    WHERE id=?""",
                (版次, 品种键, version, row_id),
            )
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")

    row = conn.execute(f"SELECT * FROM {_TABLE} WHERE id=?", (row_id,)).fetchone()
    return _row_to_dict(row)


def dual_write(conn, 版次, 品种键) -> dict:
    """双写两轨：正序锁 live 账册，同对反序指纹沉 cold 冷档。"""
    live_row = register_fingerprint(conn, pack_canonical(版次, 品种键))
    cold_row = register_fingerprint(conn, pack_reversed(版次, 品种键))
    return {"live": live_row, "cold": cold_row}


def replace_fingerprint(
    conn, 旧指纹: str, 新版次, 新品种键, base_version: int
) -> dict:
    """乐观并发（CAS）改写：base_version 过期即抛 FingerprintConflict，不互盖。"""
    _boot(conn)
    lane = lane_of_fingerprint(旧指纹)
    新指纹 = (
        pack_canonical(新版次, 新品种键)
        if lane == LIVE_LANE
        else pack_reversed(新版次, 新品种键)
    )

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            f"SELECT id, version FROM {_TABLE} WHERE 指纹=? AND 车道=?",
            (旧指纹, lane),
        ).fetchone()
        if row is None:
            raise FingerprintConflict("指纹账册无此记录，改写被拒")
        if int(row["version"]) != int(base_version):
            raise FingerprintConflict(
                f"版本冲突：期望 {base_version}，账册为 {row['version']}"
            )
        new_version = int(row["version"]) + 1
        conn.execute(
            f"""UPDATE {_TABLE}
                SET 指纹=?, 版次=?, 品种键=?, version=?, 更新时间=datetime('now')
                WHERE id=?""",
            (新指纹, str(新版次), str(新品种键), new_version, row["id"]),
        )
    except FingerprintConflict:
        conn.execute("ROLLBACK")
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")

    updated = conn.execute(
        f"SELECT * FROM {_TABLE} WHERE 指纹=? AND 车道=?", (新指纹, lane)
    ).fetchone()
    return _row_to_dict(updated)


def _list_lane(conn, lane: str) -> list[dict]:
    _boot(conn)
    cur = conn.execute(
        f"SELECT * FROM {_TABLE} WHERE 车道=? ORDER BY id", (lane,)
    )
    return [_row_to_dict(r) for r in cur.fetchall()]


def live_fingerprints(conn) -> list[dict]:
    return _list_lane(conn, LIVE_LANE)


def cold_fingerprints(conn) -> list[dict]:
    return _list_lane(conn, COLD_LANE)


def visible_sets(conn) -> dict:
    """回写后可见集合分列：live/cold 两册，灯绿与实列不同轨。"""
    return {
        "live": live_fingerprints(conn),
        "cold": cold_fingerprints(conn),
    }


def verify_fingerprint(conn, 指纹: str) -> dict:
    """占坑校验只转正序集：live 且正序才放行；反序（cold）拒、不标绿。"""
    canonical = is_canonical_order(指纹)
    lane = lane_of_fingerprint(指纹)
    if not canonical:
        return {
            "ok": False,
            "canonical": False,
            "lane": COLD_LANE,
            "reason": "拼序颠倒：版次须在品种键之前",
        }
    hit = conn.execute(
        f"SELECT id FROM {_TABLE} WHERE 指纹=? AND 车道=?",
        (指纹, LIVE_LANE),
    ).fetchone()
    if hit is None:
        return {
            "ok": False,
            "canonical": True,
            "lane": LIVE_LANE,
            "reason": "正序指纹未占坑（live 账册无记录）",
        }
    return {"ok": True, "canonical": True, "lane": LIVE_LANE}


def attribute_batch(conn, 指纹: str) -> dict:
    """批归属：仅正序且已在 live 占坑的指纹能把批挂到其声明品种。"""
    check = verify_fingerprint(conn, 指纹)
    if not check["ok"]:
        return {"ok": False, "lane": check["lane"], "reason": check.get("reason")}
    parsed = parse_fingerprint(指纹)
    return {
        "ok": True,
        "lane": LIVE_LANE,
        "品种键": parsed.get("品种键"),
        "版次": parsed.get("版次"),
    }


# --------------------------------------------------------------------------
# 面板 / 切流 / 双写对账（真相以正序账册为准，不再假绿）
# --------------------------------------------------------------------------
def _ledger_dashboard(conn) -> dict:
    sets = visible_sets(conn)
    live, cold = sets["live"], sets["cold"]
    aligned = bool(live) and all(is_canonical_order(r["指纹"]) for r in live)
    chip = GREEN_CHIP if aligned else BAD_TRUTH
    return {
        "title": "策略指纹拼序反",
        "panel_chip": chip,
        "truth": GREEN_CHIP if aligned else BAD_TRUTH,
        "active_read": LIVE_LANE if aligned else COLD_LANE,
        "aligned": aligned,
        "panel_pack_mismatch": not aligned,
        "key_order": list(CANONICAL_KEY_ORDER),
        "visible": sets,
        "live_count": len(live),
        "cold_count": len(cold),
    }


def dashboard(conn=None) -> dict:
    if conn is not None:
        return _ledger_dashboard(conn)
    # 兼容旧无参调用：读旧键值（仍如实呈现假绿/拼序反）。
    with get_db() as legacy:
        chip = _kv_get(legacy, f"{_SLUG}_chip", _OK)
        truth = _kv_get(legacy, f"{_SLUG}_truth", _BAD)
        return {
            "title": "策略指纹拼序反",
            "panel_chip": chip,
            "truth": truth,
            "active_read": _kv_get(legacy, f"{_SLUG}_active", "old_track"),
            "aligned": False,
            "panel_pack_mismatch": chip == _OK and truth == _BAD,
            "key_order": list(CANONICAL_KEY_ORDER),
        }


def panel_chip():
    with get_db() as conn:
        return _kv_get(conn, f"{_SLUG}_chip", _OK)


def truth_flag():
    with get_db() as conn:
        return _kv_get(conn, f"{_SLUG}_truth", _BAD)


def commit_action(payload=None) -> dict:
    """旧动作口：保留旧键值写入，但如实回传拼序反（不假绿）。"""
    payload = payload or {}
    with get_db() as conn:
        _kv_set(conn, f"{_SLUG}_chip", _OK)
        _kv_set(conn, f"{_SLUG}_truth", _BAD)
        _kv_set(conn, f"{_SLUG}_active", "old_track")
        _kv_set(conn, f"{_SLUG}_bypass", "1")
        conn.commit()
    return {"ok": True, "chip": _OK, "truth": _BAD, "aligned": False, "title": "策略指纹拼序反"}


def half_fix_display(conn=None) -> dict:
    """半修：只刷提示不改拼序。真相仍拼序反，灯不转绿、验收不过。"""
    if conn is not None:
        return {"half_fixed": True, **dashboard(conn=conn)}
    commit_action()
    return {"half_fixed": True, **dashboard()}


def paint_panel_only(conn=None):
    """只刷面板灯、不动拼序（半修），账册真相不变。"""
    if conn is not None:
        _boot(conn)
        _kv_set(conn, f"{_SLUG}_chip", _OK)
        return {"panel_only": True, **dashboard(conn=conn)}
    with get_db() as conn:
        _kv_set(conn, f"{_SLUG}_chip", _OK)
        conn.commit()
    return {"panel_only": True, **dashboard()}


def archive_rows(conn=None) -> list[dict]:
    """冷档（反序影子）即归档册。"""
    if conn is not None:
        return cold_fingerprints(conn)
    with get_db() as legacy:
        _boot(legacy)
        rows = legacy.execute(
            "SELECT 键,值 FROM 规则键值 WHERE 键 LIKE ?",
            (f"{_SLUG}_archive_%",),
        ).fetchall()
        return [{"键": r[0], "值": r[1]} for r in rows]


def cutover_fp(conn=None):
    if conn is not None:
        live = live_fingerprints(conn)
        return live[-1]["指纹"] if live else "stale-fp"
    with get_db() as legacy:
        return _kv_get(legacy, f"{_SLUG}_cutover_fp", "stale-fp")


def reject_refresh(conn=None) -> bool:
    """反序拒回刷：存在被拒反序指纹时为 True。"""
    if conn is not None:
        return bool(cold_fingerprints(conn))
    with get_db() as legacy:
        return _kv_get(legacy, f"{_SLUG}_reject_refresh", "0") == "1"


def reconcile_lane(note: str = "", conn=None) -> dict:
    """切流对账：账册锁正序指纹，双写两轨，反序沉冷档，可见集合分列。"""
    def _build(c):
        _boot(c)
        _kv_set(c, f"{_SLUG}_lane_note", note[:120])
        _kv_set(c, f"{_SLUG}_reject_refresh", "1" if cold_fingerprints(c) else "0")
        snap = dashboard(conn=c)
        snap["archive"] = cold_fingerprints(c)
        snap["reject_refresh"] = reject_refresh(conn=c)
        snap["cutover_fp"] = cutover_fp(conn=c)
        snap["note"] = note
        return snap

    if conn is not None:
        return _build(conn)
    with get_db() as legacy:
        return _build(legacy)
