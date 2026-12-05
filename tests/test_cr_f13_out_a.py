# -*- coding: utf-8 -*-
"""红测甲：已出库批号不得写出杀菌中；曲线列不得因回釜膨账。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402

from f13_fixture import (  # noqa: E402
    SHIPPED_BATCH,
    curve_row_count,
    count_sterilizing,
    ledger_rows,
    reset_shipped_fixture,
)
from services import curve_svc  # noqa: E402


def test_shipped_curve_cannot_turn_sterilizing():
    """甲-1：已出库批号的曲线行改杀菌中须拒，拒因停在曲线详情。"""
    fx = reset_shipped_fixture()
    curve_id = int(fx["curve"]["id"])
    before = curve_row_count(SHIPPED_BATCH)

    with pytest.raises(ValueError) as ei:
        curve_svc.update_status(curve_id, "杀菌中", "dispatcher")
    assert "已出库" in str(ei.value)
    assert "禁止回杀菌中" in str(ei.value)

    assert count_sterilizing(SHIPPED_BATCH) == 0
    assert curve_row_count(SHIPPED_BATCH) == before
    assert not any(r["status"] == "杀菌中" for r in ledger_rows(SHIPPED_BATCH))

    detail = curve_svc.detail(curve_id)
    assert detail["revert"]["allowed"] is False
    assert "已出库" in detail["revert"]["reason"]


def test_shipped_batch_cannot_grow_a_new_sterilizing_curve_row():
    """甲-2：已出库批号新建杀菌中曲线行须拒，曲线列表不得膨账。"""
    fx = reset_shipped_fixture()
    before = curve_row_count(SHIPPED_BATCH)

    with pytest.raises(ValueError) as ei:
        curve_svc.create_item(
            {"curve_no": "CV-勐海01-影", "batch_no": SHIPPED_BATCH, "target_c": 121.0, "status": "杀菌中"},
            "dispatcher",
        )
    assert "已出库" in str(ei.value)

    assert curve_row_count(SHIPPED_BATCH) == before
    assert count_sterilizing(SHIPPED_BATCH) == 0
