#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""五道页实活验收：登录→装罐→排气→曲线→出库戳→合格单，逐页核对出库回釜红线。"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("CANRETORT_BASE", "http://127.0.0.1:13812")


def call(path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Canretort-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw}
        return e.code, payload


def main() -> int:
    fails = []

    def check(name, cond, extra=""):
        print(("PASS " if cond else "FAIL ") + name + (" " + str(extra) if extra else ""))
        if not cond:
            fails.append(name)

    code, out = call("/api/login", "POST", {"username": "dispatcher", "password": "canretort"})
    check("登录", code == 200 and out.get("token"), out)
    token = out.get("token")

    # 1 装罐
    code, out = call("/api/cans", "POST", {"batch_no": "BATCH-活验01", "sku": "活验黄桃", "qty": 100, "status": "已出库"}, token)
    check("装罐写入", code == 200, out)
    # 2 排气
    code, out = call("/api/vents", "POST", {"vent_no": "VT-活验01", "batch_no": "BATCH-活验01", "seal_bar": 1.8, "status": "正式排气"}, token)
    check("排气写入", code == 200, out)
    # 3 曲线（闭档）
    code, out = call("/api/curves", "POST", {"curve_no": "CV-活验01", "batch_no": "BATCH-活验01", "target_c": 121, "status": "已闭档"}, token)
    check("曲线写入", code == 200, out)
    curve_id = (out.get("item") or {}).get("id")
    # 4 F0 / 冷却 / 商检 / 保温
    for path, body in [
        ("/api/fzeros", {"f0_no": "F0-活验01", "batch_no": "BATCH-活验01", "f0_min": 15.2, "status": "已达标"}),
        ("/api/cools", {"cool_no": "CL-活验01", "batch_no": "BATCH-活验01", "psi_end": 0.12, "status": "已稳温"}),
        ("/api/inspections", {"insp_no": "QC-活验01", "batch_no": "BATCH-活验01", "sample_n": 12, "status": "已过"}),
        ("/api/incubations", {"incu_no": "HB-活验01", "batch_no": "BATCH-活验01", "hours_48": 48, "status": "已通过"}),
    ]:
        code, out = call(path, "POST", body, token)
        check("写入" + path, code == 200, out)
    # 5 出库完结戳 + 合格单签发
    code, out = call("/api/curves/seal-outbound", "POST", {"batch_no": "BATCH-活验01", "curve_no": "CV-活验01", "seal_pressure": 0.12}, token)
    check("出库完结戳", code == 200, out)
    code, out2 = call("/api/curves/seal-outbound", "POST", {"batch_no": "BATCH-活验01", "curve_no": "CV-活验01", "seal_pressure": 0.12}, token)
    check("完结戳拒回刷", code == 400, out2)
    code, out = call("/api/certificates", "POST", {"cert_no": "CERT-活验01", "batch_no": "BATCH-活验01", "f0_ref": "F0-活验01", "status": "已签发"}, token)
    check("合格单签发", code == 200, out)
    cert_id = (out.get("item") or {}).get("id")

    # 曲线详情：拒因停详情
    code, out = call(f"/api/curves/{curve_id}", token=token)
    check("曲线详情拒因", code == 200 and out["item"]["revert"]["allowed"] is False
          and "已出库" in out["item"]["revert"]["reason"], out["item"]["revert"])
    # 合格单详情：出库旗只读
    code, out = call(f"/api/certificates/{cert_id}", token=token)
    check("合格单出库旗只读", code == 200 and out["item"]["outbound_flag"]["readonly"] is True, out["item"]["outbound_flag"])

    # 调度席回釜：拒
    code, out = call(f"/api/curves/{curve_id}/revert", "POST", {}, token)
    check("调度席回釜被拒", code == 400 and "已出库" in out.get("error", ""), out)
    # 曲线列表不增生、无杀菌中
    code, out = call("/api/curves", token=token)
    rows = [r for r in out["items"] if r["batch_no"] == "BATCH-活验01"]
    check("曲线列不增生", len(rows) == 1 and all(r["status"] != "杀菌中" for r in rows), rows)
    code, out = call("/api/certificates/summary", token=token)
    check("合格单汇总", "已签发" in out.get("by_status", {}), out)
    # 合格单回改草稿：拒
    code, out = call(f"/api/certificates/{cert_id}/status", "POST", {"status": "草稿"}, token)
    check("合格单回改被拒", code == 400 and "只读" in out.get("error", ""), out)

    # 联读旁证：三证
    code, out = call("/api/gate/revert?batch_no=" + urllib.parse.quote("BATCH-活验01"), token=token)
    check("联读出库只读轨", code == 200 and out["allowed"] is False and out["flags"]["seal_written"] is True
          and out["flags"]["cert_issued"] is True, out)
    code, out = call("/api/gate/triage", token=token)
    kinds = {i["kind"] for i in out["items"]}
    check("阻断队列含已签发", "已签发" in kinds, kinds)

    # 双调度并发回釜（已出库批）
    results = []

    def _race():
        results.append(call(f"/api/curves/{curve_id}/revert", "POST", {}, token)[0])

    th = [threading.Thread(target=_race) for _ in range(2)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    check("双路并发拒写", results.count(400) == 2, results)

    # 只读账号写口
    code, out = call("/api/login", "POST", {"username": "observer", "password": "canretort"})
    ro = out.get("token")
    code, out = call("/api/curves", "POST", {"curve_no": "CV-X", "batch_no": "BATCH-活验01", "target_c": 121, "status": "待开"}, ro)
    check("只读账号禁写", code == 403, out)

    print("\n总失败:", len(fails), fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
