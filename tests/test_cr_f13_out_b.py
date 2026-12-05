# -*- coding: utf-8 -*-
"""红测乙：回退齐套不得把出库态误标可回釜；合格单出库旗只读。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402

from f13_fixture import SHIPPED_BATCH, reset_shipped_fixture  # noqa: E402
from db import connect  # noqa: E402
from services import batch_gate, cert_svc, curve_svc  # noqa: E402


def test_issued_certificate_outbound_flag_is_readonly():
    """乙-1：已签发合格单的出库旗只读，禁止回改草稿/作废。"""
    fx = reset_shipped_fixture()
    cert_id = int(fx["cert"]["id"])

    with pytest.raises(ValueError) as ei:
        cert_svc.update_status(cert_id, "草稿", "dispatcher")
    assert "已签发" in str(ei.value)
    assert "只读" in str(ei.value)
    assert cert_svc.get_item(cert_id)["status"] == "已签发"

    with pytest.raises(ValueError):
        cert_svc.update_status(cert_id, "作废", "dispatcher")

    detail = cert_svc.detail(cert_id)
    assert detail["outbound_flag"]["readonly"] is True
    assert detail["outbound_flag"]["shipped"] is True


def test_revert_kit_cannot_relabel_shipped_as_revertible():
    """乙-2：装罐批被误标回退齐套，出库完结旁证仍须判不可回釜。"""
    fx = reset_shipped_fixture()
    with connect() as conn:
        conn.execute(
            "UPDATE can_batch SET status='齐套', updated_at=updated_at WHERE batch_no=?",
            (SHIPPED_BATCH,),
        )
        conn.commit()

    gate = batch_gate.revert_gate(SHIPPED_BATCH)
    assert gate["allowed"] is False
    assert "已签发" in gate["reason"] or "出库完结" in gate["reason"]

    with pytest.raises(ValueError) as ei:
        curve_svc.request_retort_return(int(fx["curve"]["id"]), "dispatcher")
    assert "已出库" in str(ei.value) or "出库完结" in str(ei.value)

    with pytest.raises(ValueError):
        cert_svc.update_status(int(fx["cert"]["id"]), "草稿", "dispatcher")
