import {icon, esc} from './ui.js';

const ROLE_LABELS = {admin: 'Quản trị viên', controller: 'Điều khiển phòng', viewer: 'Chỉ xem'};

export function renderLayout({rooms, system, user}) {
  const name = user?.username || 'local', initials = esc(name.slice(0, 2).toUpperCase());
  const role = user?.role === 'controller' ? `${ROLE_LABELS.controller}: ${(user.rooms || []).join(', ')}` : ROLE_LABELS[user?.role] || '';
  return `
    <aside class="sidebar" id="sidebar">
      <a href="#dashboard" class="brand" aria-label="THPT Trần Văn Ơn · Smart Classroom — về tổng quan">
        <img class="brand-logo" src="/assets/tran-van-on-logo.png" alt="Logo Trường THPT Trần Văn Ơn" width="1280" height="1280">
        <div><strong>Smart Classroom</strong><span>THPT Trần Văn Ơn</span></div>
      </a>
      <div class="sidebar-section-label">Điều hành lớp học</div>
      <nav class="sidebar-nav" aria-label="Menu chính">
        <a href="#dashboard" data-nav="dashboard">${icon('layout-dashboard')}<span>Tổng quan</span></a>
        <a href="#rooms" data-nav="rooms">${icon('school')}<span>Phòng học</span><span class="nav-number">${rooms.length}</span></a>
        <div class="room-subnav" id="room-subnav">
          ${rooms.map(room => `<a href="#room/${room.id}" data-room-nav="${room.id}"><i></i><span>${esc(room.name)} · ${esc(room.class_name.replace('Lớp ',''))}</span><span class="sidebar-room-dot ${room.online?'':'offline'}"></span></a>`).join('')}
        </div>
        <a href="#camera" data-nav="camera">${icon('cctv')}<span>Camera & AI</span></a>
        <a href="#history" data-nav="history">${icon('chart-no-axes-combined')}<span>Lịch sử dữ liệu</span></a>
        <a href="#alerts" data-nav="alerts">${icon('bell')}<span>Cảnh báo</span><span class="nav-alert-count" id="nav-alert-count"></span></a>
        <div class="nav-divider"></div>
        <a href="#settings" data-nav="settings">${icon('settings-2')}<span>Cài đặt</span></a>
      </nav>
      <div class="sidebar-bottom">
        <div class="sidebar-system"><div><span class="status-dot"></span><strong>Hệ thống sẵn sàng</strong></div><span>${system.mock_mode?'Đang sử dụng dữ liệu mô phỏng':'Đang kết nối thiết bị thật'}</span></div>
        <div class="sidebar-admin"><span class="admin-avatar">${initials}</span><div><strong>${esc(name)}</strong><span><i class="status-dot"></i> ${esc(role)}</span></div><button class="sidebar-collapse" id="sidebar-collapse" aria-label="Thu gọn sidebar" aria-expanded="true" title="Thu gọn sidebar">${icon('panel-left-close')}</button></div>
      </div>
    </aside>
    <div class="sidebar-backdrop" id="sidebar-backdrop"></div>
    <div class="main-shell">
      <header class="topbar">
        <button class="icon-button menu-button" id="menu-toggle" aria-label="Mở menu">${icon('menu')}</button>
        <div class="breadcrumb"><span>Smart Classroom</span>${icon('chevron-right')}<strong id="breadcrumb-current">Tổng quan</strong></div>
        <div class="header-services" id="header-services" aria-label="Trạng thái các dịch vụ"></div>
        <div class="header-actions"><span class="header-clock" id="header-clock"></span><a href="#alerts" class="notification-button" aria-label="Xem cảnh báo">${icon('bell')}<span id="notification-dot"></span></a><button class="header-avatar" id="profile-button" title="Tài khoản ${esc(name)}" aria-label="Tài khoản ${esc(name)}">${initials}</button></div>
        <div class="profile-popover" id="profile-popover" hidden><strong>${esc(name)}</strong><span>${esc(role)}</span><small>${system.mock_mode?'Phiên mô phỏng':'Phiên trong mạng nội bộ'}</small>${user?.auth_enabled?`<button type="button" class="btn btn-outline-primary btn-sm mt-2" data-logout>${icon('log-out')} Đăng xuất</button>`:''}</div>
      </header>
      <div class="connection-banner" id="connection-banner" hidden>${icon('wifi-off')}Đang kết nối lại máy chủ. Dữ liệu bên dưới là bản cập nhật gần nhất.</div>
      <div class="smoke-alarm-banner" id="smoke-alarm-banner" role="alert" hidden></div>
      <main id="main-content" tabindex="-1"></main>
    </div>`;
}
