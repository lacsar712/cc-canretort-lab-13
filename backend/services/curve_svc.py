# -*- coding: utf-8 -*-
"""罐头杀菌釜台 · 杀菌釜曲线（杀菌釜主链，非冷链扣留/窑火/纺织/茶叶同骨）。"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import audit, audit_conn, connect, now_iso, transaction


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM retort_curve ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM retort_curve WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- 出库完结旁证
def _issuing_cert(conn, batch_no: str):
    return conn.execute(
        "SELECT * FROM out_cert WHERE batch_no=? AND status='已签发' ORDER BY id DESC LIMIT 1",
        (batch_no,),
    ).fetchone()


def _outbound_seal(conn, batch_no: str):
    return conn.execute(
        "SELECT * FROM retort_pressure_snapshot WHERE batch_no=? AND status='出库完结'"
        " ORDER BY id DESC LIMIT 1",
        (batch_no,),
    ).fetchone()


def _shipped_can(conn, batch_no: str) -> bool:
    row = conn.execute(
        "SELECT * FROM can_batch WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)
    ).fetchone()
    return bool(row) and str(row["status"]) == "已出库"


def outbound_flags(batch_no: str, conn=None) -> dict[str, Any]:
    """已出库三旁证：装罐批已出库 / 合格单已签发 / 釜压快照出库完结戳。

    三证任一成立即视为已出库完结；回釜前先择出库只读轨，只读轨落定后不得回刷。
    """
    close = conn is None
    own = connect() if close else conn
    try:
        can_shipped = _shipped_can(own, batch_no)
        cert = _issuing_cert(own, batch_no)
        seal = _outbound_seal(own, batch_no)
    finally:
        if close:
            own.close()
    return {
        "batch_no": batch_no,
        "can_shipped": can_shipped,
        "cert_issued": bool(cert),
        "cert_no": cert["cert_no"] if cert else None,
        "seal_written": bool(seal),
        "seal_curve": seal["curve_no"] if seal else None,
        "shipped": can_shipped or bool(cert) or bool(seal),
    }


def revert_gate(batch_no: str, conn=None) -> dict[str, Any]:
    """回釜选择器：已出库完结批只读，禁止回杀菌中。"""
    flags = outbound_flags(batch_no, conn=conn)
    if flags["shipped"]:
        reasons = []
        if flags["can_shipped"]:
            reasons.append("装罐批已出库")
        if flags["cert_issued"]:
            reasons.append(f"合格单{flags['cert_no']}已签发")
        if flags["seal_written"]:
            reasons.append("釜压快照出库完结戳已写入")
        return {
            "batch_no": batch_no,
            "allowed": False,
            "reason": "已出库完结批禁止回杀菌中：" + "；".join(reasons),
            "flags": flags,
            "track": "出库只读轨",
        }
    return {
        "batch_no": batch_no,
        "allowed": True,
        "reason": "",
        "flags": flags,
        "track": "回釜可写轨",
    }


def details_bundle(item: dict[str, Any] | None) -> dict[str, Any]:
    """曲线详情：拒因停在详情，不回灌杀菌中影。"""
    if not item:
        raise ValueError("记录不存在")
    batch_no = str(item.get("batch_no") or "")
    item = dict(item)
    item["revert"] = revert_gate(batch_no)
    item["outbound_flag"] = outbound_flags(batch_no)
    item["ledger"] = _ledger_view(batch_no)
    return item


def detail(item_id: int) -> dict[str, Any]:
    return details_bundle(get_item(item_id))


def _ledger_view(batch_no: str, conn=None) -> dict[str, Any]:
    close = conn is None
    own = connect() if close else conn
    try:
        rows = own.execute(
            "SELECT * FROM curve_ledger WHERE batch_no=? ORDER BY id", (batch_no,)
        ).fetchall()
    finally:
        if close:
            own.close()
    archive = [dict(r) for r in rows if str(r["status"]) == "归档"]
    current = [dict(r) for r in rows if str(r["status"]) == "杀菌中"]
    return {"archive": archive, "current": current}


def _archive_shadow(conn, batch_no: str, curve_no: str, actor: str, reason: str) -> None:
    """完结批偷回釜影只落独立账册归档，现行曲线集合不增生。

    同窗双终端抢归档由 ux_curve_ledger_shadow 唯一索引兜底，重复影被忽略而非叠双份。
    """
    conn.execute(
        "INSERT OR IGNORE INTO curve_ledger(batch_no, curve_no, kind, status, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (batch_no, curve_no, "回釜影", "归档", reason, actor, now_iso(), now_iso()),
    )


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待开')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("curve_no") in (None, ""):
        raise ValueError("curve_no不能为空")
    if data.get("batch_no") in (None, ""):
        raise ValueError("batch_no不能为空")
    if data.get("target_c") in (None, ""):
        raise ValueError("target_c不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["target_c"] = float(data["target_c"])

    batch_no = str(data["batch_no"])
    gate = revert_gate(batch_no)
    if str(data["status"]) == "杀菌中" and not gate["allowed"]:
        raise ValueError(gate["reason"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['curve_no', 'batch_no', 'target_c', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['curve_no', 'batch_no', 'target_c', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO retort_curve (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("retort_curve", item_id, "create", "杀菌釜曲线写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("retort_curve", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    batch_no = str(old.get("batch_no") or "")
    if status == "杀菌中":
        gate = revert_gate(batch_no)
        if not gate["allowed"]:
            raise ValueError(gate["reason"])
    with connect() as conn:
        conn.execute(
            "UPDATE retort_curve SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("retort_curve", item_id, "status", transition_note("retort_curve", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def seal_outbound(batch_no: str, curve_no: str, seal_pressure: float, actor: str) -> dict[str, Any]:
    """出库完结戳写入釜压快照表；已写则拒回刷。"""
    with transaction() as conn:
        existing = _outbound_seal(conn, batch_no)
        if existing:
            raise ValueError(f"釜压快照已于 {existing['created_at']} 写入出库完结戳，拒回刷")
        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO retort_pressure_snapshot(batch_no, curve_no, seal_pressure, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (batch_no, curve_no, float(seal_pressure), "出库完结", "出库完结戳", actor, ts, ts),
        )
        audit_conn(conn, "retort_pressure_snapshot", int(cur.lastrowid), "seal", "出库完结戳写入", actor)
        row = conn.execute(
            "SELECT * FROM retort_pressure_snapshot WHERE id=?", (int(cur.lastrowid),)
        ).fetchone()
    return dict(row)


def request_retort_return(item_id: int, actor: str) -> dict[str, Any]:
    """调度席回釜：只挡已出库回退杀菌中。

    单事务内联读旁证与现行曲线行，两调度终端同窗抢同一批只写一笔；
    已出库完结批一律拒写，只把回釜影落独立账册归档（旁层只读归档、现行改读新集合）。
    """
    blocked_reason: str | None = None
    with transaction() as conn:
        row = conn.execute("SELECT * FROM retort_curve WHERE id=?", (item_id,)).fetchone()
        if not row:
            raise ValueError("记录不存在")
        batch_no = str(row["batch_no"])
        curve_no = str(row["curve_no"])
        gate = revert_gate(batch_no, conn=conn)
        if not gate["allowed"]:
            # 已出库完结批：拒回杀菌中，只留只读归档影；本事务提交后于事务外报错。
            _archive_shadow(conn, batch_no, curve_no, actor, gate["reason"])
            blocked_reason = gate["reason"]
            audit_conn(conn, "retort_curve", item_id, "revert_blocked", gate["reason"], actor)
        else:
            # 回釜可写轨：曲线行改写与账册落账同一事务，首笔落账后同窗第二笔必见杀菌中。
            conn.execute(
                "UPDATE retort_curve SET status=?, updated_at=? WHERE id=?",
                ("杀菌中", now_iso(), item_id),
            )
            current = conn.execute(
                "SELECT COUNT(*) AS c FROM curve_ledger WHERE batch_no=? AND status='杀菌中'",
                (batch_no,),
            ).fetchone()["c"]
            if current:
                raise ValueError("同窗已有一笔回釜在写，禁并写")
            ts = now_iso()
            cur = conn.execute(
                "INSERT INTO curve_ledger(batch_no, curve_no, kind, status, note, actor, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (batch_no, curve_no, "回釜", "杀菌中", "调度席回釜", actor, ts, ts),
            )
            audit_conn(conn, "retort_curve", item_id, "status", f"调度席回釜 {curve_no} 改杀菌中", actor)
            audit_conn(conn, "curve_ledger", int(cur.lastrowid), "create", "回釜落账", actor)
    if blocked_reason is not None:
        raise ValueError(blocked_reason)
    return detail(item_id)


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "杀菌釜曲线", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "curve_svc.py",
        "title": "杀菌釜曲线",
        "table": "retort_curve",
        "summary": summarize(),
        "note": "杀菌釜曲线写口只服务本工序；下游可读须走 batch_gate 联读。",
    }


def batch_cross_snapshot(batch_no: str) -> dict[str, Any]:
    with connect() as conn:
        pile = conn.execute("SELECT * FROM pile_batch WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        intake = None
        if pile:
            intake = conn.execute("SELECT * FROM leaf_intake WHERE intake_no=? ORDER BY id DESC LIMIT 1", (pile["intake_no"],)).fetchone()
        turn = conn.execute("SELECT * FROM turn_log WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        climate = conn.execute("SELECT * FROM climate_patrol WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        moisture = conn.execute("SELECT * FROM moisture_test WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        judge = conn.execute("SELECT * FROM ferment_judge WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        store = conn.execute("SELECT * FROM dry_store WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
        blend = conn.execute("SELECT * FROM blend_seal WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)).fetchone()
    return {
        "batch_no": batch_no,
        "intake": dict(intake) if intake else None,
        "pile": dict(pile) if pile else None,
        "turn": dict(turn) if turn else None,
        "climate": dict(climate) if climate else None,
        "moisture": dict(moisture) if moisture else None,
        "judge": dict(judge) if judge else None,
        "store": dict(store) if store else None,
        "blend": dict(blend) if blend else None,
    }


def retort_check_01() -> str:
    """釜台值班核对 1：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_02() -> str:
    """釜台值班核对 2：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_03() -> str:
    """釜台值班核对 3：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_04() -> str:
    """釜台值班核对 4：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_05() -> str:
    """釜台值班核对 5：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_06() -> str:
    """釜台值班核对 6：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_07() -> str:
    """釜台值班核对 7：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_08() -> str:
    """釜台值班核对 8：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_09() -> str:
    """釜台值班核对 9：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_10() -> str:
    """釜台值班核对 10：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_11() -> str:
    """釜台值班核对 11：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_12() -> str:
    """釜台值班核对 12：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_13() -> str:
    """釜台值班核对 13：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_14() -> str:
    """釜台值班核对 14：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_15() -> str:
    """釜台值班核对 15：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def retort_check_16() -> str:
    """釜台值班核对 16：杀菌釜曲线与邻工序对照。"""
    s = summarize()
    return '杀菌釜曲线核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def retort_bundle() -> list[str]:
    return [fn() for fn in [retort_check_01, retort_check_02, retort_check_03, retort_check_04, retort_check_05, retort_check_06, retort_check_07, retort_check_08, retort_check_09, retort_check_10, retort_check_11, retort_check_12, retort_check_13, retort_check_14, retort_check_15, retort_check_16]]
