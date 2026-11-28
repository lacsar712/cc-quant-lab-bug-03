# -*- coding: utf-8 -*-
"""quant-bug-03 失败测甲（策略层 + 校验层）。骨签：quant-bug-03-指纹拼序反。

反序指纹（品种键在前、版次在后）当前仍能通过校验占坑，使回测批挂错品种。
本测要求：指纹模板固定 版次→品种键 键序，反序指纹必须在校验层被拒、
不能写进正序账册，也不得据此把回测批归属到错误品种。
缺陷未修前本测必须见红；禁止跳过。
"""
import json
from pathlib import Path

import pytest

from services import stratfp
from services import 校验 as val_svc

FIX = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "fingerprints.json").read_text(
        encoding="utf-8"
    )
)


def _case(序向):
    return next(c for c in FIX["cases"] if c["序向"] == 序向)


def test_fingerprint_template_packs_revision_before_symbol():
    """模板固定键序：版次在前、品种键在后。"""
    c = _case("正序")
    packed = stratfp.pack_fingerprint(c["版次"], c["品种键"])
    assert packed == c["指纹"]
    # 正序串里版次段必须出现在品种键段之前
    assert packed.index("版次=") < packed.index("品种键=")


def test_order_classifier_distinguishes_canonical_and_reversed():
    正 = _case("正序")
    反 = _case("反序")
    assert stratfp.is_canonical_order(正["指纹"]) is True
    assert stratfp.is_canonical_order(反["指纹"]) is False
    assert stratfp.lane_of_fingerprint(正["指纹"]) == "live"
    assert stratfp.lane_of_fingerprint(反["指纹"]) == "cold"


def test_reversed_fingerprint_rejected_by_validation(fp_db):
    """失败测甲核心：反序指纹当前仍过校验，这支先红。"""
    反 = _case("反序")
    result = val_svc.verify_strategy_fingerprint(fp_db, 反["指纹"])
    assert result["ok"] is False
    assert result["lane"] == "cold"

    # 反序指纹不得进入正序（live）账册，也不得被标为正序
    live = stratfp.live_fingerprints(fp_db)
    assert 反["指纹"] not in [row["指纹"] for row in live]
    assert stratfp.is_canonical_order(反["指纹"]) is False


def test_canonical_fingerprint_passes_and_attaches_right_symbol(fp_db):
    """正序指纹过校验，且解析出的品种键与归属品种一致（不挂错品种）。"""
    正 = _case("正序")
    receipt = stratfp.register_fingerprint(fp_db, 正["指纹"])
    assert receipt["lane"] == "live"
    result = val_svc.verify_strategy_fingerprint(fp_db, 正["指纹"])
    assert result["ok"] is True
    assert result["lane"] == "live"
    parsed = stratfp.parse_fingerprint(正["指纹"])
    assert parsed["品种键"] == 正["品种键"]
    assert parsed["版次"] == 正["版次"]


def test_batch_attribution_uses_canonical_fingerprint(fp_db):
    """批归属：只有正序指纹能把批挂到指纹声明的品种，反序不得占坑挂错。"""
    正 = _case("正序")
    stratfp.register_fingerprint(fp_db, 正["指纹"])
    归属 = stratfp.attribute_batch(fp_db, 正["指纹"])
    assert 归属["ok"] is True
    assert 归属["品种键"] == 正["品种键"]

    反 = _case("反序")
    bad = stratfp.attribute_batch(fp_db, 反["指纹"])
    assert bad["ok"] is False
    assert bad["lane"] == "cold"


async def test_backtest_api_rejects_reversed_fingerprint(client):
    """端到端：反序指纹不得让回测批挂错品种；正序占坑后才放行。"""
    # 登录（回测口需鉴权）
    resp = await client.post("/api/login", json={"username": "admin", "password": "123456"})
    assert resp.status_code == 200

    反 = next(c for c in FIX["cases"] if c["name"] == "IF反序")
    正 = next(c for c in FIX["cases"] if c["name"] == "IF正序")

    # 反序指纹登记只能沉冷档
    reg_rev = await client.post("/api/stratfp/登记", json={"fingerprint": 反["指纹"]})
    assert reg_rev.status_code == 201
    assert (await reg_rev.get_json())["lane"] == "cold"

    # 用反序指纹跑批 => 拒绝，防止挂错品种
    bt_bad = await client.post(
        "/api/backtest/run",
        json={"strategy_id": 1, "symbol_id": 1, "capital": 500000, "fingerprint": 反["指纹"]},
    )
    assert bt_bad.status_code == 400

    # 正序指纹登记进 live
    reg_ok = await client.post("/api/stratfp/登记", json={"fingerprint": 正["指纹"]})
    assert (await reg_ok.get_json())["lane"] == "live"

    # 正序且品种一致（IF主连=品种1）=> 放行
    bt_ok = await client.post(
        "/api/backtest/run",
        json={"strategy_id": 1, "symbol_id": 1, "capital": 500000, "fingerprint": 正["指纹"]},
    )
    assert bt_ok.status_code == 200
    assert (await bt_ok.get_json())["ok"] is True

    # 正序但声明品种与实际品种不一致 => 拒挂错品种
    异 = next(c for c in FIX["cases"] if c["name"] == "AU正序")
    await client.post("/api/stratfp/登记", json={"fingerprint": 异["指纹"]})
    bt_mismatch = await client.post(
        "/api/backtest/run",
        json={"strategy_id": 1, "symbol_id": 1, "capital": 500000, "fingerprint": 异["指纹"]},
    )
    assert bt_mismatch.status_code == 400
