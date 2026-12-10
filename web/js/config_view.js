import { esc } from './format.js';

export function renderConfigView(data) {
  const root = document.getElementById('cfg-root');
  if (!root) return;

  const pi = data.pi || {};
  const tags = data.tags || [];

  const rows = tags.map(t => {
    const srcCls = t.nguon === 'SOP' || t.nguon === 'DCS' ? 'ok' : 'warn';
    return `<tr>
      <td><b>${esc(t.tag)}</b></td>
      <td>${esc(t.group_name)}</td>
      <td>${esc(t.desc)}</td>
      <td>${esc(t.unit || '')}</td>
      <td class="num">${t.lo ?? '–'}</td>
      <td class="num">${t.hi ?? '–'}</td>
      <td><span class="badge ${srcCls}">${esc(t.nguon || 'tạm')}</span></td>
    </tr>`;
  }).join('');

  root.innerHTML = `
    <div class="panel" style="margin-bottom:14px">
      <h3 style="margin:0 0 8px">Trạng thái kết nối PI (chỉ đọc)</h3>
      <p style="margin:4px 0">Chế độ hiện tại: <b>${esc(pi.mode)}</b> · Trạng thái: <b>${pi.ok ? 'Kết nối tốt' : 'Mất kết nối'}</b></p>
      <p style="margin:4px 0" class="muted">Máy chủ cấu hình: ${esc(pi.server)} · File giới hạn: <code>config/limits.yaml</code> · File log: <code>logs/app.log</code></p>
    </div>

    <div class="panel">
      <h3 style="margin:0 0 8px">Danh sách tag &amp; giới hạn vận hành (chỉ xem – sửa trong config/tags.yaml và config/limits.yaml)</h3>
      <table>
        <thead>
          <tr>
            <th>Tag PI</th><th>Cụm</th><th>Mô tả</th><th>Đơn vị</th>
            <th class="num">Giới hạn thấp</th><th class="num">Giới hạn cao</th><th>Nguồn giới hạn</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}
