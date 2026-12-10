import { nf as fmt, esc } from './format.js';

export function renderOptimize(data) {
  const root = document.getElementById('opt-root');
  if (!root) return;

  const params = data.params || [];
  const sugs = data.suggestions || [];

  const summaryCards = `
    <div class="cards">
      <div class="card">
        <div class="v">${fmt(data.current_steam_spec, 3)} <small style="font-size:13px">t/t</small></div>
        <div class="l">Hơi stripper / tấn urê hiện tại</div>
        <div class="n">Trên cửa sổ ${esc(data.hours)} giờ</div>
      </div>
      <div class="card">
        <div class="v">${fmt(data.best_steam_spec, 3)} <small style="font-size:13px">t/t</small></div>
        <div class="l">Vùng tốt nhất (top 10% giờ ổn định)</div>
        <div class="n">${esc(data.n_best)} / ${esc(data.n_steady)} giờ ổn định</div>
      </div>
      <div class="card">
        <div class="v">${fmt(data.saving_potential_pct, 1)} <small style="font-size:13px">%</small></div>
        <div class="l">Tiềm năng tiết kiệm hơi stripper</div>
        <div class="n">So sánh hiện tại với top 10% lịch sử</div>
      </div>
    </div>
  `;

  const sugHtml = sugs.length
    ? sugs.map(s => `
        <div class="warn" style="margin-bottom:8px">
          <b>${esc(s.tag)} – ${esc(s.desc)}</b>: <strong>${esc(s.direction)}</strong><br>
          <span>${esc(s.evidence)}</span><br>
          <small class="muted">${esc(s.note)}</small>
        </div>`).join('')
    : '<div>Tất cả thông số chính đang nằm trong vùng vận hành tốt nhất (P10–P90).</div>';

  const rows = params.map(p => {
    const cls = p.status === 'ok' ? 'ok' : (p.status === 'unknown' ? '' : 'warn');
    return `<tr>
      <td><b>${esc(p.tag)}</b></td>
      <td>${esc(p.desc)}</td>
      <td class="num">${fmt(p.current, 2)} ${esc(p.unit)}</td>
      <td class="num">${fmt(p.p10, 2)} – ${fmt(p.p90, 2)}</td>
      <td class="num">${fmt(p.p50, 2)}</td>
      <td><span class="badge ${cls}">${esc(p.direction)}</span></td>
    </tr>`;
  }).join('');

  root.innerHTML = `
    <div class="panel" style="margin-bottom:12px;border-left:4px solid var(--blue)">
      <b>Lưu ý:</b> ${esc(data.disclaimer || 'Tham khảo – Kỹ sư công nghệ quyết định.')}
    </div>
    ${summaryCards}
    <h2 style="margin-top:16px">Gợi ý hướng điều chỉnh (tham khảo – Kỹ sư công nghệ quyết định)</h2>
    <div class="alarms">${sugHtml}</div>
    <h2 style="margin-top:16px">So sánh thông số hiện tại với vùng vận hành tốt nhất (P10 – P90)</h2>
    <div class="panel">
      <table>
        <thead>
          <tr>
            <th>Tag</th><th>Mô tả</th><th class="num">Hiện tại</th>
            <th class="num">Vùng tốt nhất (P10–P90)</th><th class="num">Trung vị (P50)</th><th>Trạng thái</th>
          </tr>
        </thead>
        <tbody>${rows || '<tr><td colspan="6" class="muted">Chưa đủ dữ liệu ổn định để đối chuẩn.</td></tr>'}</tbody>
      </table>
    </div>
  `;
}
