import { nf as fmt, esc } from './format.js';

let _spcChart = null;
let _pcaChart = null;
let _contribChart = null;

function isDark() {
  return document.body.classList.contains('tv-mode');
}

function axisStyle() {
  const dark = isDark();
  return {
    textColor: dark ? '#cbd5e1' : '#475569',
    splitLine: dark ? '#1e293b' : '#e2e8f0',
  };
}

export function renderDeep(data, onReload) {
  const root = document.getElementById('deep-root');
  if (!root) return;

  const specList = Array.isArray(data.kpis?.specific) ? data.kpis.specific : [];
  const syn = data.kpis?.synthesis || {};
  const oee = data.kpis?.oee || {};
  const cgap = data.kpis?.carbon_gap || [];

  const kpiCards = [
    ...specList.map(x => ({
      name: x.name,
      val: x.value,
      unit: x.unit,
      formula: `${x.formula}${x.note ? ' · ' + x.note : ''}`,
    })),
    {
      name: syn.name || 'Tiếp cận cân bằng tổng hợp (ước tính)',
      val: syn.approach_pct,
      unit: '%',
      formula: syn.formula || 'Ước tính theo tương quan Inoue (1972).',
    },
    {
      name: 'OEE xưởng (ước tính)',
      val: oee.oee,
      unit: '%',
      formula: `Khả dụng=${fmt(oee.availability, 1)}% × Tải=${fmt(oee.performance, 1)}% × Chất lượng=${fmt(oee.quality, 1)}%`,
    },
  ];

  const tagOpts = (data.available_tags || [])
    .map(t => `<option value="${esc(t.tag)}" ${t.tag === data.tag ? 'selected' : ''}>${esc(t.tag)} – ${esc(t.desc)}</option>`)
    .join('');

  const grpOpts = (data.available_groups || [])
    .map(g => `<option value="${esc(g.key)}" ${g.key === data.group ? 'selected' : ''}>${esc(g.name)}</option>`)
    .join('');

  const gapRows = cgap.length
    ? cgap.map(r => `<tr>
        <td>${esc(r.date)}</td>
        <td class="num">${fmt(r.theo_tph, 2)}</td>
        <td class="num">${fmt(r.prod_tph, 2)}</td>
        <td class="num ${r.flag_meter ? 'bad-txt' : ''}">${fmt(r.gap_pct, 2)}%</td>
        <td>${r.flag_meter ? '<span class="badge warn">Cần kiểm tra đồng hồ</span>' : '<span class="badge ok">Bình thường</span>'}</td>
      </tr>`).join('')
    : '<tr><td colspan="5" class="muted">Chưa đủ dữ liệu chạy máy để tính chênh lệch carbon theo ngày.</td></tr>';

  const spc = data.spc || {};
  const violHtml = (spc.violations && spc.violations.length)
    ? spc.violations.slice(-6).map(v => `<span class="badge warn">${esc((v.rules || []).join(', '))}: ${esc(v.time)} (${fmt(v.value, 2)})</span>`).join(' ')
    : '<span class="badge ok">Không có vi phạm quy tắc Western Electric / EWMA / CUSUM</span>';

  root.innerHTML = `
    <div class="cards">
      ${kpiCards.map(c => `
        <div class="card" title="${esc(c.formula)}">
          <div class="v">${fmt(c.val, 2)} <small style="font-size:13px">${esc(c.unit || '')}</small></div>
          <div class="l">${esc(c.name)}</div>
          <div class="n">${esc(c.formula)}</div>
        </div>`).join('')}
    </div>

    <div class="panel" style="margin-top:14px">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">
        <h3 style="margin:0">Biểu đồ kiểm soát thống kê (SPC – Shewhart ±3σ &amp; EWMA)</h3>
        <label>Chọn tag: <select id="deep-spc-tag">${tagOpts}</select></label>
      </div>
      <div style="margin-bottom:8px;display:flex;flex-wrap:wrap;gap:6px">${violHtml}</div>
      <div id="deep-spc-chart" style="width:100%;height:320px"></div>
    </div>

    <div class="grid2" style="margin-top:14px">
      <div class="panel">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">
          <h3 style="margin:0">Giám sát đa biến PCA (Hotelling T² &amp; SPE)</h3>
          <label>Cụm: <select id="deep-pca-group">${grpOpts}</select></label>
        </div>
        <div id="deep-pca-chart" style="width:100%;height:300px"></div>
      </div>
      <div class="panel">
        <h3 style="margin:0 0 8px">Đóng góp từng biến vào độ lệch PCA (Contribution)</h3>
        <div id="deep-contrib-chart" style="width:100%;height:300px"></div>
      </div>
    </div>

    <div class="panel" style="margin-top:14px">
      <h3 style="margin:0 0 8px">Khoảng hở cân bằng Carbon theo ngày (CO₂ nạp → Urê sản phẩm)</h3>
      <table>
        <thead>
          <tr>
            <th>Ngày</th><th class="num">Urê lý thuyết (t/h)</th><th class="num">Sản phẩm thực (t/h)</th>
            <th class="num">Khoảng hở (%)</th><th>Đánh giá</th>
          </tr>
        </thead>
        <tbody>${gapRows}</tbody>
      </table>
    </div>
  `;

  document.getElementById('deep-spc-tag')?.addEventListener('change', (e) => {
    onReload({ tag: e.target.value, group: document.getElementById('deep-pca-group')?.value || data.group });
  });
  document.getElementById('deep-pca-group')?.addEventListener('change', (e) => {
    onReload({ tag: document.getElementById('deep-spc-tag')?.value || data.tag, group: e.target.value });
  });

  drawSpc(spc);
  drawPca(data.pca || {});
}

function drawSpc(spc) {
  const el = document.getElementById('deep-spc-chart');
  if (!el || typeof echarts === 'undefined' || !spc.ok) return;
  if (_spcChart) _spcChart.dispose();
  _spcChart = echarts.init(el);
  const st = axisStyle();

  _spcChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { textStyle: { color: st.textColor } },
    grid: { left: 55, right: 24, top: 36, bottom: 32 },
    xAxis: { type: 'category', data: spc.times || [], axisLabel: { color: st.textColor } },
    yAxis: { type: 'value', scale: true, axisLabel: { color: st.textColor }, splitLine: { lineStyle: { color: st.splitLine } } },
    series: [
      {
        name: 'Giá trị đo',
        type: 'line',
        data: spc.values || [],
        symbol: 'circle',
        symbolSize: 4,
        lineStyle: { width: 1.5, color: '#2563eb' },
        markLine: (spc.mu != null) ? {
          silent: true,
          symbol: 'none',
          data: [
            { yAxis: spc.ucl, name: 'UCL (+3σ)', lineStyle: { color: '#dc2626', type: 'dashed' } },
            { yAxis: spc.mu, name: 'CL', lineStyle: { color: '#16a34a', type: 'solid' } },
            { yAxis: spc.lcl, name: 'LCL (-3σ)', lineStyle: { color: '#dc2626', type: 'dashed' } },
          ],
        } : undefined,
      },
      {
        name: 'EWMA',
        type: 'line',
        data: spc.ewma || [],
        symbol: 'none',
        lineStyle: { width: 2, color: '#f59e0b' },
      },
    ],
  });
}

function drawPca(pca) {
  const el = document.getElementById('deep-pca-chart');
  const cel = document.getElementById('deep-contrib-chart');
  if (!el || !cel || typeof echarts === 'undefined' || !pca.ok) return;
  if (_pcaChart) _pcaChart.dispose();
  if (_contribChart) _contribChart.dispose();
  const st = axisStyle();

  _pcaChart = echarts.init(el);
  _pcaChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { textStyle: { color: st.textColor } },
    grid: { left: 50, right: 24, top: 36, bottom: 32 },
    xAxis: { type: 'category', data: pca.times || [], axisLabel: { color: st.textColor } },
    yAxis: { type: 'value', axisLabel: { color: st.textColor }, splitLine: { lineStyle: { color: st.splitLine } } },
    series: [
      {
        name: 'Hotelling T²',
        type: 'line',
        data: pca.t2 || [],
        symbol: 'none',
        lineStyle: { color: '#2563eb', width: 2 },
        markLine: pca.t2_limit ? {
          silent: true, symbol: 'none',
          data: [{ yAxis: pca.t2_limit, name: 'Ngưỡng T²', lineStyle: { color: '#dc2626', type: 'dashed' } }],
        } : undefined,
      },
      {
        name: 'SPE (Q)',
        type: 'line',
        data: pca.spe || [],
        symbol: 'none',
        lineStyle: { color: '#9333ea', width: 2 },
      },
    ],
  });

  const contrib = (pca.contributions || []).slice(0, 8);
  _contribChart = echarts.init(cel);
  _contribChart.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 95, right: 24, top: 20, bottom: 28 },
    xAxis: { type: 'value', axisLabel: { color: st.textColor }, splitLine: { lineStyle: { color: st.splitLine } } },
    yAxis: {
      type: 'category',
      data: contrib.map(c => c.tag).reverse(),
      axisLabel: { color: st.textColor },
    },
    series: [{
      name: 'Đóng góp (%)',
      type: 'bar',
      data: contrib.map(c => c.pct).reverse(),
      itemStyle: { color: '#0ea5e9' },
    }],
  });
}

export function resizeDeep() {
  _spcChart?.resize();
  _pcaChart?.resize();
  _contribChart?.resize();
}
