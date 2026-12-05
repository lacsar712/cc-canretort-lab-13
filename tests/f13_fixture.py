# -*- coding: utf-8 -*-
"""F13 出库回退夹具：CERT-勐海01 已出库签发 / BATCH-勐海02 已闭档未出库。

夹具只碰本批号的行，可在共享测试库里反复重置。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from db import connect, ensure_db, now_iso  # noqa: E402

SHIPPED_BATCH = "BATCH-勐海01"
SHIPPED_CERT = "CERT-勐海01"
SHIPPED_CURVE = "CV-勐海01"
OPEN_BATCH = "BATCH-勐海02"
OPEN_CURVE = "CV-勐海02"

_TABLES = [
    "can_batch",
    "vent_seal",
    "retort_curve",
    "f0_total",
    "cool_depress",
    "qc_inspection",
    "hold_incubation",
    "out_cert",
    "retort_pressure_snapshot",
    "curve_ledger",
]


def _wipe(batch_no: str) -> None:
    with connect() as conn:
        for table in _TABLES:
            conn.execute(f"DELETE FROM {table} WHERE batch_no=?", (batch_no,))
        conn.commit()


def _insert_full_chain(conn, batch_no: str, curve_no: str, can_status: str, ts: str) -> None:
    conn.execute(
        "INSERT INTO can_batch(batch_no, sku, qty, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (batch_no, "勐海黄桃", 300, can_status, "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO vent_seal(vent_no, batch_no, seal_bar, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("VT-" + curve_no, batch_no, 1.8, "正式排气", "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO retort_curve(curve_no, batch_no, target_c, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (curve_no, batch_no, 121.0, "已闭档", "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO f0_total(f0_no, batch_no, f0_min, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("F0-" + curve_no, batch_no, 15.5, "已达标", "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO cool_depress(cool_no, batch_no, psi_end, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("CL-" + curve_no, batch_no, 0.12, "已稳温", "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO qc_inspection(insp_no, batch_no, sample_n, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("QC-" + curve_no, batch_no, 12, "已过", "f13", "f13", ts, ts),
    )
    conn.execute(
        "INSERT INTO hold_incubation(incu_no, batch_no, hours_48, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("HB-" + curve_no, batch_no, 48, "已通过", "f13", "f13", ts, ts),
    )


def reset_shipped_fixture() -> dict:
    """已出库签发：CERT-勐海01 + 釜压快照出库完结戳。"""
    ensure_db()
    _wipe(SHIPPED_BATCH)
    ts = now_iso()
    with connect() as conn:
        _insert_full_chain(conn, SHIPPED_BATCH, SHIPPED_CURVE, "已出库", ts)
        conn.execute(
            "INSERT INTO out_cert(cert_no, batch_no, f0_ref, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (SHIPPED_CERT, SHIPPED_BATCH, "F0-" + SHIPPED_CURVE, "已签发", "f13", "f13", ts, ts),
        )
        conn.execute(
            "INSERT INTO retort_pressure_snapshot(batch_no, curve_no, seal_pressure, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (SHIPPED_BATCH, SHIPPED_CURVE, 0.12, "出库完结", "f13", "f13", ts, ts),
        )
        conn.commit()
    return fixture_state()


def reset_open_fixture() -> dict:
    """已闭档未出库：可回釜（用于同窗并写争用）。"""
    ensure_db()
    _wipe(OPEN_BATCH)
    ts = now_iso()
    with connect() as conn:
        _insert_full_chain(conn, OPEN_BATCH, OPEN_CURVE, "齐套", ts)
        conn.commit()
    return fixture_state()


def fixture_state() -> dict:
    with connect() as conn:
        cert = conn.execute(
            "SELECT * FROM out_cert WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (SHIPPED_BATCH,),
        ).fetchone()
        curve = conn.execute(
            "SELECT * FROM retort_curve WHERE batch_no=? AND curve_no=? ORDER BY id DESC LIMIT 1",
            (SHIPPED_BATCH, SHIPPED_CURVE),
        ).fetchone()
        snap = conn.execute(
            "SELECT * FROM retort_pressure_snapshot WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (SHIPPED_BATCH,),
        ).fetchone()
        open_curve = conn.execute(
            "SELECT * FROM retort_curve WHERE batch_no=? AND curve_no=? ORDER BY id DESC LIMIT 1",
            (OPEN_BATCH, OPEN_CURVE),
        ).fetchone()
    return {
        "batch_no": SHIPPED_BATCH,
        "cert": dict(cert) if cert else None,
        "curve": dict(curve) if curve else None,
        "snapshot": dict(snap) if snap else None,
        "open_batch_no": OPEN_BATCH,
        "open_curve": dict(open_curve) if open_curve else None,
    }


def count_sterilizing(batch_no: str) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM retort_curve WHERE batch_no=? AND status='杀菌中'",
            (batch_no,),
        ).fetchone()["c"]


def curve_row_count(batch_no: str) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM retort_curve WHERE batch_no=?", (batch_no,)
        ).fetchone()["c"]


def cert_row() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM out_cert WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (SHIPPED_BATCH,),
        ).fetchone()
    return dict(row) if row else None


def snapshot_row(batch_no: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM retort_pressure_snapshot WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (batch_no,),
        ).fetchone()
    return dict(row) if row else None


def ledger_rows(batch_no: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM curve_ledger WHERE batch_no=? ORDER BY id", (batch_no,)
        ).fetchall()
    return [dict(r) for r in rows]
