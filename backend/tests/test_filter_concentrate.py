"""过滤登记关联采收、原料桶领用与浓缩交接的场景测试。"""
from __future__ import annotations

import pytest

from app.services import service_for
from app.store import Store, store


@pytest.fixture()
def isolated_store(monkeypatch):
    """每个用例使用独立的仓库副本，避免互相污染全局示例数据。"""
    from app.seed import SEED_ROWS

    fresh = Store()
    fresh._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    import app.store as store_module
    import app.services.base as base_module

    monkeypatch.setattr(store_module, "store", fresh)
    monkeypatch.setattr(base_module, "store", fresh)
    monkeypatch.setattr("app.services.filter_station.store", fresh)
    monkeypatch.setattr("app.services.concentrate.store", fresh)
    return fresh


def _filter_svc():
    return service_for("filter_station")


def _create_filter(values):
    return _filter_svc().create_entry(values)


def test_filter_create_requires_extract_link():
    """登记页字段完整：必须提交真实关联采收批次，缺项要明确报错。"""
    entry, missing = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
    })
    assert entry is None
    assert "关联采收批次" in missing


def test_create_exposes_link_state():
    """登记后能读到关联有效性与是否需补办。"""
    entry, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    presented = _filter_svc().present(entry)
    assert presented["关联采收有效性"].startswith("有效")
    assert presented["可否交浓缩"] == "需补办"


def test_confirmed_filter_becomes_concentrate_source(isolated_store):
    """可确认的过滤记录领到原料桶，随即成为浓缩可引用来源。"""
    entry, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    confirmed, msg = _filter_svc().run_action(entry["id"], "记录过滤")
    assert confirmed is not None, msg
    assert confirmed["确认桶号"] == "E1-02"
    assert confirmed["确认领料重量"] == 25.0
    assert _filter_svc().present(confirmed)["可否交浓缩"] == "可交浓缩"

    conc_svc = service_for("concentrate")
    conc, _ = conc_svc.create_entry({
        "真空度设定": "-0.095MPa", "浓缩温度": "46°C", "蒸发水量": "9kg",
        "关联过滤记录": entry["id"],
    })
    started, msg = conc_svc.run_action(conc["id"], "记录浓缩")
    assert started is not None, msg
    assert started["确认采收批次"] == 1
    assert started["确认领料重量"] == 25.0
    assert conc_svc.present(started)["可开工"] == "可开工"


def test_withdrawn_link_does_not_silently_rebind(isolated_store):
    """关联采收撤回后，本行挂原批次并标失效，不会自动挂到别的批次。"""
    entry, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    store.run_action("honey_extract", 1, "撤回记录") if hasattr(store, "run_action") else \
        service_for("honey_extract").run_action(1, "撤回记录")

    row = _filter_svc().get_entry(entry["id"])
    assert row["关联采收批次"] == "1"  # 不改挂
    failed, msg = _filter_svc().run_action(entry["id"], "记录过滤")
    assert failed is None
    assert "已撤回" in msg
    # 参数保留
    assert row["滤网目数"] == "180目"
    assert row["过滤温度"] == "36°C"


def test_rebind_requires_operator_choice_and_keeps_params(isolated_store):
    """替换必须由操作者显式选择，滤网、温度等登记参数不丢。"""
    entry, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    service_for("honey_extract").run_action(1, "撤回记录")

    no_choice, msg = _filter_svc().run_action(entry["id"], "重新关联", {})
    assert no_choice is None and "明确选择" in msg

    still_invalid, msg = _filter_svc().run_action(entry["id"], "重新关联", {"关联采收批次": "1"})
    assert still_invalid is None

    rebound, msg = _filter_svc().run_action(entry["id"], "重新关联", {"关联采收批次": "2"})
    assert rebound is not None, msg
    assert rebound["关联采收批次"] == 2
    assert rebound["滤网目数"] == "180目"
    assert rebound["过滤温度"] == "36°C"
    assert rebound["过滤时长"] == "40min"
    assert rebound["关联变更记录"][0]["操作"] == "操作者确认替换"


def test_only_one_work_order_claims_the_last_bucket(isolated_store):
    """采收2 符合规格的桶仅剩 E2-02，两张工单争用时只能一张领到。"""
    svc = _filter_svc()
    first, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    second, _ = _create_filter({
        "滤网目数": "220目", "过滤温度": "40°C", "过滤时长": "55min",
        "关联采收批次": "1",
    })
    service_for("honey_extract").run_action(1, "撤回记录")
    assert svc.run_action(first["id"], "重新关联", {"关联采收批次": "2"})[0] is not None
    assert svc.run_action(second["id"], "重新关联", {"关联采收批次": "2"})[0] is not None

    ok1, msg1 = svc.run_action(first["id"], "记录过滤")
    assert ok1 is not None, msg1
    assert ok1["确认桶号"] == "E2-02"

    ok2, msg2 = svc.run_action(second["id"], "记录过滤")
    assert ok2 is None
    assert "E2-02" not in msg2 or "已被" in msg2
    # 被拒后参数不丢
    row2 = svc.get_entry(second["id"])
    assert (row2["滤网目数"], row2["过滤温度"], row2["过滤时长"]) == ("220目", "40°C", "55min")


def test_concentrate_rejects_broken_filter_link(isolated_store):
    """浓缩不能凭已失效的错误关联开工。"""
    svc = _filter_svc()
    entry, _ = _create_filter({
        "滤网目数": "180目", "过滤温度": "36°C", "过滤时长": "40min",
        "关联采收批次": "1",
    })
    svc.run_action(entry["id"], "记录过滤")
    service_for("honey_extract").run_action(1, "撤回记录")

    conc_svc = service_for("concentrate")
    conc, _ = conc_svc.create_entry({
        "真空度设定": "-0.095MPa", "浓缩温度": "46°C", "蒸发水量": "9kg",
        "关联过滤记录": entry["id"],
    })
    started, msg = conc_svc.run_action(conc["id"], "记录浓缩")
    assert started is None
    assert "不能凭原关联开工" in msg
