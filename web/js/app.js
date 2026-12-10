/** Ứng dụng chính – điều phối các tab Tổng quan, Báo cáo, Cân bằng và File đã xuất. */
import { apiJson } from "./api.js";
import { renderTrendCharts } from "./charts.js";
import { $, esc, nf } from "./format.js";
import { renderMimic } from "./mimic.js";
import { renderHeatmap, renderOperatingWindows, renderSankey } from "./visuals.js";
import { renderDeep, resizeDeep } from "./deep.js";
import { renderOptimize } from "./optimize.js";
import { renderBacklog } from "./backlog.js";
import { renderConfigView } from "./config_view.js";
import { renderUsers } from "./users.js";

const REPORTS = [
  ["ca", "Báo cáo ca vừa qua", "Ca vừa kết thúc: thông số, sự kiện thiết bị, cảnh báo, phòng thí nghiệm."],
  ["ngay", "Báo cáo vận hành ngày", "Ngày vận hành trước (06h – 06h), chia theo ca."],
  ["ereport_ngay", "Báo cáo ngày (mẫu E-report)", "Theo đúng bố cục E-report Đạm Cà Mau: Sản lượng 7 ngày, tiêu hao vs định mức, nhân sự ca."],
  ["cn_ngay", "Đánh giá công nghệ ngày", "So với ngày trước đó: chỉ số công nghệ, cân bằng vật chất, N/C, H/C."],
  ["cn_tuan", "Đánh giá công nghệ tuần", "7 ngày gần nhất so với 7 ngày trước đó."],
  ["cn_thang", "Đánh giá công nghệ tháng", "Tháng trước so với tháng liền trước."],
  ["sau_su_co", "Đánh giá sau sự cố", "Tự tìm lần mất CO₂ gần nhất (10 ngày), so sánh trước / sau, sản lượng hụt."],
  ["dieu_tra", "Điều tra sự cố", "Tự tìm lần mất CO₂ gần nhất (7 ngày), quét trạng thái động cơ toàn nhà máy."],
];

let OV_DATE = null;

function relBadge(rel) {
  if (!rel) return "";
  const cls = rel.level === "Thấp" ? "low" : rel.level === "Khá" ? "mid" : "";
  const tip = rel.issues && rel.issues.length ? rel.issues.join("; ") : `Độ tin cậy số liệu: ${rel.score}%`;
  return `<span class="rel-badge ${cls}" title="${esc(tip)}">${esc(rel.level)} ${nf(rel.score, 0)}%</span>`;
}

async function loadStatus() {
  try {
    const s = await apiJson("/api/status");
    $("#mode").textContent = (s.ok ? "● " : "✕ ") + s.mode;
    $("#mode").className = "pill" + (s.ok ? "" : " bad");
    $("#mode").title = s.error || s.server;
  } catch (_) {
    $("#mode").textContent = "✕ mất kết nối app";
    $("#mode").className = "pill bad";
  }
}

async function loadOverview() {
  try {
    $("#ovmsg").textContent = "Đang đọc PI…";
    const hours = Number($("#ovHours")?.value || 48);
    const qStr = OV_DATE ? "?date=" + OV_DATE : "?hours=" + hours;
    const [d, vis] = await Promise.all([
      apiJson("/api/overview" + qStr),
      apiJson("/api/visuals" + qStr),
    ]);
    $("#ovmsg").textContent = "";
    $("#upd").textContent = (OV_DATE ? "Số liệu đến " : "Cập nhật ") + d.updated;
    if (d.state) {
      $("#statePill").textContent = "Trạng thái: " + d.state;
      $("#statePill").style.display = "inline-block";
    }
    $("#ovLabel").textContent = d.label;
    $("#trendTitle").textContent = "Xu hướng " + d.span + " (trung bình giờ – ECharts)";

    const k = d.kpi;
    const lab = k.lab || {};
    const q = k.quality || {};
    const rel = d.reliability || {};
    const load = k.co2_ref ? (100 * k.co2) / k.co2_ref : null;

    const cards = [
      [nf(k.co2, 0), "CO₂ vào R06101 (Nm³/h)", load ? `${nf(load, 1)} % so với P90 ${d.span}` : "", false, rel.co2],
      [nf(k.nh3co2, 3), "NH₃/CO₂ cấp 06FFI1006", "mol/mol", false, rel.nh3co2],
      [nf(k.prod, 1), "Sản phẩm 07WI2631 (t/h)", `${k.prod_hours} giờ: ${nf(k.prod_sum24, 0)} t`, false, rel.prod],
      [nf(k.steam, 3), "Hơi stripper / CO₂", "kg/Nm³", false, rel.steam],
      [nf(k.eff, 1) + " %", "CO₂ → sản phẩm", "so với lý thuyết", false, rel.eff],
      [nf(k.meter, 0) + " %", "07FI2601 / 06FI1057", "bình thường ≈ 97 %", k.meter != null && Math.abs(k.meter - 97) > 8, rel.meter],
      [nf(lab["N/C"], 2), "N/C ra reactor", lab["Thời điểm"] ? "mẫu " + lab["Thời điểm"] : "chưa có mẫu", lab["N/C"] != null && lab["N/C"] < 3.0, null],
      [nf(lab["Chuyển hóa CO₂ (%)"], 1) + " %", "Chuyển hóa CO₂ reactor", "H/C " + nf(lab["H/C"], 2), false, null],
      [q["product.moisture"] ? nf(q["product.moisture"].v, 3) + " %" : "–", "Ẩm sản phẩm", q["product.moisture"] ? "mẫu " + q["product.moisture"].t : "", false, null],
      [q["melt.urea"] ? nf(q["melt.urea"].v, 2) + " %" : "–", "Urê dịch sang tạo hạt", q["melt.urea"] ? "mẫu " + q["melt.urea"].t : "", q["melt.urea"] && q["melt.urea"].v < 96, null],
    ];

    $("#cards").innerHTML = cards
      .map(
        (c) => `<div class="card ${c[3] ? "warn" : ""}">
          ${relBadge(c[4])}
          <div class="v">${c[0]}</div>
          <div class="l">${c[1]}</div>
          <div class="n">${c[2]}</div>
        </div>`
      )
      .join("");

    $("#alarms").innerHTML = d.alarms.length
      ? d.alarms
          .map(
            (a, idx) =>
              `<div class="${esc(a.level)}" style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <span><b>${esc(a.level)}</b>${esc(a.area)} · ${esc(a.text)}${
                  a.since ? ` <span class="muted">(từ ${esc(a.since)})</span>` : ""
                }</span>
                <button type="button" class="pill-btn tv-hide" data-ack="${idx}" style="font-size:12px">Ghi nhật ký</button>
              </div>`
          )
          .join("")
      : "<div>Không có cảnh báo.</div>";

    document.querySelectorAll("#alarms button[data-ack]").forEach((btn) => {
      btn.onclick = async () => {
        const a = d.alarms[Number(btn.dataset.ack)];
        const cause = window.prompt(`Nguyên nhân (${a.area} - ${a.text}):`, "") ?? "";
        const action = window.prompt("Hành động đã/đang thực hiện:", "") ?? "";
        const engineer = window.prompt("Kỹ sư ghi nhận:", "") ?? "";
        try {
          await apiJson("/api/alarms/log", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              area: a.area, level: a.level, alarm_text: a.text,
              status: "Đã xem", cause, action, engineer,
            }),
          });
          btn.textContent = "✓ Đã ghi";
          btn.disabled = true;
        } catch (e) {
          alert("Không ghi được nhật ký: " + e.message);
        }
      };
    });

    $("#sug").innerHTML = d.suggest.length
      ? `<h2>Gợi ý vận hành (tham khảo – Kỹ sư công nghệ quyết định)</h2><div class="alarms">${d.suggest
          .map((s) => `<div>${esc(s)}</div>`)
          .join("")}</div>`
      : "";

    renderMimic($("#mimicBox"), vis.mimic, vis.times);
    renderHeatmap($("#heatmapBox"), vis.heatmap);
    renderOperatingWindows($("#windowBox"), vis.windows);
    renderTrendCharts($("#charts"), d.series);

    $("#groups").innerHTML = Object.entries(d.groups)
      .map(
        ([g, rows]) => `<div><h2 style="margin-top:0">${esc(g)}</h2><table>
        <tr><th>Tag</th><th>Thông số</th><th>${OV_DATE ? "Cuối kỳ" : "Hiện tại"}</th><th>TB ${esc(d.span)}</th><th>Giới hạn</th></tr>
        ${rows
          .map(
            (r) => `<tr class="${r.bad ? "bad" : ""}"><td>${esc(r.tag)}</td><td>${esc(r.desc)} <span class="muted">${esc(r.unit)}</span></td>
          <td class="num">${nf(r.v)}</td><td class="num">${nf(r.avg)}</td><td class="muted">${r.lo != null ? "≥ " + nf(r.lo) : ""} ${
              r.hi != null ? "≤ " + nf(r.hi) : ""
            }</td></tr>`
          )
          .join("")}
        </table></div>`
      )
      .join("");
  } catch (e) {
    $("#ovmsg").innerHTML = `<span class="err">${esc(e.message)}</span>`;
  }
}

async function runReport(kind, btn, out, body) {
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = "Đang tạo…";
  out.innerHTML = '<span class="muted">Đang đọc PI và dựng báo cáo…</span>';
  try {
    const d = await apiJson("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, ...body }),
    });
    out.innerHTML =
      d.files
        .map((f) => `<a href="/files/${encodeURIComponent(f)}">${f.endsWith(".pdf") ? "PDF" : "Word"}</a>`)
        .join("") + `<span class="muted">${d.seconds} giây</span>`;
  } catch (e) {
    out.innerHTML = `<span class="err">${esc(e.message)}</span>`;
  }
  btn.disabled = false;
  btn.textContent = old;
}

async function loadBalance() {
  $("#mbt").innerHTML = '<span class="muted">Đang tính…</span>';
  try {
    const h = $("#mbh").value;
    const [d, vis] = await Promise.all([
      apiJson("/api/balance?hours=" + h),
      apiJson("/api/visuals?hours=" + h),
    ]);
    renderSankey($("#sankeyBox"), vis.sankey);
    $("#mbt").innerHTML = d.rows.length
      ? `<table><tr><th>Dòng</th><th>t/h</th><th>% so với lý thuyết</th></tr>${d.rows
          .map(
            (r) =>
              `<tr><td>${esc(r["Dòng"])}</td><td class="num">${nf(r["t/h"], 1)}</td><td class="num">${
                r["% so với lý thuyết"] != null ? nf(r["% so với lý thuyết"], 1) : ""
              }</td></tr>`
          )
          .join("")}</table>`
      : "Xưởng không chạy trong khoảng này.";
  } catch (e) {
    $("#mbt").innerHTML = `<span class="err">${esc(e.message)}</span>`;
  }
}

async function loadFiles() {
  const d = await apiJson("/api/files");
  $("#flt").innerHTML = d.length
    ? `<table><tr><th>File</th><th>Tạo lúc</th><th>Dung lượng</th></tr>${d
        .map(
          (f) =>
            `<tr><td><a href="/files/${encodeURIComponent(f.name)}">${esc(f.name)}</a></td><td>${esc(f.time)}</td><td class="num">${nf(
              f.size / 1024,
              0
            )} KB</td></tr>`
        )
        .join("")}</table>`
    : '<span class="muted">Chưa có file.</span>';
}

let DEEP_STATE = { tag: "06TI1017", group: "tong_hop" };

async function loadDeep(opts = {}) {
  DEEP_STATE = { ...DEEP_STATE, ...opts };
  const hours = Number($("#dpHours")?.value || 72);
  const msg = $("#dpMsg");
  if (msg) msg.textContent = "Đang phân tích chuyên sâu…";
  try {
    const q = `?hours=${hours}&tag=${encodeURIComponent(DEEP_STATE.tag)}&group=${encodeURIComponent(DEEP_STATE.group)}`;
    const d = await apiJson("/api/deep" + q);
    if (msg) msg.textContent = "Cập nhật " + (d.updated || "");
    renderDeep(d, (next) => loadDeep(next));
  } catch (e) {
    if (msg) msg.textContent = "Lỗi: " + e.message;
  }
}

async function loadOptimize() {
  const hours = Number($("#opHours")?.value || 168);
  const msg = $("#opMsg");
  if (msg) msg.textContent = "Đang tính đối chuẩn lịch sử…";
  try {
    const d = await apiJson(`/api/optimize?hours=${hours}`);
    if (msg) msg.textContent = "Cập nhật " + (d.updated || "");
    renderOptimize(d);
  } catch (e) {
    if (msg) msg.textContent = "Lỗi: " + e.message;
  }
}

let BL_FILTER = "open";

async function loadBacklog(filter = BL_FILTER) {
  BL_FILTER = filter;
  try {
    const d = await apiJson(`/api/backlog?filter=${encodeURIComponent(BL_FILTER)}`);
    renderBacklog(d, {
      onFilter: (f) => loadBacklog(f),
      onAdd: async (payload) => {
        await apiJson("/api/backlog", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        loadBacklog();
      },
      onToggle: async (id, status) => {
        await apiJson(`/api/backlog/${id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status }),
        });
        loadBacklog();
      },
      onDelete: async (id) => {
        await apiJson(`/api/backlog/${id}`, { method: "DELETE" });
        loadBacklog();
      },
    });
  } catch (e) {
    const r = $("#bl-root");
    if (r) r.textContent = "Lỗi tải Backlog: " + e.message;
  }
}

let CURRENT_USER = null;

async function loadUsers() {
  try {
    const d = await apiJson("/api/users");
    renderUsers(d.users || [], CURRENT_USER, {
      onCreate: async (payload) => {
        await apiJson("/api/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        loadUsers();
      },
      onUpdate: async (id, payload) => {
        await apiJson(`/api/users/${id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        loadUsers();
      },
      onDelete: async (id) => {
        await apiJson(`/api/users/${id}`, { method: "DELETE" });
        loadUsers();
      },
    });
  } catch (e) {
    const r = $("#us-root");
    if (r) r.textContent = "Lỗi tải tài khoản: " + e.message;
  }
}

function applyAuthUI(user) {
  CURRENT_USER = user;
  const ov = $("#loginOverlay");
  if (!user) {
    if (ov) ov.style.display = "flex";
    $("#userPill").style.display = "none";
    $("#btnChgPw").style.display = "none";
    $("#btnLogout").style.display = "none";
    $("#navUsers").style.display = "none";
    return;
  }
  if (ov) ov.style.display = "none";
  $("#userPill").textContent = "👤 " + user.username + (user.role === "admin" ? " (Admin)" : "");
  $("#userPill").style.display = "inline-block";
  $("#btnChgPw").style.display = "inline-block";
  $("#btnLogout").style.display = "inline-block";
  $("#navUsers").style.display = user.role === "admin" ? "inline-block" : "none";
}

async function checkAuthAndStart() {
  const me = await apiJson("/api/auth/me");
  if (me.authenticated && me.user) {
    applyAuthUI(me.user);
    loadOverview();
  } else {
    applyAuthUI(null);
  }
}

async function loadConfig() {
  try {
    const d = await apiJson("/api/config");
    renderConfigView(d);
  } catch (e) {
    const r = $("#cfg-root");
    if (r) r.textContent = "Lỗi tải cấu hình: " + e.message;
  }
}

function init() {
  document.querySelectorAll("nav button").forEach((b) => {
    b.onclick = () => {
      document.querySelectorAll("nav button, .tab").forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      $("#" + b.dataset.tab).classList.add("on");
      if (b.dataset.tab === "dp") loadDeep();
      if (b.dataset.tab === "op") loadOptimize();
      if (b.dataset.tab === "bl") loadBacklog();
      if (b.dataset.tab === "mb") loadBalance();
      if (b.dataset.tab === "fl") loadFiles();
      if (b.dataset.tab === "cf") loadConfig();
      if (b.dataset.tab === "us") loadUsers();
      setTimeout(() => { resizeDeep(); }, 80);
    };
  });
  $("#dpReload") && ($("#dpReload").onclick = () => loadDeep());
  $("#dpHours") && ($("#dpHours").onchange = () => loadDeep());
  $("#opReload") && ($("#opReload").onclick = () => loadOptimize());
  $("#opHours") && ($("#opHours").onchange = () => loadOptimize());

  $("#repcards").innerHTML = REPORTS.map(
    ([k, t, p]) => `<div class="card"><h3>${t}</h3><p>${p}</p>
      <button class="go" data-k="${k}">Tạo báo cáo</button><div class="res" id="r_${k}"></div></div>`
  ).join("");
  $("#ck").innerHTML = REPORTS.map(([k, t]) => `<option value="${k}">${t}</option>`).join("");
  document.querySelectorAll("#repcards button").forEach((b) => {
    b.onclick = () => runReport(b.dataset.k, b, $("#r_" + b.dataset.k), {});
  });
  $("#cgo").onclick = () =>
    runReport($("#ck").value, $("#cgo"), $("#cres"), { start: $("#cs").value || null, end: $("#ce").value || null });

  $("#mbh").onchange = loadBalance;
  $("#ovHours").onchange = () => {
    OV_DATE = null;
    loadOverview();
  };
  $("#btnTv").onclick = () => {
    const on = document.body.classList.toggle("tv-mode");
    $("#btnTv").textContent = on ? "Thoát màn hình lớn" : "Màn hình lớn";
    window.dispatchEvent(new Event("resize"));
  };
  $("#ovDate").valueAsDate = new Date(Date.now() - 86400000);
  $("#btnNow").onclick = () => {
    OV_DATE = null;
    loadOverview();
  };
  $("#btnDay").onclick = () => {
    if ($("#ovDate").value) {
      OV_DATE = $("#ovDate").value;
      loadOverview();
    }
  };

  $("#loginForm").onsubmit = async (e) => {
    e.preventDefault();
    $("#lgErr").textContent = "";
    try {
      const r = await apiJson("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#lgUser").value, password: $("#lgPass").value }),
      });
      $("#lgPass").value = "";
      applyAuthUI(r.user);
      loadOverview();
    } catch (err) {
      $("#lgErr").textContent = err.message || "Đăng nhập thất bại.";
    }
  };
  $("#btnLogout").onclick = async () => {
    await apiJson("/api/auth/logout", { method: "POST" });
    applyAuthUI(null);
  };
  $("#btnChgPw").onclick = async () => {
    const old_password = window.prompt("Nhập mật khẩu hiện tại:");
    if (!old_password) return;
    const new_password = window.prompt("Nhập mật khẩu mới (tối thiểu 4 ký tự):");
    if (!new_password) return;
    try {
      await apiJson("/api/auth/change-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password, new_password }),
      });
      alert("Đã đổi mật khẩu thành công.");
    } catch (err) {
      alert("Lỗi: " + err.message);
    }
  };

  loadStatus();
  checkAuthAndStart();
  setInterval(loadStatus, 60000);
  setInterval(() => {
    if (CURRENT_USER && !OV_DATE) loadOverview();
  }, 120000);
}

init();
