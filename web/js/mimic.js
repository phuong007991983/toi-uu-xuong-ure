/** Sơ đồ công nghệ động (Mimic) minh họa dây chuyền Xưởng Urê – Tạo hạt.
 *  Bấm vào từng khối thiết bị để xem xu hướng ECharts của các tag thuộc thiết bị đó.
 */
import { esc, nf } from "./format.js";

const SEV_COLOR = {
  normal: "#6b7280",
  watch: "#d97706",
  high: "#ea580c",
  critical: "#dc2626",
};

const SEV_LABEL = {
  normal: "Bình thường",
  watch: "Theo dõi",
  high: "Cao",
  critical: "Khẩn",
};

let _drawerCharts = [];

function disposeDrawer() {
  while (_drawerCharts.length) {
    try {
      _drawerCharts.pop().dispose();
    } catch (_) {}
  }
}

export function renderMimic(container, units, times) {
  disposeDrawer();
  if (!units || !units.length) {
    container.innerHTML = '<div class="muted">Không có dữ liệu sơ đồ.</div>';
    return;
  }

  const cardsHtml = units
    .map((u, idx) => {
      const arrow = idx < units.length - 1 ? '<div class="mimic-arrow" aria-hidden="true">→</div>' : "";
      const rows = (u.tags || [])
        .map(
          (t) => `<div class="mimic-row sev-${esc(t.severity)}">
            <span class="m-tag" title="${esc(t.desc)}">${esc(t.tag)}</span>
            <span class="m-val">${nf(t.v)} <small>${esc(t.unit)}</small></span>
          </div>`
        )
        .join("");
      return `<div class="mimic-node sev-${esc(u.severity)}" data-uid="${esc(u.id)}" title="Bấm để xem xu hướng ${esc(u.name)}">
          <div class="mimic-head">
            <span class="mimic-title">${esc(u.name)}</span>
            <span class="mimic-badge sev-${esc(u.severity)}">${SEV_LABEL[u.severity] || ""}</span>
          </div>
          <div class="mimic-sub">${esc(u.subtitle)}</div>
          <div class="mimic-rows">${rows}</div>
        </div>${arrow}`;
    })
    .join("");

  container.innerHTML = `
    <div class="mimic-strip">${cardsHtml}</div>
    <div class="mimic-note muted">
      Sơ đồ minh họa khối công nghệ (cần kỹ sư đối chiếu PFD). Bấm vào từng thiết bị để xem xu hướng chi tiết.
      <span class="legend">
        <i style="background:${SEV_COLOR.normal}"></i> Bình thường
        <i style="background:${SEV_COLOR.watch}"></i> Theo dõi
        <i style="background:${SEV_COLOR.high}"></i> Cao
        <i style="background:${SEV_COLOR.critical}"></i> Khẩn
      </span>
    </div>
    <div id="mimicDrawer" class="mimic-drawer" style="display:none"></div>
  `;

  container.querySelectorAll(".mimic-node").forEach((el) => {
    el.onclick = () => {
      const uid = el.dataset.uid;
      const unit = units.find((x) => x.id === uid);
      if (!unit) return;
      openUnitDrawer(container.querySelector("#mimicDrawer"), unit, times);
    };
  });
}

function openUnitDrawer(drawer, unit, times) {
  disposeDrawer();
  drawer.style.display = "block";
  drawer.innerHTML = `
    <div class="drawer-head">
      <b>Xu hướng thiết bị: ${esc(unit.name)} – ${esc(unit.subtitle)}</b>
      <button type="button" class="btn-close" id="closeDrawer">Đóng ✕</button>
    </div>
    <div class="drawer-charts">
      ${unit.tags
        .map(
          (t, i) => `<div class="chart">
            <div class="chart-head">
              <div class="t">${esc(t.tag)} · ${esc(t.desc)} (${esc(t.unit)})</div>
              <div class="s">hiện tại ${nf(t.v)}</div>
            </div>
            <div class="echart-box" id="ec_mimic_${i}"></div>
          </div>`
        )
        .join("")}
    </div>
  `;
  drawer.querySelector("#closeDrawer").onclick = () => {
    disposeDrawer();
    drawer.style.display = "none";
  };

  if (typeof window.echarts === "undefined") return;
  unit.tags.forEach((t, i) => {
    const box = drawer.querySelector(`#ec_mimic_${i}`);
    if (!box) return;
    const ch = window.echarts.init(box);
    const markLines = [];
    if (t.lo != null) markLines.push({ yAxis: t.lo, name: "Lo", lineStyle: { color: "#ea580c", type: "dashed" } });
    if (t.hi != null) markLines.push({ yAxis: t.hi, name: "Hi", lineStyle: { color: "#dc2626", type: "dashed" } });

    ch.setOption({
      animation: false,
      grid: { left: 52, right: 16, top: 20, bottom: 26 },
      toolbox: { right: 6, top: -4, itemSize: 12, feature: { saveAsImage: { title: "Tải PNG", pixelRatio: 2 } } },
      tooltip: {
        trigger: "axis",
        formatter: (ps) => (ps && ps[0] ? `${esc(ps[0].axisValue)}<br/><b>${nf(ps[0].value)} ${esc(t.unit)}</b>` : ""),
      },
      xAxis: { type: "category", data: times, boundaryGap: false, axisLabel: { fontSize: 10, color: "#6b7280" } },
      yAxis: { type: "value", scale: true, axisLabel: { fontSize: 10, color: "#6b7280", formatter: (v) => nf(v) } },
      series: [
        {
          type: "line",
          data: t.series,
          showSymbol: false,
          lineStyle: { color: SEV_COLOR[t.severity] || "#1f6fb2", width: 2 },
          markLine: markLines.length ? { symbol: "none", data: markLines, label: { formatter: "{b}" } } : undefined,
        },
      ],
    });
    _drawerCharts.push(ch);
  });
}
