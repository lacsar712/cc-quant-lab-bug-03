# -*- coding: utf-8 -*-
"""quant-bug-03 失败测丙（争用 / 乐观并发）。骨签：quant-bug-03-指纹拼序反。

两个改编请求基于同一版本同时改写指纹，当前会互相覆盖（丢更新）。
本测要求：账册带版本号做乐观并发控制，先到者写入并升版，
后到者凭过期 base_version 必须抛 FingerprintConflict，不得静默互盖。
缺陷未修前本测必须见红；禁止跳过测试。
"""
import json
import threading
from pathlib import Path

import pytest

from app.db import connect
from services import stratfp

FIX = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "fingerprints.json").read_text(
        encoding="utf-8"
    )
)


def _case(name):
    return next(c for c in FIX["cases"] if c["name"] == name)


def test_revision_bumps_on_each_canonical_edit(fp_db):
    正 = _case("IF正序")
    r0 = stratfp.register_fingerprint(fp_db, 正["指纹"])
    assert r0["version"] == 1
    r1 = stratfp.replace_fingerprint(
        fp_db, r0["指纹"], 新版次="v4", 新品种键="IF主连", base_version=r0["version"]
    )
    assert r1["version"] == 2
    # 旧版本号已失效
    with pytest.raises(stratfp.FingerprintConflict):
        stratfp.replace_fingerprint(
            fp_db, r1["指纹"], 新版次="v5", 新品种键="IF主连", base_version=r0["version"]
        )


def test_concurrent_edits_do_not_overwrite_each_other(tmp_path):
    """双改编指纹并发互盖，这支也红：仅一个请求成功，另一个冲突失败。"""
    db_path = str(tmp_path / "fp_concurrent.db")
    base_conn = connect(db_path)
    seed = stratfp.register_fingerprint(base_conn, stratfp.pack_canonical("v3", "IF主连"))
    base_version = seed["version"]
    base_conn.close()

    outcomes = []

    def worker(新版次):
        conn = connect(db_path)
        try:
            out = stratfp.replace_fingerprint(
                conn,
                seed["指纹"],
                新版次=新版次,
                新品种键="IF主连",
                base_version=base_version,
            )
            outcomes.append(("ok", 新版次, out["version"]))
        except stratfp.FingerprintConflict:
            outcomes.append(("conflict", 新版次, None))
        finally:
            conn.close()

    t1 = threading.Thread(target=worker, args=("v8",))
    t2 = threading.Thread(target=worker, args=("v9",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(outcomes) == 2
    statuses = sorted(o[0] for o in outcomes)
    assert statuses == ["conflict", "ok"]

    winner = next(o for o in outcomes if o[0] == "ok")
    check = connect(db_path)
    live = stratfp.live_fingerprints(check)
    check.close()
    # 只剩一条正序指纹，且就是胜出者写入的版本，败者未把它覆盖
    assert len(live) == 1
    assert live[0]["版次"] == winner[1]
    assert live[0]["version"] == winner[2]


def test_concurrent_cold_write_does_not_pollute_live(tmp_path):
    """并发下反序写入只能沉冷档，绝不污染正序账册。"""
    db_path = str(tmp_path / "fp_cold.db")
    conn = connect(db_path)
    stratfp.register_fingerprint(conn, stratfp.pack_canonical("v7", "AU主连"))  # 正序 live
    r_cold = stratfp.register_fingerprint(conn, stratfp.pack_reversed("v7", "AU主连"))
    assert r_cold["lane"] == "cold"
    visible = stratfp.visible_sets(conn)
    conn.close()
    assert len(visible["live"]) == 1
    assert all(stratfp.is_canonical_order(row["指纹"]) for row in visible["live"])
    assert all(not stratfp.is_canonical_order(row["指纹"]) for row in visible["cold"])
