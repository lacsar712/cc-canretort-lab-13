/* 罐头杀菌釜台 · 出库合格单 */
(function () {
  const api = "/api/certificates";
  const title = "出库合格单";
  async function refresh() {
    const rows = await CR.get(api);
    CR.renderTable(
      document.getElementById("data-table"),
      rows.items || [],
      ["id", "cert_no", "batch_no", "f0_ref", "status", "note"]
    );
    const sum = await CR.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  async function showDetail(itemId) {
    const out = await CR.get(api + "/" + itemId);
    document.getElementById("detail-box").textContent = JSON.stringify(out, null, 2);
    const flag = (out.item || {}).outbound_flag || {};
    const banner = document.getElementById("flag-banner");
    if (banner) {
      if (flag.readonly) {
        banner.className = "flash err";
        banner.textContent = "出库旗只读：合格单" + (flag.cert_no || "") + "已签发，禁回改状态";
      } else {
        banner.className = "flash";
        banner.textContent = "出库旗可写：" + (flag.status || "") + "（未签发）";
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
