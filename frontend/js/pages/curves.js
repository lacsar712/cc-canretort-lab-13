/* 罐头杀菌釜台 · 杀菌釜曲线 */
(function () {
  const api = "/api/curves";
  const title = "杀菌釜曲线";
  async function refresh() {
    const rows = await CR.get(api);
    CR.renderTable(
      document.getElementById("data-table"),
      rows.items || [],
      ["id", "curve_no", "batch_no", "target_c", "status", "note"]
    );
    const sum = await CR.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  async function showDetail(itemId) {
    const box = document.getElementById("detail-box");
    if (!box) return;
    const out = await CR.get(api + "/" + itemId);
    const item = out.item || {};
    const revert = item.revert || {};
    const flag = item.outbound_flag || {};
    const ledger = item.ledger || { archive: [], current: [] };
    box.textContent = JSON.stringify(out, null, 2);
    const banner = document.getElementById("revert-banner");
    if (banner) {
      if (revert.allowed === false) {
        banner.className = "flash err";
        banner.textContent = "拒回杀菌中：" + (revert.reason || "");
      } else {
        banner.className = "flash";
        banner.textContent = "可回釜轨；出库旗：" + (flag.shipped ? "已出库只读" : "未出库") +
          "；归档影 " + (ledger.archive || []).length + " 笔";
      }
    }
  }
  function bind() {
    CR.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => CR.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CR.post(api, body);
        CR.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) {
        CR.flash(ex, true);
      }
    };
    const detailForm = document.getElementById("detail-form");
    if (detailForm) {
      detailForm.onsubmit = async (e) => {
        e.preventDefault();
        const id = document.getElementById("detail-id").value.trim();
        try { await showDetail(id); } catch (ex) { CR.flash(ex, true); }
      };
    }
    const revertBtn = document.getElementById("btn-revert");
    if (revertBtn) {
      revertBtn.onclick = async () => {
        const id = document.getElementById("detail-id").value.trim();
        try {
          await CR.post(api + "/" + id + "/revert", {});
          CR.flash("回釜已落账", false);
          await refresh();
          await showDetail(id);
        } catch (ex) {
          CR.flash(ex, true);
          try { await showDetail(id); } catch (_) {}
        }
      };
    }
    document.getElementById("btn-seal").onclick = async () => {
      try {
        const body = {
          batch_no: document.getElementById("seal-batch").value.trim(),
          curve_no: document.getElementById("seal-curve").value.trim(),
          seal_pressure: document.getElementById("seal-pressure").value.trim(),
        };
        await CR.post(api + "/seal-outbound", body);
        CR.flash("出库完结戳已写入釜压快照", false);
      } catch (ex) {
        CR.flash(ex, true);
      }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const batch = document.getElementById("cross-batch").value.trim();
        const out = await CR.get("/api/gate/snapshot?batch_no=" + encodeURIComponent(batch));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        const gate = await CR.get("/api/gate/revert?batch_no=" + encodeURIComponent(batch));
        const gateBox = document.getElementById("revert-gate-box");
        if (gateBox) {
          gateBox.className = gate.allowed ? "flash" : "flash err";
          gateBox.textContent = gate.allowed
            ? "回釜可写轨 · " + gate.track
            : "出库只读轨 · " + gate.reason;
        }
        const readyBox = document.getElementById("readiness-box");
        if (readyBox) CR.renderReadiness(readyBox, out.readiness);
      } catch (ex) {
        CR.flash(ex, true);
      }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try {
        await CR.boot(title);
        await refresh();
      } catch (e) {
        CR.flash(e, true);
      }
    }, 50);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
