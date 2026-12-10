/** Biểu đồ trực quan hóa G1 bằng Apache ECharts: Heatmap độ lệch, Cửa sổ vận hành và Sankey. */
import { esc, nf } from "./format.js";

const _visCharts = {};

function initBox(key, el) {
  if (_visCharts[key]) {
    try {
      _visCharts[key].dispose();
    } catch (_) {}
  }
  if (!el || typeof window.echarts === "undefined") return null;
  const ch = window.echarts.init(el);
  _visCharts[key] = ch;
  return ch;
}

export function renderHeatmap(el, hm) {
  if (!hm || !hm.tags || !hm.tags.length) {
    el.innerHTML = '<div class="muted">Không có dữ liệu bản đồ nhiệt.</div>';
    return;
  }
  const ch = initBox("heatmap", el);
  if (!ch) return;

  ch.setOption({
    animation: false,
    grid: { left: 195, right: 20, top: 28, bottom: 52 },
    toolbox: {
      right: 10,
      top: 0,
      itemSize: 13,
      feature: { saveAsImage: { title: "Tải PNG", name: "ban_do_nhiet_lech", pixelRatio: 2 } },
    },
    tooltip: {
      position: "top",
      formatter(p) {
        const [xi, yi, z] = p.value || [];
        const zTxt = z == null ? "–" : `${z > 0 ? "+" : ""}${nf(z, 2)} σ`;
        return `${esc(hm.tags[yi])}<br/>${esc(hm.times[xi])}: <b>${zTxt}</b>`;
      },
    },
    xAxis: {
      type: "category",
      data: hm.times,
      axisLabel: { fontSize: 10, color: "#6b7280" },
    },
    yAxis: {
      type: "category",
      data: hm.tags,
      axisLabel: { fontSize: 10.5, color: "#374151" },
    },
    visualMap: {
      min: -4,
      max: 4,
      calculable: false,
      orient: "horizontal",
      left: "center",
      bottom: 4,
      itemWidth: 12,
      itemHeight: 160,
      text: ["+4σ (cao)", "-4σ (thấp)"],
      textStyle: { fontSize: 10, color: "#6b7280" },
      inRange: {
        color: ["#dc2626", "#ea580c", "#f59e0b", "#e5e7eb", "#f59e0b", "#ea580c", "#dc2626"],
      },
    },
    series: [
      {
        name: "Độ lệch chuẩn hóa",
        type: "heatmap",
        data: hm.data,
        emphasis: { itemStyle: { borderColor: "#111827", borderWidth: 1 } },
      },
    ],
  });
}

export function renderOperatingWindows(el, windows) {
  if (!windows || !windows.length) {
    el.innerHTML = '<div class="muted">Chưa có tag nào cấu hình giới hạn lo/hi.</div>';
    return;
  }

  const rows = windows
    .map((w) => {
      const vals = [w.v, w.lo, w.hi, w.p10, w.p90].filter((x) => x != null);
      let minV = Math.min(...vals);
      let maxV = Math.max(...vals);
      if (maxV === minV) {
        minV -= 1;
        maxV += 1;
      }
      const pad = (maxV - minV) * 0.15;
      minV -= pad;
      maxV += pad;
      const pos = (x) => Math.max(0, Math.min(100, ((x - minV) / (maxV - minV)) * 100));

      const loP = w.lo != null ? pos(w.lo) : 0;
      const hiP = w.hi != null ? pos(w.hi) : 100;
      const p10P = w.p10 != null ? pos(w.p10) : null;
      const p90P = w.p90 != null ? pos(w.p90) : null;
      const curP = w.v != null ? pos(w.v) : null;

      return `<div class="ow-row">
        <div class="ow-label">
          <b>${esc(w.tag)}</b> <span class="muted">${esc(w.desc)}</span>
        </div>
        <div class="ow-track">
          <div class="ow-limit" style="left:${loP}%;width:${Math.max(2, hiP - loP)}%" title="Dải giới hạn lo–hi"></div>
          ${
            p10P != null && p90P != null
              ? `<div class="ow-ref" style="left:${p10P}%;width:${Math.max(2, p90P - p10P)}%" title="Vùng tham chiếu P10–P90 ổn định"></div>`
              : ""
          }
          ${curP != null ? `<div class="ow-dot sev-${esc(w.severity)}" style="left:${curP}%" title="Hiện tại: ${nf(w.v)} ${esc(w.unit)}"></div>` : ""}
        </div>
        <div class="ow-val">
          <b>${nf(w.v)}</b> <span class="muted">${esc(w.unit)}</span>
          <div class="muted" style="font-size:11px">${w.lo != null ? "≥" + nf(w.lo) : ""} ${w.hi != null ? "≤" + nf(w.hi) : ""}</div>
        </div>
      </div>`;
    })
    .join("");

  el.innerHTML = `<div class="ow-list">${rows}</div>
    <div class="muted" style="margin-top:6px">
      Thanh xám nhạt: dải giới hạn tạm (lo–hi) · Thanh xanh nhạt: dải P10–P90 ổn định · Chấm tròn: giá trị hiện tại.
    </div>`;
}

export function renderSankey(el, sankey) {
  if (!sankey || !sankey.nodes || !sankey.nodes.length) {
    el.innerHTML = '<div class="muted">Xưởng không chạy trong khoảng thời gian này để vẽ Sankey.</div>';
    return;
  }
  const ch = initBox("sankey", el);
  if (!ch) return;

  ch.setOption({
    animation: false,
    toolbox: {
      right: 10,
      top: 0,
      itemSize: 13,
      feature: { saveAsImage: { title: "Tải PNG", name: "sankey_can_bang", pixelRatio: 2 } },
    },
    tooltip: {
      trigger: "item",
      formatter(p) {
        if (p.dataType === "edge") {
          return `${esc(p.data.source)} → ${esc(p.data.target)}<br/><b>${nf(p.data.value, 1)} t/h</b>`;
        }
        return `${esc(p.name)}: <b>${nf(p.value, 1)} t/h</b>`;
      },
    },
    series: [
      {
        type: "sankey",
        left: 16,
        right: 150,
        top: 24,
        bottom: 16,
        emphasis: { focus: "adjacency" },
        data: sankey.nodes,
        links: sankey.links,
        lineStyle: { color: "gradient", curveness: 0.45 },
        label: { color: "#1f2937", fontSize: 12 },
      },
    ],
  });
}

window.addEventListener("resize", () => {
  Object.values(_visCharts).forEach((c) => {
    try {
      c.resize();
    } catch (_) {}
  });
});
