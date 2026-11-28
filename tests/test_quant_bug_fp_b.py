# -*- coding: utf-8 -*-
"""quant-bug-03 失败测乙（校验层 / 双写分流）。骨签：quant-bug-03-指纹拼序反。

校验当前把反序影子误标成正序而亮绿灯（假绿）。本测要求：
双写时正序写 live 正序账册、反序沉 cold 冷档；live/cold 可见集合分列，
校验只认正序集，冷档影子永不被标绿、永不驱动面板灯。
缺陷未修前本测必须见红；禁止只改提示不改拼序。
"""
import json
from pathlib import Path

from services import stratfp
from services import 校验 as val_svc

FIX = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "fingerprints.json").read_text(
        encoding="utf-8"
    )
)


def _case(name):
    return next(c for c in FIX["cases"] if c["name"] == name)


def test_dualwrite_splits_canonical_live_and_reversed_cold(fp_db):
    正 = _case("IF正序")
    反 = _case("IF反序")
    r1 = stratfp.register_fingerprint(fp_db, 正["指纹"])
    r2 = stratfp.register_fingerprint(fp_db, 反["指纹"])
    assert r1["lane"] == "live"
    assert r2["lane"] == "cold"

    # 同对 (版次, 品种键) 的双写：正序锁 live、反序沉 cold，两轨分流
    dw = stratfp.dual_write(fp_db, "v7", "AU主连")
    assert dw["live"]["lane"] == "live"
    assert dw["cold"]["lane"] == "cold"

    visible = stratfp.visible_sets(fp_db)
    live_fps = [row["指纹"] for row in visible["live"]]
    cold_fps = [row["指纹"] for row in visible["cold"]]
    assert 正["指纹"] in live_fps
    assert 反["指纹"] in cold_fps
    # 两册分流，不得同轨
    assert 反["指纹"] not in live_fps
    assert 正["指纹"] not in cold_fps


def test_reversed_shadow_never_marked_canonical_green(fp_db):
    """失败测乙核心：校验把反序影误标正序绿，这支再红。"""
    反 = _case("AU反序")
    stratfp.register_fingerprint(fp_db, 反["指纹"])
    result = val_svc.verify_strategy_fingerprint(fp_db, 反["指纹"])
    assert result["ok"] is False
    assert result["canonical"] is False
    assert result["lane"] == "cold"


def test_panel_green_driven_only_by_live_ledger(fp_db):
    """灯绿与实列不得同轨：存在冷档影子时，绿灯只由 live 正序账册驱动。"""
    反 = _case("IF反序")
    stratfp.register_fingerprint(fp_db, 反["指纹"])
    board = stratfp.dashboard(conn=fp_db)
    visible = stratfp.visible_sets(fp_db)
    # 冷档已有反序影子，但 live 为空 => 不得亮正序绿灯
    assert visible["live"] == []
    assert board["aligned"] is False
    assert board["panel_chip"] != stratfp.GREEN_CHIP

    正 = _case("IF正序")
    stratfp.register_fingerprint(fp_db, 正["指纹"])
    board2 = stratfp.dashboard(conn=fp_db)
    assert board2["aligned"] is True
    assert board2["panel_chip"] == stratfp.GREEN_CHIP


def test_half_fix_display_only_does_not_relight_green(fp_db):
    """半修只刷提示不改拼序：冷档影子仍在，灯不得转绿、验收不过。"""
    反 = _case("AU反序")
    stratfp.register_fingerprint(fp_db, 反["指纹"])
    half = stratfp.half_fix_display(conn=fp_db)
    assert half["truth"] == stratfp.BAD_TRUTH
    assert half["aligned"] is False
    assert half["panel_chip"] != stratfp.GREEN_CHIP


def test_verify_only_reads_canonical_set(fp_db):
    """校验占坑只转正序指纹：正序在册才放行，反序即便在册（冷档）也拒。"""
    正 = _case("AU正序")
    反 = _case("AU反序")
    stratfp.register_fingerprint(fp_db, 正["指纹"])
    stratfp.register_fingerprint(fp_db, 反["指纹"])
    assert val_svc.verify_strategy_fingerprint(fp_db, 正["指纹"])["ok"] is True
    assert val_svc.verify_strategy_fingerprint(fp_db, 反["指纹"])["ok"] is False


async def test_api_dualwrite_ledger_verify_cutover_flow(client):
    """端到端联调：双写 → 联查分列 → 反序校验拒回 → 切流对账。"""
    反 = _case("IF反序")
    正 = _case("IF正序")

    # 双写两轨：同对 (版次, 品种键) 正序锁 live、反序沉 cold
    dw = await client.post(
        "/api/stratfp/双写", json={"revision": "v3", "symbol_key": "IF主连"}
    )
    assert dw.status_code == 201
    dwj = await dw.get_json()
    assert dwj["live"]["lane"] == "live"
    assert dwj["cold"]["lane"] == "cold"

    # 联查：可见集合分列，灯绿与实列不同轨
    ledger = await client.get("/api/stratfp/账册")
    sets = await ledger.get_json()
    live_fps = [r["指纹"] for r in sets["live"]]
    cold_fps = [r["指纹"] for r in sets["cold"]]
    assert 正["指纹"] in live_fps
    assert 反["指纹"] in cold_fps

    # 校验口：正序 200 放行，反序 400 拒回不标绿
    v_ok = await client.post("/api/stratfp/校验", json={"fingerprint": 正["指纹"]})
    assert v_ok.status_code == 200
    assert (await v_ok.get_json())["ok"] is True
    v_bad = await client.post("/api/stratfp/校验", json={"fingerprint": 反["指纹"]})
    assert v_bad.status_code == 400
    vbj = await v_bad.get_json()
    assert vbj["ok"] is False and vbj["lane"] == "cold"

    # 切流对账：反序拒回刷，回写后仍 live/cold 分列
    cut = await client.post(
        "/api/stratfp/切流",
        json={"ref_id": 7, "revision": "v3", "symbol_key": "IF主连", "note": "联调"},
    )
    cutj = await cut.get_json()
    assert cutj["aligned"] is True
    assert cutj["reject_refresh"] is True

    # 看板：存在 live 正序 => 真绿；并暴露固定键序
    board = await client.get("/api/stratfp/看板")
    bj = await board.get_json()
    assert bj["aligned"] is True
    assert bj["panel_chip"] == stratfp.GREEN_CHIP
    assert bj["key_order"] == ["版次", "品种键"]
