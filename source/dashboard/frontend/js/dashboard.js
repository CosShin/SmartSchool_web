import {enrollmentButton} from './face-enrollment.js';
import {safetyStrip} from './camera-safety.js';
import {CONFIG, store} from './config.js';
import {icon, icons, esc, api, dateTime, breached, toast, badge, value, scale, lightState, modeLabel, since, empty, switchControl, canControl} from './ui.js';
import {ALERT_TYPES, SENSORS} from './mock-data.js';
import {roomStatus} from './rooms.js';
import {cameraFeed, updateCamera, mountWebrtc} from './camera.js';
import {trendChart, destroyCharts} from './charts.js';

const TREND_KEYS = ['temperature', 'humidity', 'light', 'noise'];
let alertSignature = '';
let trendRequest = 0;
let trend = {room: null, key: 'temperature'};

function reading(alert, meta) {
  return meta.unit ? `${Number(alert.value).toLocaleString(CONFIG.locale,{maximumFractionDigits:1})} ${meta.unit}` : '';
}

function priorityAlerts() {
  const urgency={camera_fire:0,smoke:0,camera_smoke:1,crowding:2,high_temperature:2};
  return [...store.alerts].sort((a,b) => Number(b.status==='unresolved')-Number(a.status==='unresolved') || (urgency[a.type]??3)-(urgency[b.type]??3) || Date.parse(b.created_at)-Date.parse(a.created_at)).slice(0,3);
}

export function recentAlerts() {
  return priorityAlerts().map(alert => {
    const meta = ALERT_TYPES[alert.type] || ALERT_TYPES.high_noise;
    const resolved = alert.status === 'resolved';
    const where = store.rooms.find(room=>room.id===alert.room_id)?.name||'Hệ thống';
    return `<a href="#alerts" class="recent-alert ${resolved?'is-resolved':''}"><span class="alert-symbol ${resolved?'muted':meta.tone}">${icon(meta.icon)}</span><div class="recent-alert-text"><strong>${esc(meta.label)}</strong><span>${esc(where)}${meta.unit?` · ${reading(alert,meta)}`:''}</span></div><div class="recent-alert-meta"><time title="${esc(dateTime(alert.created_at,{day:'2-digit',month:'2-digit'}))}">${dateTime(alert.created_at)}</time>${badge(resolved?'Đã xử lý':'Chưa xử lý',resolved?'muted':meta.tone,false)}</div></a>`;
  }).join('') || `<div class="all-clear">${icon('circle-check')}<strong>Chưa có cảnh báo</strong><span>Cảnh báo mới sẽ xuất hiện tại đây.</span></div>`;
}

// Each reading doubles as the chart picker; updateReadings() keeps value, bar and warning state live.
function sensorTile(room, key) {
  const meta = SENSORS[key], bar = scale(room, key), selected = trend.room === room.id && trend.key === key;
  return `<button type="button" class="room-metric board-metric ${breached(room,key)?'is-warning':''}" data-trend="${room.id}:${key}" aria-pressed="${selected}" aria-label="Xem biểu đồ ${meta.label.toLowerCase()}, ${esc(room.name)}" title="${esc(bar.note||meta.label)}">${icon(meta.icon)}<span class="board-metric-body"><span class="metric-label">${meta.label}</span><strong data-reading="${room.id}:${key}">${value(room,key)}<small> ${meta.unit}</small></strong><span class="metric-scale"><i style="width:${bar.pos}%"></i>${bar.tick?`<b style="left:${bar.tick}%"></b>`:''}</span><span class="metric-note">${bar.note}</span></span></button>`;
}

function controlNote(room) {
  if(!room.online) return room.paired===false?'Chưa có thiết bị':'Đang chờ thiết bị kết nối';
  if(!store.connected) return 'Đang kết nối lại';
  if(room.mode==='auto') return room.automation?.lux_simulated===true?'AUTO dùng lux mô phỏng':'AUTO đang điều khiển đèn';
  return canControl(room)?'Có thể điều khiển thủ công':'Tài khoản chỉ xem';
}

function roomPanel(room) {
  const warning = Object.keys(SENSORS).some(key=>breached(room,key)), smoke = breached(room,'smoke');
  return `<section class="panel board-room ${warning?'has-room-warning':''} ${room.online?'':'is-offline'} ${room.mode==='auto'?'is-auto':''}" data-room-card="${room.id}" aria-label="${esc(room.name)}">
    <div class="board-room-head"><div class="board-room-identity"><h2><a href="#room/${room.id}">${esc(room.name)}</a><span>${esc(room.class_name)}</span></h2><span class="board-room-status" data-room-status="${room.id}">${roomStatus(room)}</span></div>
      <div class="board-room-aside"><span class="board-room-meta board-room-people" title="Số người / sức chứa của ${esc(room.name)}">${icon('users')}<strong data-room-people="${room.id}">${room.online?room.people:'—'}</strong><span>/ ${room.capacity}</span></span><span class="board-mode" data-room-mode="${room.id}">${modeLabel(room)}</span><a href="#room/${room.id}" class="board-open-room icon-button" aria-label="Mở ${esc(room.name)}" title="Mở ${esc(room.name)}">${icon('chevron-right')}</a></div></div>
    <div class="board-room-body"><div class="board-metrics">${TREND_KEYS.map(key=>sensorTile(room,key)).join('')}</div>
      <div class="board-light-controls" aria-label="Đèn ${esc(room.name)}">${['relay1','relay2'].map((key,i)=>`<div class="board-light-control"><div class="board-light-line">${switchControl(room,key,`Đèn ${i+1}`,{liveOnly:true,ariaLabel:`Bật/tắt đèn ${i+1}, ${room.name}`})}<strong class="board-light-state" data-light-state="${room.id}:${key}">${lightState(room,key)}</strong></div></div>`).join('')}</div>
    </div>
    <div class="board-room-feedback">${['relay1','relay2'].map((key,i)=>`<div class="board-command-row"><small>Đèn ${i+1}</small><span class="command-status" data-command-status="${room.id}:${key}" role="status"></span></div>`).join('')}</div>
    <div class="board-room-foot"><span class="smoke-state ${smoke?'warning':''}" data-smoke-state="${room.id}">${icon('cloud-fog')}<span>${!room.online?'Khói: —':smoke?'Khói vượt ngưỡng':'Khói bình thường'}</span></span><span data-board-control-note="${room.id}" class="${room.online && room.mode==='auto' && room.automation?.lux_simulated===true?'is-simulated':''}">${esc(controlNote(room))}</span><span class="board-room-seen">Cập nhật <span data-last-seen="${room.id}">${store.system?.mock_mode?'mô phỏng':since(room.last_seen)}</span></span></div>
  </section>`;
}

function summaryStats() {
  const online=store.rooms.filter(room=>room.online);
  const peopleSources=online.filter(room=>room.people!=null && Number.isFinite(Number(room.people)));
  return {online:online.length,total:store.rooms.length,people:peopleSources.length?peopleSources.reduce((sum,room)=>sum+Math.max(0,Number(room.people)),0):'—',sources:peopleSources.length,alerts:store.alerts.filter(alert=>alert.status==='unresolved').length};
}

const connectionNote=stats=>stats.online===stats.total?'Tất cả phòng đã kết nối':`${stats.total-stats.online} phòng chưa kết nối`;
const peopleNote=stats=>stats.sources?`Dữ liệu từ ${stats.sources} phòng đang kết nối`:'Chưa có dữ liệu số người';

function overviewSummary(stats) {
  return `<section class="board-kpis" aria-label="Tóm tắt hệ thống">
    <a class="panel board-kpi" href="#rooms"><span class="board-kpi-icon">${icon('school')}</span><div><span class="board-kpi-label">Phòng kết nối</span><strong><span id="board-rooms-online">${stats.online}</span><small> / <span id="board-rooms-total">${stats.total}</span> phòng</small></strong><span class="board-kpi-note" id="board-connection-note">${connectionNote(stats)}</span></div>${icon('chevron-right','board-kpi-arrow')}</a>
    <div class="panel board-kpi"><span class="board-kpi-icon">${icon('users')}</span><div><span class="board-kpi-label">Số người hiện tại</span><strong><span id="board-people-total">${stats.people}</span><small> người</small></strong><span class="board-kpi-note" id="board-people-note">${peopleNote(stats)}</span></div></div>
    <a class="panel board-kpi ${stats.alerts?'has-alerts':''}" id="board-alert-kpi" href="#alerts"><span class="board-kpi-icon">${icon('triangle-alert')}</span><div><span class="board-kpi-label">Cảnh báo chưa xử lý</span><strong id="board-alert-total">${stats.alerts}</strong><span class="board-kpi-note" id="board-alert-note">${stats.alerts?'Mở danh sách để kiểm tra':'Không có cảnh báo cần xử lý'}</span></div>${icon('chevron-right','board-kpi-arrow')}</a>
  </section>`;
}

function trendTitle() {
  const room = store.rooms.find(item=>item.id===trend.room), meta = SENSORS[trend.key];
  return `${icon(meta.icon)}${meta.label}<span>${esc(room?.name||'')}</span>`;
}

function trendReading() {
  const room = store.rooms.find(item=>item.id===trend.room), meta = SENSORS[trend.key];
  return `<strong data-reading="${room.id}:${trend.key}">${value(room,trend.key)}<small> ${meta.unit}</small></strong>`;
}

export function renderDashboard() {
  const room = store.rooms[0];
  if(!room) return empty('Chưa có phòng học','Thêm phòng học để bắt đầu theo dõi môi trường và camera.','school');
  trend = {room: trend.room && store.rooms.some(item=>item.id===trend.room) ? trend.room : room.id, key: trend.key};
  const selectedRoom = store.rooms.find(item=>item.id===trend.room);
  const stats=summaryStats();
  alertSignature = '';
  return `<div class="board board-overview" id="dashboard-board">
    <div class="board-page-heading"><h1>Tổng quan hệ thống</h1><span class="board-live-label" id="board-live-label">${icon('radio')}${store.system?.mock_mode?'Dữ liệu mô phỏng':store.connected?'Cập nhật trực tiếp':'Đang kết nối lại'}</span></div>
    ${overviewSummary(stats)}
    <section class="panel board-room-list" aria-label="Danh sách phòng học"><div class="board-head"><h3>${icon('school')}Danh sách phòng học</h3><a class="text-link" href="#rooms">Tất cả phòng${icon('chevron-right')}</a></div><div class="board-rooms">${store.rooms.map(roomPanel).join('')}</div></section>
    <section class="panel board-camera" aria-label="Camera ${esc(room.name)}">
      <div class="board-head"><h3>${icon('video')}Camera<span>${esc(room.name)}</span></h3><span class="board-camera-fps"><i class="status-dot"></i><strong data-ai="fps">${room.fps}</strong> FPS</span>${enrollmentButton(room)}<a href="#camera/${room.id}" class="icon-button" aria-label="Mở Camera & AI">${icon('arrow-up-right')}</a></div>
      <div class="board-camera-stage">${cameraFeed(room,true)}</div>
      ${safetyStrip(room)}
      <div class="board-ai"><span><strong data-ai="people">${room.people}</strong><span>Trong phòng</span></span><span><strong data-ai="recognized">${room.recognized}</strong><span>Đã nhận diện</span></span><span><strong data-ai="unknown">${Math.max(0,room.people-room.recognized)}</strong><span>Chưa xác định</span></span></div>
    </section>
      <section class="panel board-chart"><div class="board-head"><div><h3>Xu hướng môi trường</h3><p id="board-trend-title">${trendTitle()}</p></div><div id="board-trend-reading" class="board-trend-reading room-metric ${breached(selectedRoom,trend.key)?'is-warning':''}">${trendReading()}</div></div>
        <div class="board-chart-wrap"><canvas id="dashboard-trend" role="img" aria-label="Biểu đồ chỉ số đang chọn trong ngày"></canvas><div id="board-trend-state" class="board-trend-state" hidden></div></div>
        <div class="board-chart-foot"><span>Trong ngày <span class="board-chart-hint">· Chọn chỉ số ở trên để đổi</span></span><a href="#history" class="text-link">Lịch sử${icon('chevron-right')}</a></div></section>
      <section class="panel board-events"><div class="board-head"><h3>${icon('bell')}Cảnh báo gần đây</h3><span class="alert-count" id="recent-alert-count" title="Cảnh báo chưa xử lý">${store.alerts.filter(alert=>alert.status==='unresolved').length}</span><a href="#alerts" class="text-link">Tất cả${icon('chevron-right')}</a></div>
        <div id="recent-alerts" class="board-events-list">${recentAlerts()}</div></section>
  </div>`;
}

export async function mountDashboard() {
  if(!document.querySelector('#dashboard-board')) return;
  async function loadTrend(roomId, key) {
    const request = ++trendRequest;
    trend = {room: roomId, key};
    document.querySelectorAll('[data-trend]').forEach(tile=>tile.setAttribute('aria-pressed',String(tile.dataset.trend===`${roomId}:${key}`)));
    const title = document.querySelector('#board-trend-title');
    if(title) title.innerHTML = trendTitle();
    const reading = document.querySelector('#board-trend-reading');
    if(reading) { reading.innerHTML = trendReading(); reading.classList.toggle('is-warning',breached(store.rooms.find(room=>room.id===roomId),key)); }
    icons();
    const canvas = document.querySelector('#dashboard-trend');
    const state = document.querySelector('#board-trend-state');
    canvas.setAttribute('aria-label',`${SENSORS[key].label} ${store.rooms.find(room=>room.id===roomId)?.name}, trong ngày`);
    state.textContent='Đang tải biểu đồ…'; state.hidden=false;
    let data;
    try { data = await api(`/rooms/${roomId}/history?range=today`); }
    catch(error) {
      if(request===trendRequest && canvas.isConnected) { destroyCharts(); state.textContent='Chưa tải được dữ liệu. Chọn lại chỉ số để thử lại.'; }
      throw error;
    }
    if(request!==trendRequest || !canvas?.isConnected) return;
    destroyCharts();
    const rows=data.chart||[];
    state.hidden=rows.length>0;
    state.textContent='Phòng chưa có dữ liệu trong ngày.';
    trendChart(canvas,rows,[key],{liveRoom:roomId,compact:true});
  }
  document.querySelectorAll('[data-trend]').forEach(tile=>tile.addEventListener('click',()=>{
    const [roomId,key] = tile.dataset.trend.split(':');
    loadTrend(roomId,key).catch(()=>toast('Không tải được biểu đồ. Bấm lại chỉ số để thử lại.','danger'));
  }));
  mountWebrtc().catch(()=>{});
  // A history failure stays inside the chart; the rooms and camera remain usable.
  await loadTrend(trend.room, trend.key).catch(()=>{});
}

export function updateDashboard() {
  if(!document.querySelector('#dashboard-board')) return;
  const nextAlerts=priorityAlerts().map(alert=>`${alert.id}:${alert.status}:${alert.value}:${alert.created_at}`).join('|');
  if(nextAlerts!==alertSignature) { document.querySelector('#recent-alerts').innerHTML=recentAlerts(); alertSignature=nextAlerts; icons(); }
  const unresolved=store.alerts.filter(alert=>alert.status==='unresolved').length;
  document.querySelector('#recent-alert-count').textContent=unresolved;
  const stats=summaryStats();
  document.querySelector('#board-rooms-online').textContent=stats.online;
  document.querySelector('#board-rooms-total').textContent=stats.total;
  document.querySelector('#board-connection-note').textContent=connectionNote(stats);
  document.querySelector('#board-people-total').textContent=stats.people;
  document.querySelector('#board-people-note').textContent=peopleNote(stats);
  document.querySelector('#board-alert-total').textContent=stats.alerts;
  document.querySelector('#board-alert-kpi').classList.toggle('has-alerts',stats.alerts>0);
  document.querySelector('#board-alert-note').textContent=stats.alerts?'Mở danh sách để kiểm tra':'Không có cảnh báo cần xử lý';
  const liveLabel=document.querySelector('#board-live-label');
  const liveText=store.system?.mock_mode?'Dữ liệu mô phỏng':store.connected?'Cập nhật trực tiếp':'Đang kết nối lại';
  if(liveLabel.dataset.label!==liveText) {liveLabel.innerHTML=icon('radio')+liveText;liveLabel.dataset.label=liveText;icons();}
  document.querySelectorAll('.board-room').forEach(card=>{const room=store.rooms.find(room=>room.id===card.dataset.roomCard);card.classList.toggle('is-offline',!room?.online);card.classList.toggle('is-auto',room?.mode==='auto');});
  document.querySelectorAll('[data-board-control-note]').forEach(el=>{const room=store.rooms.find(room=>room.id===el.dataset.boardControlNote);if(room){el.textContent=controlNote(room);el.classList.toggle('is-simulated',room.online && room.mode==='auto' && room.automation?.lux_simulated===true);}});
  document.querySelectorAll('.board-room-feedback [data-command-status]').forEach(el=>{if(el.dataset.until && Date.now()>Number(el.dataset.until) && !el.classList.contains('sending')){el.textContent='';delete el.dataset.until;delete el.dataset.tone;}});
  updateCamera();
}
