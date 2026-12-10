import { esc } from './format.js';

export function renderBacklog(data, handlers) {
  const root = document.getElementById('bl-root');
  if (!root) return;

  const s = data.summary || {};
  const items = data.items || [];

  const cards = `
    <div class="cards">
      <div class="card ${s.open_total > 0 ? 'warn' : ''}">
        <div class="v">${s.open_total ?? 0}</div>
        <div class="l">Backlog đang mở</div>
        <div class="n">Có WR/WO: ${s.has_wr ?? 0} · Tồn &gt; 30 ngày: ${s.over_30d ?? 0}</div>
      </div>
      <div class="card ${s.p1 > 0 ? 'warn' : ''}">
        <div class="v">${s.p1 ?? 0}</div>
        <div class="l">Ưu tiên 1 (P1)</div>
        <div class="n">Cần xử lý khẩn</div>
      </div>
      <div class="card">
        <div class="v">${s.p2 ?? 0}</div>
        <div class="l">Ưu tiên 2 (P2)</div>
        <div class="n">Ưu tiên cao</div>
      </div>
      <div class="card">
        <div class="v">${s.p3 ?? 0}</div>
        <div class="l">Ưu tiên 3 (P3)</div>
        <div class="n">Theo dõi / xử lý kế hoạch</div>
      </div>
    </div>
  `;

  const rows = items.length
    ? items.map(it => {
        const done = it.status === 'Hoàn thành';
        const pCls = it.priority === 'P1' ? 'bad-txt' : (it.priority === 'P2' ? 'warn' : 'ok');
        return `<tr style="${done ? 'opacity:0.6' : ''}">
          <td><span class="badge ${pCls}">${esc(it.priority)}</span></td>
          <td><b>${esc(it.equipment)}</b></td>
          <td>${esc(it.area)}</td>
          <td>${esc(it.description)}${it.note ? `<br><small class="muted">Ghi chú: ${esc(it.note)}</small>` : ''}</td>
          <td>${esc(it.workshop)}</td>
          <td>${esc(it.work_type)}</td>
          <td>${esc(it.wr_no || '–')}</td>
          <td>${esc(it.created_date)}</td>
          <td class="num">${it.age_days}</td>
          <td><span class="badge ${done ? 'ok' : 'warn'}">${esc(it.status)}</span></td>
          <td style="white-space:nowrap">
            <button type="button" class="pill-btn" data-toggle="${it.id}" data-done="${done ? '1' : '0'}" style="font-size:12px">
              ${done ? 'Mở lại' : 'Hoàn thành'}
            </button>
            <button type="button" class="pill-btn" data-del="${it.id}" style="font-size:12px">Xóa</button>
          </td>
        </tr>`;
      }).join('')
    : '<tr><td colspan="11" class="muted">Chưa có hạng mục Backlog / Tồn đọng nào.</td></tr>';

  root.innerHTML = `
    ${cards}

    <div class="panel" style="margin-top:14px">
      <h3 style="margin:0 0 10px">Thêm tồn đọng / Backlog mới (tự động đổ vào báo cáo E-report)</h3>
      <form id="bl-form" class="custom" style="margin:0;flex-wrap:wrap;gap:10px">
        <div><label>Thiết bị *</label><input id="bl-eq" required placeholder="VD: P06206A"></div>
        <div>
          <label>Ưu tiên</label>
          <select id="bl-prio">
            <option value="P1">P1 – Khẩn</option>
            <option value="P2" selected>P2 – Cao</option>
            <option value="P3">P3 – Thường</option>
          </select>
        </div>
        <div>
          <label>Khu vực</label>
          <select id="bl-area">
            <option>Tổng hợp – Thu hồi</option>
            <option>Tạo hạt</option>
            <option>Máy nén</option>
            <option>Chân không – XLN</option>
            <option>Khác</option>
          </select>
        </div>
        <div>
          <label>Xưởng BD</label>
          <select id="bl-ws">
            <option>Cơ khí</option>
            <option>Điện</option>
            <option>ĐK</option>
            <option>Vận hành</option>
            <option>Khác</option>
          </select>
        </div>
        <div>
          <label>Loại CV</label>
          <select id="bl-type">
            <option>Xử lý online</option>
            <option>Xử lý 24h</option>
            <option>Theo dõi</option>
            <option>Dừng máy</option>
          </select>
        </div>
        <div><label>Số WR/WO</label><input id="bl-wr" placeholder="VD: 2000012512"></div>
        <div><label>Ngày phát sinh</label><input type="date" id="bl-date"></div>
        <div style="flex:1;min-width:260px"><label>Hiện tượng / Nội dung *</label><input id="bl-desc" required placeholder="Mô tả ngắn gọn hiện tượng / yêu cầu xử lý"></div>
        <div><label>&nbsp;</label><button type="submit" class="go" style="width:auto">+ Thêm tồn đọng</button></div>
      </form>
    </div>

    <div class="panel" style="margin-top:14px">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px">
        <h3 style="margin:0">Danh sách Backlog / Tồn đọng</h3>
        <label>Hiển thị:
          <select id="bl-filter">
            <option value="open" ${data.filter === 'open' ? 'selected' : ''}>Chỉ đang mở</option>
            <option value="all" ${data.filter === 'all' ? 'selected' : ''}>Tất cả (kể cả hoàn thành)</option>
          </select>
        </label>
      </div>
      <table>
        <thead>
          <tr>
            <th>ƯT</th><th>Thiết bị</th><th>Khu vực</th><th>Hiện tượng / Nội dung</th>
            <th>Xưởng BD</th><th>Loại CV</th><th>Số WR</th><th>Ngày PS</th>
            <th class="num">Ngày tồn</th><th>Trạng thái</th><th>Thao tác</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;

  const dateEl = document.getElementById('bl-date');
  if (dateEl && !dateEl.value) dateEl.valueAsDate = new Date();

  document.getElementById('bl-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    handlers.onAdd({
      equipment: document.getElementById('bl-eq').value,
      priority: document.getElementById('bl-prio').value,
      area: document.getElementById('bl-area').value,
      workshop: document.getElementById('bl-ws').value,
      work_type: document.getElementById('bl-type').value,
      wr_no: document.getElementById('bl-wr').value,
      created_date: document.getElementById('bl-date').value || null,
      description: document.getElementById('bl-desc').value,
    });
  });

  document.getElementById('bl-filter')?.addEventListener('change', (e) => {
    handlers.onFilter(e.target.value);
  });

  root.querySelectorAll('button[data-toggle]').forEach(btn => {
    btn.onclick = () => {
      const id = Number(btn.dataset.toggle);
      const isDone = btn.dataset.done === '1';
      handlers.onToggle(id, isDone ? 'Đang mở' : 'Hoàn thành');
    };
  });

  root.querySelectorAll('button[data-del]').forEach(btn => {
    btn.onclick = () => {
      if (window.confirm('Xóa hạng mục tồn đọng này?')) {
        handlers.onDelete(Number(btn.dataset.del));
      }
    };
  });
}
