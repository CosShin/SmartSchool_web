import {deviceCards, updateDeviceCards} from './device-cards.js';
import {sceneMarkup, mountRoomScene, updateRoomScene, selectSceneDevice, disposeRoomScene} from './room-scene.js';
import {store} from './config.js';
import {ALERT_TYPES, DEVICES, SENSORS} from './mock-data.js';
import {icon, icons, esc, onlineBadge, badge, metric, value, api, empty, switchControl, dateTime, breached, canControl, lightState, modeLabel, sourceLabel, since} from './ui.js';
import {trendChart} from './charts.js';
import {renderCamera, mountCamera, updateCamera} from './camera.js';
import {renderHistory, mountHistory} from './history.js';

// Seats fill front-to-back with the live head count; lamps glow while their relay is on.
export function planSVG(room, mini = false) {
  const id = `${room.id}-${mini?'mini':'full'}`, people = room.online ? room.people : 0;
  const lamps = DEVICES.filter(d=>d.type==='light');
  const desks = Array.from({length:12},(_,i)=>{
    const x=112+(i%3)*116, y=110+Math.floor(i/3)*59;
    return `<g><rect x="${x}" y="${y}" width="78" height="28" rx="4" fill="#f9fbfa" stroke="#b7c9c1" stroke-width="1.3"/><path d="M${x+39} ${y+2}v24" stroke="#dbe5e0"/>${[8,47].map((dx,c)=>`<rect class="seat ${i*2+c<people?'is-taken':''}" x="${x+dx}" y="${y+30}" width="23" height="12" rx="4"/>`).join('')}</g>`;
  }).join('');
  return `<svg viewBox="0 0 580 400" class="floor-svg" role="img" aria-label="Sơ đồ 2D ${esc(room.name)}: ${people} người, bàn ghế, cửa và bảng">
    <defs><pattern id="grid-${id}" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" fill="none" stroke="#d4e3dc" stroke-width=".5" opacity=".65"/></pattern><radialGradient id="glow-${id}"><stop offset="0" stop-color="#f6c24a" stop-opacity=".6"/><stop offset="1" stop-color="#f6c24a" stop-opacity="0"/></radialGradient></defs>
    <rect width="580" height="400" rx="10" fill="#f4f8f5"/><rect x="42" y="30" width="496" height="332" fill="url(#grid-${id})"/>
    ${lamps.map(d=>`<circle class="plan-halo ${room.online&&room[d.id]===true?'is-on':''}" data-plan-relay="${room.id}:${d.id}" cx="${d.x*5.8}" cy="${d.y*4}" r="88" fill="url(#glow-${id})"/>`).join('')}
    <path d="M100 362H42V30H538V362H175" stroke="#91ad9e" stroke-width="6" fill="none" stroke-linecap="square"/>
    <path d="M100 362V292M100 292A70 70 0 0 1 170 362" stroke="#91ad9e" stroke-width="1.4" fill="none"/>
    <path d="M538 108v59M538 205v59" stroke="#a7c8d4" stroke-width="8"/><path d="M538 111v53M538 208v53" stroke="#e4f0f6" stroke-width="3"/>
    <rect x="209" y="42" width="164" height="12" rx="3" fill="#416e55"/><rect x="238" y="70" width="106" height="25" rx="4" fill="#e1e9e2" stroke="#b5c7bc"/>
    <g data-seats="${room.id}">${desks}</g>
    ${mini?'':`<text x="290" y="23" text-anchor="middle" font-size="10" fill="#799285" font-family="Segoe UI">BẢNG GIẢNG DẠY</text><text x="290" y="389" text-anchor="middle" font-size="10" fill="#91a59a" font-family="Segoe UI">8,4 m</text><text x="137" y="382" text-anchor="middle" font-size="9" fill="#799285" font-family="Segoe UI">LỐI VÀO</text>`}
    ${mini ? lamps.map(d=>`<circle class="plan-bulb ${room.online&&room[d.id]===true?'is-on':''}" data-plan-relay="${room.id}:${d.id}" cx="${d.x*5.8}" cy="${d.y*4}" r="8"/>`).join('')
      + DEVICES.filter(d=>d.type==='sensor').map(d=>`<g class="plan-sensor ${breached(room,d.id)?'is-alert':''}" data-plan-sensor="${room.id}:${d.id}"><circle class="ring" cx="${d.x*5.8}" cy="${d.y*4}" r="8"/><circle cx="${d.x*5.8}" cy="${d.y*4}" r="7"/></g>`).join('') : ''}
  </svg>`;
}

export function roomStatus(room) {
  // paired === false: the Pi gateway has never heard from a board for this room.
  if(!room.online) return badge(room.paired===false?'Chưa có thiết bị':'Mất kết nối','muted');
  const issues = Object.values(ALERT_TYPES).filter(type=>type.sensor && breached(room,type.sensor));
  return issues.length ? badge(issues.map(type=>type.label).join(', '), issues.some(type=>type.tone==='danger')?'danger':'warning') : badge('Ổn định','success');
}

export function floorPlan(room) {
  return `<div class="floor-plan" id="floor-plan" data-floor-room="${room.id}">${planSVG(room)}${DEVICES.map(d=>`<button class="plan-marker ${d.type==='light'?'lamp-marker':''} ${room.online&&room[d.id]===true?'is-on':''} ${breached(room,d.id)?'has-alert':''}" style="left:${d.x}%;top:${d.y}%" data-device="${d.id}" aria-label="${esc(d.name)} · ${esc(d.model)}" title="${esc(d.name)} · ${esc(d.model)}">${icon(d.icon)}<span>${esc(d.name)}</span></button>`).join('')}</div>`;
}

export function roomCard(room, detailed = false) {
  const warning=Object.keys(SENSORS).some(key=>breached(room,key));
  return `<article class="panel room-card ${warning?'has-room-warning':''}" data-room-card="${room.id}"><div class="room-card-header"><div><h3><a href="#room/${room.id}">${esc(room.name)} <span>· ${esc(room.class_name)}</span></a></h3><p>${esc(room.floor)} <span class="meta-separator">·</span> ${room.capacity} chỗ ngồi</p></div><span data-room-status="${room.id}">${roomStatus(room)}</span></div>
  <div class="room-card-body"><a href="#room/${room.id}" class="mini-plan" aria-label="Mở sơ đồ ${esc(room.name)}">${planSVG(room,true)}</a><div class="room-card-metrics">${['temperature','humidity','light','noise'].map(k=>metric(room,k)).join('')}</div></div>
  <div class="room-card-footer"><div class="room-occupancy">${icon('users')}<strong data-room-people="${room.id}">${room.online?room.people:'—'}</strong><span>/ ${room.capacity} chỗ có người</span></div><span class="smoke-state" data-smoke-state="${room.id}">${icon('cloud-fog')}<span>Khói bình thường</span></span><a href="#room/${room.id}" class="text-link">Xem chi tiết ${icon('arrow-up-right')}</a></div>
  ${detailed?`<div class="room-extra"><span>${icon('cctv')}Camera ${onlineBadge(room.camera_online)}</span><span>${icon('cloud-fog')}Khói <strong data-reading="${room.id}:smoke">${value(room,'smoke')}<small> ${SENSORS.smoke.unit}</small></strong></span></div>`:''}</article>`;
}

export function renderRooms() {
  return `<div class="page-heading"><div><h1>Phòng học</h1><p>Giám sát môi trường và quản lý thiết bị trong từng phòng học.</p></div><span class="subtle-tag">${icon('school')} ${store.rooms.length} phòng học</span></div><div class="rooms-toolbar"><div class="section-label">Tất cả phòng học <span>${store.rooms.length}</span></div><span class="text-muted small">${icon('refresh-cw')} Cập nhật tự động mỗi 2 giây</span></div><div class="room-grid">${store.rooms.map(r=>roomCard(r,true)).join('')}</div><div class="info-note">${icon('info')}Chọn phòng để xem sơ đồ, điều khiển thiết bị và theo dõi dữ liệu cảm biến.</div>`;
}

// AUTO/MANUAL and both lights. The ESP32 decides and reports; this panel only sends commands and shows what it confirmed.
const SENSOR_PARTS = {sht31: 'SHT31 · nhiệt độ, độ ẩm', bh1750: 'BH1750 · ánh sáng', mq2: 'MQ-2 · khí (ADC thô)', inmp441: 'INMP441 · âm thanh (dBFS)'};
const AUTOMATION_LABELS = {automation_status: 'Trạng thái AUTO', decision_source: 'Nguồn quyết định', automation_reason: 'Lý do',
  light_lux: 'Lux ESP32 dùng', brightness_threshold: 'Ngưỡng sáng', hysteresis: 'Hysteresis', minimum_switch_interval: 'Khoảng đổi tối thiểu', last_automation_action: 'Hành động gần nhất'};
const FACTS = [['device', 'Thiết bị'], ['firmware', 'Firmware'], ['rssi', 'Wi-Fi RSSI'], ['mqtt', 'MQTT'], ['seen', 'Lần cuối thấy'], ['mode', 'Chế độ'], ['source', 'Điều khiển gần nhất']];
const modeLocked = room => !room.online || !store.connected || !canControl(room);

function facts(room) {
  const device = room.device || {}, services = store.system?.services || {}, mock = store.system?.mock_mode;
  return {device: room.online ? 'Online' : room.paired === false ? 'Chưa có thiết bị' : 'Offline',
    firmware: mock ? 'Mô phỏng' : device.firmware || '—', rssi: device.wifi_rssi != null ? `${device.wifi_rssi} dBm` : '—',
    mqtt: mock ? 'Mô phỏng' : services.mqtt !== 'online' ? 'Mất kết nối broker' : services.raspberry === 'online' ? 'Đã kết nối qua Pi' : 'Pi chưa báo trạng thái',
    seen: mock ? 'Mô phỏng' : since(room.last_seen), mode: modeLabel(room), source: room.online ? sourceLabel(room.last_control_source) : '—'};
}

function modeNote(room) {
  if (!room.online) return 'ESP32 ngoại tuyến: không gửi được lệnh. Trạng thái đèn cuối cùng chưa được xác nhận nên không hiển thị.';
  if (!canControl(room)) return 'Tài khoản này chỉ được xem phòng này.';
  if (room.mode === 'auto') return 'Đèn tự động theo ánh sáng. Chọn MANUAL để bật/tắt.';
  if (room.mode === 'manual') return 'Bật/tắt từng đèn; ESP32 xác nhận mỗi lệnh.';
  return 'Firmware hiện tại chưa báo chế độ AUTO/MANUAL. Đèn đang được điều khiển trực tiếp.';
}

function lightNote(room) {
  if (!room.online) return 'ESP32 ngoại tuyến';
  if (!canControl(room)) return 'Chỉ được xem';
  return room.mode === 'auto' ? 'ESP32 tự điều khiển' : '';
}

function automationInfo(room) {
  if (!room.online || room.mode !== 'auto') return '';
  const reported = Object.entries(AUTOMATION_LABELS).filter(([key]) => room.automation?.[key] != null);
  // The firmware can feed AUTO a simulated lux; say so instead of passing it off as the BH1750 reading.
  const simulated = room.automation?.lux_simulated === true;
  const rows = [['Ánh sáng BH1750', `${value(room, 'light')} lux`], ['Đèn 1', lightState(room, 'relay1')], ['Đèn 2', lightState(room, 'relay2')],
    ...reported.map(([key, label]) => [label, key === 'light_lux' ? `${room.automation[key]} lux${simulated ? ' (mô phỏng)' : ''}` : String(room.automation[key])])];
  return `<dl class="automation-info">${rows.map(([label, text]) => `<div><dt>${label}</dt><dd>${esc(text)}</dd></div>`).join('')}</dl>${simulated ? '<p class="automation-empty is-warning">ESP32 đang dùng giá trị lux mô phỏng cho AUTO, không phải số đo BH1750.</p>' : ''}${reported.length ? '' : '<p class="automation-empty">ESP32 chưa gửi lý do quyết định.</p>'}`;
}

function sensorChip(room, key) {
  const ok = room.sensors?.[key], warming = key === 'mq2' && room.mq2_warming_up;
  const state = !room.online || store.system?.mock_mode ? ['muted', store.system?.mock_mode ? 'mô phỏng' : '—'] : warming ? ['warning', 'đang làm nóng'] : ok === true ? ['success', 'hoạt động'] : ok === false ? ['danger', 'lỗi'] : ['muted', 'chưa báo'];
  return `<span class="sensor-chip ${state[0]}" data-sensor-chip="${room.id}:${key}"><span class="status-dot"></span>${SENSOR_PARTS[key]}<b>${state[1]}</b></span>`;
}

function controlPanel(room) {
  const f = facts(room);
  return `<section class="panel room-control" data-room-control="${room.id}" aria-label="Chế độ và đèn ${esc(room.name)}">
    <div class="room-control-body">
      <div class="mode-block"><div class="mode-block-heading"><h3>Điều khiển đèn</h3>
        <div class="mode-switch" role="group" aria-label="Chế độ điều khiển đèn" data-mode-group="${room.id}">${['auto', 'manual'].map(mode => `<button type="button" data-mode="${room.id}:${mode}" aria-pressed="${room.online && room.mode === mode}" ${modeLocked(room) ? 'disabled' : ''}>${mode.toUpperCase()}</button>`).join('')}</div></div>
        <p class="mode-note" data-mode-note="${room.id}" role="status">${esc(modeNote(room))}</p>
      </div>
      <div class="light-cards">${['relay1', 'relay2'].map((key, i) => `<article class="light-card"><div class="light-card-head"><span class="light-icon">${icon('lightbulb')}</span><div><h4>Đèn ${i + 1}</h4><strong data-light-state="${room.id}:${key}">${lightState(room, key)}</strong></div></div>${switchControl(room, key, `Bật/tắt đèn ${i + 1}`)}<p class="command-status" data-command-status="${room.id}:${key}" role="status">${esc(lightNote(room))}</p></article>`).join('')}</div>
    </div>
    <details class="room-diagnostics"><summary><span>${icon('activity')}Thông tin vận hành</span><span class="automation-source" data-automation-source="${room.id}">${room.online && room.mode === 'auto' && room.automation?.lux_simulated===true?badge('Lux AUTO mô phỏng','warning',false):''}</span>${icon('chevron-down','details-chevron')}</summary>
      <dl class="room-facts">${FACTS.map(([key, label]) => `<div><dt>${label}</dt><dd data-fact="${key}">${esc(f[key])}</dd></div>`).join('')}</dl>
      <div data-automation="${room.id}">${automationInfo(room)}</div>
      <div class="sensor-chips" aria-label="Cảm biến trên board">${Object.keys(SENSOR_PARTS).map(key => sensorChip(room, key)).join('')}</div>
    </details>
  </section>`;
}

// Messages that must stay readable for a few seconds instead of being overwritten by the next 2 s snapshot.
export function holdMessage(el, text, tone, ms = 6000) {
  if (!el) return;
  el.textContent = text;
  el.dataset.tone = tone;
  el.dataset.until = String(Date.now() + ms);
}
const held = el => Number(el.dataset.until || 0) > Date.now();

export function updateRoomControls() {
  const find = id => store.rooms.find(r => r.id === id);
  document.querySelectorAll('[data-room-control]').forEach(panel => {
    const room = find(panel.dataset.roomControl);
    if (!room) return;
    const f = facts(room);
    panel.querySelectorAll('[data-fact]').forEach(el => { el.textContent = f[el.dataset.fact]; });
    const group = panel.querySelector('[data-mode-group]');
    if (!group.dataset.pending) {
      group.querySelectorAll('[data-mode]').forEach(button => { button.setAttribute('aria-pressed', String(room.online && room.mode === button.dataset.mode.split(':')[1])); button.disabled = modeLocked(room); });
      const note = panel.querySelector('[data-mode-note]');
      if (!held(note)) { note.textContent = modeNote(room); delete note.dataset.tone; }
    }
    panel.querySelector('[data-automation]').innerHTML = automationInfo(room);
    const source=panel.querySelector('[data-automation-source]');
    source.innerHTML=room.online && room.mode==='auto' && room.automation?.lux_simulated===true?badge('Lux AUTO mô phỏng','warning',false):'';
    panel.querySelectorAll('[data-sensor-chip]').forEach(el => { el.outerHTML = sensorChip(room, el.dataset.sensorChip.split(':')[1]); });
    panel.querySelectorAll('[data-command-status]').forEach(el => { if (!held(el) && !el.classList.contains('sending')) { el.textContent = lightNote(room); delete el.dataset.tone; } });
  });
  document.querySelectorAll('[data-light-state]').forEach(el => { const [id, key] = el.dataset.lightState.split(':'), room = find(id); if (room) el.textContent = lightState(room, key); });
  document.querySelectorAll('[data-room-mode]').forEach(el => { const room = find(el.dataset.roomMode); if (room) el.textContent = modeLabel(room); });
  document.querySelectorAll('[data-room-auto-warning]').forEach(el => { const room=find(el.dataset.roomAutoWarning);el.innerHTML=room?.online && room.mode==='auto' && room.automation?.lux_simulated===true?badge('Lux mô phỏng','warning',false):''; });
  document.querySelectorAll('[data-last-seen]').forEach(el => { const room = find(el.dataset.lastSeen); if (room) el.textContent = store.system?.mock_mode ? 'mô phỏng' : since(room.last_seen); });
}

let selectedDevice = 'relay1';
let planMode='3d';
try { if(sessionStorage.getItem('ttl-room-plan-view')==='2d')planMode='2d'; } catch { /* optional preference */ }
function roomControlsMenu(room) {
  return `<details class="room-controls-menu"><summary>${icon('sliders-horizontal')}<span>Điều khiển đèn</span><strong data-room-mode="${room.id}">${modeLabel(room)}</strong><span data-room-auto-warning="${room.id}">${room.online && room.mode==='auto' && room.automation?.lux_simulated===true?badge('Lux mô phỏng','warning',false):''}</span>${icon('chevron-down','details-chevron')}</summary><div class="room-controls-menu-body">${controlPanel(room)}</div></details>`;
}

export async function renderRoom(parts) {
  const room=store.rooms.find(r=>r.id===parts[1]);
  if(!room) return empty('Không tìm thấy phòng','Quay lại danh sách để chọn một phòng học.','school')+'<a href="#rooms" class="btn btn-primary">Danh sách phòng</a>';
  const tab=parts[2] || 'floor';
  const tabs=[['floor','layout-dashboard','Sơ đồ phòng'],['devices','cpu','Thiết bị'],['charts','chart-no-axes-combined','Biểu đồ'],['camera','cctv','Camera'],['history','history','Lịch sử']];
  let content='';
  if(tab==='floor') content=`<div class="floor-layout room-workspace">
    <section class="panel plan-panel"><div class="panel-heading"><div><h3>Sơ đồ không gian</h3><p>Chọn thiết bị để xem thông số và trạng thái</p></div><div class="plan-view-switch" role="group" aria-label="Chế độ sơ đồ"><button type="button" data-plan-view="3d" aria-pressed="${planMode==='3d'}">${icon('box')}3D</button><button type="button" data-plan-view="2d" aria-pressed="${planMode==='2d'}">${icon('map')}2D</button></div></div>
      <div class="plan-stage"><div class="spatial-plan-container" data-room-plan="${room.id}" data-view="${planMode}"><div class="room-plan-three" data-plan-three ${planMode==='3d'?'':'hidden'}>${sceneMarkup(room)}</div><div class="room-plan-two" data-plan-two ${planMode==='2d'?'':'hidden'}>${floorPlan(room)}</div></div></div>
      <div class="plan-legend"><span><i class="legend-dot green"></i>Cảm biến / thiết bị</span><span><i class="legend-dot gold"></i>Đèn đang bật</span><span>${icon('armchair')} 24 chỗ học sinh</span><span class="ms-auto" data-plan-notice>Tỷ lệ minh họa</span></div>
    </section>
    <aside class="room-sidepanels">${controlPanel(room)}<section class="panel device-panel" id="device-panel" aria-label="Thiết bị được chọn">${devicePanel(room,selectedDevice)}</section></aside>
  </div>`;
  if(tab==='devices') content=deviceCards(room);
  if(tab==='charts') content=`<div class="sensor-chart-grid room-chart-grid">${Object.entries(SENSORS).map(([key,m])=>`<section class="panel room-chart"><div class="panel-heading"><h3>${icon(m.icon)} ${m.label}</h3><span class="small text-muted">Trong ngày</span></div><div class="chart-wrap"><canvas id="room-chart-${key}" role="img" aria-label="Biểu đồ ${m.label.toLowerCase()} ${esc(room.name)}"></canvas></div></section>`).join('')}</div>`;
  if(tab==='camera') content=await renderCamera(['camera',room.id],true);
  if(tab==='history') content=await renderHistory(['history',room.id],true);
  const navigation=`<nav class="tabs room-detail-tabs" aria-label="Nội dung phòng">${tabs.map(([id,ico,label])=>`<a class="${id===tab?'active':''}" href="#room/${room.id}/${id}">${icon(ico)}${label}</a>`).join('')}</nav>`;
  return `<div class="room-detail-page is-${esc(tab)}">
    <header class="room-detail-top"><a class="back-link room-back" href="#rooms" aria-label="Tất cả phòng học" title="Tất cả phòng học">${icon('arrow-left')}</a><div class="page-heading room-detail-heading"><div><h1>${esc(room.name)} <span class="heading-light">· ${esc(room.class_name)}</span></h1><p>${icon('map-pin')} ${esc(room.floor)} <span class="meta-separator">·</span> ${room.capacity} chỗ ngồi <span class="meta-separator">·</span> ESP32 ${room.online?'đã kết nối':'ngoại tuyến'}</p></div>${onlineBadge(room.online)}</div></header>
    <div class="room-sensor-strip">${Object.keys(SENSORS).map(k=>metric(room,k)).join('')}<div class="room-metric">${icon('users')}<div><span class="metric-label">Số người</span><strong data-room-people="${room.id}">${room.online?room.people:'—'}<small> người</small></strong></div></div></div>
    ${tab==='floor'?navigation:`<div class="room-tabs-row">${navigation}${roomControlsMenu(room)}</div>`}
    ${tab==='floor'?content:`<div class="room-tab-content"><div class="room-tab-workspace is-${esc(tab)}">${content}</div></div>`}
  </div>`;
}

function deviceContent(room,d) {
  // One switch per relay on the page: lights are switched in the control panel above, with AUTO/MANUAL.
  if(d.type==='light') return `<div class="device-reading"><span>Trạng thái</span><strong data-light-state="${room.id}:${d.id}">${lightState(room,d.id)}</strong></div><div class="command-status">Dùng công tắc tại khối Điều khiển đèn.</div>`;
  if(d.type==='speaker') return `<button class="btn btn-primary w-100" data-speaker="${room.id}" ${!room.online?'disabled':''}>${icon('volume-2')} Phát cảnh báo</button><div class="command-status">Loa sẵn sàng phát thông báo</div>`;
  if(d.type==='camera') return `<a href="#camera/${room.id}" class="btn btn-outline-primary w-100">${icon('video')} Xem camera trực tiếp</a>`;
  if(d.type==='controller') return `<div class="device-reading"><span>Wi-Fi</span>${onlineBadge(room.online)}</div><div class="device-reading"><span>Giao thức</span><strong>MQTT · QoS 1</strong></div>`;
  const keys=d.id==='temperature'?['temperature','humidity']:[d.id];
  return `<div class="device-readings">${keys.map(k=>`<div class="device-reading"><span>${SENSORS[k].label}</span><strong data-reading="${room.id}:${k}">${value(room,k)}<small> ${SENSORS[k].unit}</small></strong></div>`).join('')}</div>`;
}

function devicePanel(room,id) {
  const d=DEVICES.find(d=>d.id===id)||DEVICES[0];
  return `<div class="panel-heading"><h3>Thiết bị được chọn</h3>${icon('sliders-horizontal')}</div>
    <div class="device-intro"><span class="device-icon">${icon(d.icon)}</span><div><h2>${d.name}</h2><p>${d.model}</p></div>${onlineBadge(d.type==='camera'?room.camera_online:room.online)}</div>
    <div class="device-control-section">${deviceContent(room,d)}</div>
    <details class="device-metadata"><summary><span>${icon('info')}ID, vị trí & cập nhật</span>${icon('chevron-down','details-chevron')}</summary><dl class="device-meta"><div><dt>Device ID</dt><dd>${room.id.toUpperCase()}_${d.id.toUpperCase()}_01</dd></div><div><dt>Vị trí</dt><dd>${d.location}</dd></div><div><dt>Cập nhật</dt><dd>${room.online?'Vừa xong':'Chưa có kết nối'}</dd></div></dl></details>`;
}

export async function mountRoom(parts) {
  const room=store.rooms.find(r=>r.id===parts[1]); if(!room)return;
  const tab=parts[2]||'floor';
  if(tab==='floor') {
    const root=document.querySelector('[data-room-plan]');
    const select=id=>{
      if(!DEVICES.some(device=>device.id===id))return;
      selectedDevice=id;
      root.querySelectorAll('[data-device]').forEach(button=>{const active=button.dataset.device===id;button.classList.toggle('selected',active);button.setAttribute('aria-pressed',String(active));});
      document.querySelector('#device-panel').innerHTML=devicePanel(store.rooms.find(item=>item.id===room.id)||room,id);icons();
      selectSceneDevice(id);
    };
    const display=(mode,persist=true)=>{
      planMode=mode;root.dataset.view=mode;
      root.querySelector('[data-plan-three]').hidden=mode!=='3d';root.querySelector('[data-plan-two]').hidden=mode!=='2d';
      document.querySelectorAll('[data-plan-view]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.planView===mode)));
      if(persist)try { sessionStorage.setItem('ttl-room-plan-view',mode); } catch { /* optional preference */ }
      if(mode==='3d')mountRoomScene(root.querySelector('.room-scene'),store.rooms.find(item=>item.id===room.id)||room,selectedDevice,select,()=>{
        if(!root.isConnected)return;
        display('2d',false);
        const note=document.querySelector('[data-plan-notice]');note.textContent='3D chưa sẵn sàng · Đang hiển thị 2D';note.classList.add('plan-notice');
      });
      else disposeRoomScene();
    };
    root.addEventListener('click',event=>{const button=event.target.closest('[data-device]');if(button)select(button.dataset.device);});
    document.querySelector('.plan-view-switch').addEventListener('click',event=>{
      const button=event.target.closest('[data-plan-view]');if(!button||button.getAttribute('aria-pressed')==='true')return;
      const note=document.querySelector('[data-plan-notice]');note.textContent='Tỷ lệ minh họa';note.classList.remove('plan-notice');
      display(button.dataset.planView);
    });
    select(selectedDevice);display(planMode,false);
  }
  if(tab==='charts') {
    const data=await api(`/rooms/${room.id}/history?range=today`);
    Object.keys(SENSORS).forEach(key=>trendChart(document.querySelector(`#room-chart-${key}`),data.chart,[key],{liveRoom:room.id,compact:true}));
  }
  if(tab==='camera')return mountCamera(['camera',room.id]);
  if(tab==='history')return mountHistory(['history',room.id]);
}

export function updateRooms() {
  document.querySelectorAll('[data-room-people]').forEach(el=>{ const room=store.rooms.find(r=>r.id===el.dataset.roomPeople);if(room)el.textContent=room.online?room.people:'—'; });
  const floor=document.querySelector('[data-floor-room]');
  const room=store.rooms.find(r=>r.id===floor?.dataset.floorRoom);
  if(room)['relay1','relay2'].forEach(key=>floor.querySelector(`[data-device="${key}"]`)?.classList.toggle('is-on',room.online&&room[key]===true));
  document.querySelectorAll('[data-room-card]').forEach(card=>{const item=store.rooms.find(r=>r.id===card.dataset.roomCard);if(item)card.classList.toggle('has-room-warning',Object.keys(SENSORS).some(key=>breached(item,key)));});
  document.querySelectorAll('[data-room-status]').forEach(el=>{const item=store.rooms.find(r=>r.id===el.dataset.roomStatus);if(item)el.innerHTML=roomStatus(item);});
  document.querySelectorAll('[data-seats]').forEach(group=>{const item=store.rooms.find(r=>r.id===group.dataset.seats);if(item)group.querySelectorAll('.seat').forEach((seat,i)=>seat.classList.toggle('is-taken',item.online&&i<item.people));});
  if(room)document.querySelectorAll('[data-device]').forEach(marker=>marker.classList.toggle('has-alert',breached(room,marker.dataset.device)));
  if(room)updateRoomScene(room);
  updateRoomControls();
  updateDeviceCards();
  updateCamera();
}
