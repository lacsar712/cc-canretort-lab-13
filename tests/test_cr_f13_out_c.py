# -*- coding: utf-8 -*-
"""红测丙：双调度同窗回釜禁并写；完结戳拒回刷；完结批偷回釜影走独立账册。"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402

from f13_fixture import (  # noqa: E402
    OPEN_BATCH,
    SHIPPED_BATCH,
    count_sterilizing,
    ledger_rows,
    reset_open_fixture,
    reset_shipped_fixture,
    snapshot_row,
)
from services import curve_svc  # noqa: E402


def test_two_dispatcher_terminals_same_window_revert_write_once():
    """丙-1：两调度终端抢同一批回釜，只准一笔落账、一行杀菌中。"""
    fx = reset_open_fixture()
    curve_id = int(fx["open_curve"]["id"])
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def _one(actor: str) -> None:
        barrier.wait(timeout=5)
        try:
            curve_svc.request_retort_return(curve_id, actor)
            outcomes.append("ok")
        except ValueError as e:
            outcomes.append("blocked:" + str(e))

    threads = [threading.Thread(target=_one, args=(name,)) for name in ("dispatcher-A", "dispatcher-B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert outcomes.count("ok") == 1, outcomes
    assert len(outcomes) == 2
    assert count_sterilizing(OPEN_BATCH) == 1
    open_ledger = [r for r in ledger_rows(OPEN_BATCH) if r["status"] == "杀菌中"]
    assert len(open_ledger) == 1


def test_shipped_completion_seal_refuses_reflush():
    """丙-2：出库完结戳写入釜压快照后拒回刷。"""
    reset_shipped_fixture()
    assert snapshot_row(SHIPPED_BATCH)["status"] == "出库完结"
    with pytest.raises(ValueError) as ei:
        curve_svc.seal_outbound(SHIPPED_BATCH, "CV-勐海01", 0.12, "dispatcher")
    assert "拒回刷" in str(ei.value) or "已写入" in str(ei.value)


def test_shipped_sneak_revert_shadow_goes_to_archive_ledger():
    """丙-3：完结批偷回釜影只落独立账册只读归档，现行曲线集不增生。"""
    fx = reset_shipped_fixture()
    before = count_sterilizing(SHIPPED_BATCH)
    with pytest.raises(ValueError):
        curve_svc.request_retort_return(int(fx["curve"]["id"]), "dispatcher")
    assert count_sterilizing(SHIPPED_BATCH) == before == 0
    archive = [r for r in ledger_rows(SHIPPED_BATCH) if r["status"] == "归档"]
    assert len(archive) == 1
    assert archive[0]["kind"] == "回釜影"
