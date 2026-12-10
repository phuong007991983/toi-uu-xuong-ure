/** Vẽ biểu đồ xu hướng bằng Apache ECharts (offline, đồng bộ con trỏ, xuất PNG). */
import { esc, nf } from "./format.js";

const _instances = [];

export function disposeCharts() {
  while (_instances.length) {
    const inst = _instances.pop();
    try {
      inst.dispose();
    } catch (_) {}
  }
}

export function renderTrendCharts(container, seriesObj) {
  disposeCharts();
  const times = seriesObj.t || [];
  const names = Object.keys(seriesObj).filter((k) => k !== "t");

  container.innerHTML = names
    .map((name, idx) => {
      const ys = (seriesObj[name] || []).filter((v) => v != null);
      const last = ys.length ? nf(ys[ys.length - 1]) : "–";
      return `<div class="chart">
        <div class="chart-head">
          <div class="t">${esc(name)}</div>
          <div class="s">hiện tại ${last}</div>
        </div>
        <div class="echart-box" id="ec_trend_${idx}"></div>
      </div>`;
    })
    .join("");

  if (typeof window.echarts === "undefined") {
    container.insertAdjacentHTML(
      "afterbegin",
      '<div class="err">Không tải được thư viện ECharts cục bộ (/vendor/echarts.min.js).</div>'
    );
    return;
  }

  const groupId = "ov-trends";
  names.forEach((name, idx) => {
    const el = document.getElementById(`ec_trend_${idx}`);
    if (!el) return;
    const chart = window.echarts.init(el);
    chart.group = groupId;
    const data = seriesObj[name] || [];

    chart.setOption({
      animation: false,
      grid: { left: 52, right: 14, top: 24, bottom: 26 },
      toolbox: {
        right: 6,
        top: -2,
        itemSize: 13,
        feature: {
          saveAsImage: {
            title: "Tải PNG",
            name: name.replace(/[^\w\u00C0-\u024F]+/g, "_"),
            pixelRatio: 2,
          },
        },
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "line" },
        formatter(params) {
          const p = params && params[0];
          if (!p) return "";
          return `${esc(p.axisValue)}<br/><b>${nf(p.value)}</b>`;
        },
      },
      xAxis: {
        type: "category",
        data: times,
        boundaryGap: false,
        axisLabel: { color: "#6b7280", fontSize: 10 },
        axisLine: { lineStyle: { color: "#d1d5db" } },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: "#6b7280", fontSize: 10, formatter: (v) => nf(v) },
        splitLine: { lineStyle: { color: "#eef0f3" } },
      },
      series: [
        {
          name,
          type: "line",
          data,
          showSymbol: false,
          smooth: false,
          lineStyle: { color: "#1f6fb2", width: 2 },
          itemStyle: { color: "#1f6fb2" },
        },
      ],
    });
    _instances.push(chart);
  });

  if (_instances.length > 1) {
    window.echarts.connect(groupId);
  }
}

window.addEventListener("resize", () => {
  _instances.forEach((c) => c.resize());
});
