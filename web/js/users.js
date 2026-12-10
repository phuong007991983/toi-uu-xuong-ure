import { esc } from './format.js';

const ROLE_LABELS = {
  admin: 'Admin (Quản trị)',
  user: 'Kỹ sư / Vận hành',
  viewer: 'Chỉ xem',
};

export function renderUsers(users, currentUser, handlers) {
  const root = document.getElementById('us-root');
  if (!root) return;

  const rows = (users || []).map(u => {
    const isSelf = currentUser && u.id === currentUser.id;
    return `<tr style="${u.active ? '' : 'opacity:0.55'}">
      <td><b>${esc(u.username)}</b>${isSelf ? ' <span class="badge ok">Bạn</span>' : ''}</td>
      <td>${esc(u.full_name)}</td>
      <td><span class="badge ${u.role === 'admin' ? 'warn' : 'ok'}">${esc(ROLE_LABELS[u.role] || u.role)}</span></td>
      <td>${u.active ? '<span class="badge ok">Hoạt động</span>' : '<span class="badge warn">Đã khóa</span>'}</td>
      <td>${esc(u.created_at)}</td>
      <td style="white-space:nowrap">
        <button type="button" class="pill-btn" data-reset="${u.id}" data-uname="${esc(u.username)}" style="font-size:12px">Đặt lại MK</button>
        ${isSelf ? '' : `
          <button type="button" class="pill-btn" data-lock="${u.id}" data-act="${u.active ? '1' : '0'}" style="font-size:12px">
            ${u.active ? 'Khóa' : 'Mở khóa'}
          </button>
          <button type="button" class="pill-btn" data-del="${u.id}" data-uname="${esc(u.username)}" style="font-size:12px">Xóa</button>
        `}
      </td>
    </tr>`;
  }).join('');

  root.innerHTML = `
    <div class="panel" style="margin-bottom:14px">
      <h3 style="margin:0 0 10px">Tạo tài khoản mới chia sẻ cho đồng nghiệp</h3>
      <form id="us-form" class="custom" style="margin:0;flex-wrap:wrap;gap:10px">
        <div><label>Tên đăng nhập *</label><input id="us-uname" required minlength="3" placeholder="VD: ktv_ca1"></div>
        <div><label>Họ và tên</label><input id="us-name" placeholder="VD: Nguyễn Văn B"></div>
        <div><label>Mật khẩu *</label><input id="us-pw" type="password" required minlength="4" placeholder="Tối thiểu 4 ký tự"></div>
        <div>
          <label>Vai trò</label>
          <select id="us-role">
            <option value="user" selected>Kỹ sư / Vận hành (Xem + Báo cáo + Backlog)</option>
            <option value="viewer">Chỉ xem (Xem dữ liệu &amp; Báo cáo)</option>
            <option value="admin">Admin (Toàn quyền quản lý tài khoản)</option>
          </select>
        </div>
        <div><label>&nbsp;</label><button type="submit" class="go" style="width:auto">+ Tạo tài khoản</button></div>
      </form>
      <div id="us-msg" class="muted" style="margin-top:8px"></div>
    </div>

    <div class="panel">
      <h3 style="margin:0 0 8px">Danh sách tài khoản (${(users || []).length})</h3>
      <table>
        <thead>
          <tr>
            <th>Tên đăng nhập</th><th>Họ tên</th><th>Vai trò</th><th>Trạng thái</th><th>Ngày tạo</th><th>Thao tác</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;

  document.getElementById('us-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const msg = document.getElementById('us-msg');
    try {
      await handlers.onCreate({
        username: document.getElementById('us-uname').value,
        full_name: document.getElementById('us-name').value,
        password: document.getElementById('us-pw').value,
        role: document.getElementById('us-role').value,
      });
      if (msg) msg.textContent = 'Đã tạo tài khoản thành công.';
    } catch (err) {
      if (msg) msg.textContent = 'Lỗi: ' + err.message;
    }
  });

  root.querySelectorAll('button[data-reset]').forEach(btn => {
    btn.onclick = async () => {
      const pw = window.prompt(`Nhập mật khẩu mới cho "${btn.dataset.uname}" (tối thiểu 4 ký tự):`);
      if (!pw) return;
      await handlers.onUpdate(Number(btn.dataset.reset), { new_password: pw });
    };
  });

  root.querySelectorAll('button[data-lock]').forEach(btn => {
    btn.onclick = async () => {
      const active = btn.dataset.act !== '1';
      await handlers.onUpdate(Number(btn.dataset.lock), { active });
    };
  });

  root.querySelectorAll('button[data-del]').forEach(btn => {
    btn.onclick = async () => {
      if (window.confirm(`Xóa tài khoản "${btn.dataset.uname}"?`)) {
        await handlers.onDelete(Number(btn.dataset.del));
      }
    };
  });
}
