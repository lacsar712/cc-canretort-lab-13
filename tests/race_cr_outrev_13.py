#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双路并发回釜：两调度终端同窗回写同一出库批，须只落一笔。"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("CANRETORT_DATA", str(ROOT / ".testdata_f13_race"))

from f13_fixture import (  # noqa: E402
    OPEN_BATCH,
    count_sterilizing,
    ledger_rows,
    reset_open_fixture,
    reset_shipped_fixture,
    SHIPPED_BATCH,
)
from services import curve_svc  # noqa: E402


def _race(curve_id: int, n: int) -> list[str]:
    barrier = threading.Barrier(n)
    out: list[str] = []
    lock = threading.Lock()

    def _one(actor: str) -> None:
        barrier.wait(timeout=5)
        try:
            curve_svc.request_retort_return(curve_id, actor)
            r = "ok"
        except ValueError as e:
            r = "blocked:" + str(e)
        with lock:
            out.append(r)

    threads = [threading.Thread(target=_one, args=(f"dispatcher-{i}",)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    return out


def run() -> int:
    failures = 0

    fx = reset_open_fixture()
    out = _race(int(fx["open_curve"]["id"]), 2)
    ok = out.count("ok")
    print("open-batch race outcomes:", out)
    if ok != 1 or count_sterilizing(OPEN_BATCH) != 1:
        print("FAIL: open batch double-wrote", ok, count_sterilizing(OPEN_BATCH))
        failures += 1
    else:
        print("PASS: open batch single write, one 杀菌中 row")

    fx = reset_shipped_fixture()
    out = _race(int(fx["curve"]["id"]), 2)
    ok = out.count("ok")
    print("shipped-batch race outcomes:", out)
    arch = [r for r in ledger_rows(SHIPPED_BATCH) if r["status"] == "归档"]
    if ok != 0 or count_sterilizing(SHIPPED_BATCH) != 0 or len(arch) != 1:
        print("FAIL: shipped batch", ok, count_sterilizing(SHIPPED_BATCH), len(arch))
        failures += 1
    else:
        print("PASS: shipped batch refused both, one archive shadow")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run())
