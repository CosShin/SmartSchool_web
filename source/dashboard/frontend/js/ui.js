import { CONFIG, store } from './config.js';
import { SENSORS } from './mock-data.js';

export const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
export const icon = (name, cls = '') => `<i data-lucide="${name}" class="${cls}" aria-hidden="true"></i>`;
export const icons = () => window.lucide?.createIcons({attrs: {'stroke-width': 1.75}});
export function dateTime(value, options = {}) { return value ? new Intl.DateTimeFormat(CONFIG.locale, {timeZone: CONFIG.timezone, hour:'2-digit', minute:'2-digit', ...options}).format(new Date(value)) : '—'; }
export function badge(label, tone = 'success', dot = true) { return `<span class="status-badge ${tone}">${dot ? '<span class="status-dot"></span>' : ''}${esc(label)}</span>`; }
export const onlineBadge = online => badge(online ? 'Online' : 'Offline', online ? 'success' : 'muted');
// The ESP32 owns relays and mode: an offline room or an unreported value shows "—", never a remembered ON/OFF.
export const lightState = (room, key) => !room.online || room[key] == null ? '—' : room[key] ? 'BẬT' : 'TẮT';
export const modeLabel = room => !room.online ? '—' : room.mode === 'auto' ? 'AUTO' : room.mode === 'manual' ? 'MANUAL' : 'Chưa báo';
const SOURCES = {auto: 'AUTO', automation: 'AUTO', dashboard: 'Dashboard', mqtt: 'Lệnh MQTT', boot: 'Board khởi động', button: 'Nút vật lý', physical_button: 'Nút vật lý', esp32: 'ESP32 (nút hoặc AUTO)'};
export const sourceLabel = source => source ? SOURCES[source] || source : '—';
export function canControl(room) {
  const user = store.user, rooms = user?.rooms || [];
  return Boolean(user && (user.role === 'admin' || (user.role === 'controller' && (rooms.includes('*') || rooms.includes(room.id)))));
}
export function since(iso) {
  if (!iso) return 'chưa có';
  const seconds = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  if (seconds < 5) return 'vừa xong';
  if (seconds < 60) return `${seconds} giây trước`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} phút trước`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} giờ trước`;
  return dateTime(iso, {day: '2-digit', month: '2-digit'});
}
export function value(room, key) { return room.online && room[key] != null ? Number(room[key]).toLocaleString(CONFIG.locale, {maximumFractionDigits: 1}) : '—'; }
export function breached(room, key) {
  const rule = store.settings?.thresholds?.[key];
  return Boolean(room.online && room[key] != null && rule?.enabled && (key === 'light' ? room[key] < rule.value : room[key] > rule.value));
}
// The threshold tick sits at 3/4 of the bar (1/4 for light, which alarms when low), so "past the tick" always means out of range.
// Measured from the sensor's minimum, so negative scales (relative dBFS) fill the bar the right way.
export function scale(room, key) {
  const rule = store.settings?.thresholds?.[key], live = room.online && room[key] != null, {min, max} = SENSORS[key];
  if (!rule?.enabled) return {pos: live ? Math.max(0, Math.min(100, (room[key] - min) / (max - min) * 100)) : 0, tick: null, note: ''};
  const tick = key === 'light' ? 25 : 75;
  return {pos: live ? Math.max(0, Math.min(100, (room[key] - min) / (rule.value - min) * tick)) : 0, tick, note: `${key === 'light' ? 'Tối thiểu' : 'Ngưỡng'} ${rule.value} ${SENSORS[key].unit}`};
}
export function metric(room, key) {
  const meta = SENSORS[key], bar = scale(room, key);
  return `<div class="room-metric ${breached(room,key) ? 'is-warning' : ''}">${icon(meta.icon)}<div><span class="metric-label">${meta.label}</span><strong data-reading="${room.id}:${key}">${value(room,key)}<small> ${meta.unit}</small></strong><span class="metric-scale"><i style="width:${bar.pos}%"></i>${bar.tick ? `<b style="left:${bar.tick}%"></b>` : ''}</span><span class="metric-note">${bar.note}</span></div></div>`;
}
export function empty(title = 'Chưa có dữ liệu', description = 'Thử thay đổi bộ lọc hoặc chọn khoảng thời gian khác.', name = 'inbox') { return `<div class="empty-state">${icon(name)}<h3>${title}</h3><p>${description}</p></div>`; }
export function toast(message, tone = 'success') {
  const el = document.createElement('div');
  el.className = `app-toast ${tone}`;
  el.setAttribute('role', tone === 'danger' ? 'alert' : 'status');
  el.innerHTML = `${icon(tone === 'danger' ? 'circle-alert' : 'circle-check')}<span>${esc(message)}</span><button aria-label="Đóng thông báo">${icon('x')}</button>`;
  el.querySelector('button').onclick = () => el.remove();
  document.querySelector('#toasts').append(el); icons();
  while(document.querySelector('#toasts').children.length>3)document.querySelector('#toasts').firstElementChild.remove();
  setTimeout(() => el.remove(), 4500);
}
export async function api(path, options = {}) {
  const response = await fetch(CONFIG.api + path, { ...options, headers: {'Content-Type':'application/json', ...options.headers} });
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new CustomEvent('auth-required'));
    const data = await response.json().catch(() => ({}));
    const error=new Error(typeof data.detail === 'string' ? data.detail : `Yêu cầu không thành công (${response.status})`);
    error.status=response.status;
    throw error;
  }
  return response.json();
}
export function confirmCommand(title, message) {
  return new Promise(resolve => {
    const dialog = document.querySelector('#confirm-dialog');
    dialog.querySelector('#dialog-title').textContent = title;
    dialog.querySelector('#dialog-message').textContent = message;
    dialog.querySelector('#dialog-icon').innerHTML = icon('volume-2');
    dialog.returnValue = ''; icons(); dialog.showModal();
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), {once: true});
  });
}
export function roomOptions(selected) { return store.rooms.map(r => `<option value="${r.id}" ${r.id===selected?'selected':''}>${esc(r.name)} · ${esc(r.class_name)}</option>`).join(''); }
// Relays are switchable only when the room is online, in MANUAL (or not reporting a mode) and the user may control it.
export const relayLocked = room => !room.online || !store.connected || room.mode === 'auto' || !canControl(room);
export function switchControl(room, key, label, {liveOnly=false,ariaLabel=label}={}) { return `<label class="device-switch"><span>${esc(label)}</span><input type="checkbox" role="switch" aria-label="${esc(ariaLabel)}" data-control="${room.id}:${key}" ${liveOnly?'data-live-only':''} ${room[key]&&(!liveOnly||room.online)?'checked':''} ${relayLocked(room)?'disabled':''}><span class="switch-track"></span></label>`; }
export function updateReadings() {
  document.querySelectorAll('[data-reading]').forEach(el => {
    const [id,key] = el.dataset.reading.split(':'); const room = store.rooms.find(r=>r.id===id);
    if (!room) return;
    const unit = SENSORS[key]?.unit;
    el.innerHTML = `${value(room,key)}${unit?`<small> ${unit}</small>`:''}`;
    const box = el.closest('.room-metric');
    box?.classList.toggle('is-warning',breached(room,key));
    const bar = box?.querySelector('.metric-scale > i');
    if (bar) bar.style.width = `${scale(room,key).pos}%`;
  });
  document.querySelectorAll('[data-control]').forEach(el => {
    const [id,key] = el.dataset.control.split(':'); const room = store.rooms.find(r=>r.id===id);
    if (room && !el.dataset.pending) { el.checked = room[key] === true && (!el.hasAttribute('data-live-only') || room.online); el.disabled = relayLocked(room); }
  });
  document.querySelectorAll('[data-online]').forEach(el=>{
    const [id,key]=el.dataset.online.split(':');const room=store.rooms.find(r=>r.id===id);
    if(room)el.innerHTML=onlineBadge(room[key]);
  });
  document.querySelectorAll('[data-plan-relay]').forEach(el=>{
    const [id,key]=el.dataset.planRelay.split(':');const room=store.rooms.find(r=>r.id===id);
    if(room)el.classList.toggle('is-on',room.online&&room[key]===true);
  });
  document.querySelectorAll('[data-plan-sensor]').forEach(el=>{
    const [id,key]=el.dataset.planSensor.split(':');const room=store.rooms.find(r=>r.id===id);
    if(room)el.classList.toggle('is-alert',breached(room,key));
  });
  document.querySelectorAll('[data-smoke-state]').forEach(el=>{
    const room=store.rooms.find(r=>r.id===el.dataset.smokeState);if(!room)return;
    const warning=breached(room,'smoke');el.classList.toggle('warning',warning);
    el.querySelector('span').textContent=!room.online?'Khói: —':warning?'Khói vượt ngưỡng':'Khói bình thường';
  });
  document.querySelectorAll('[data-speaker]').forEach(el=>{
    const room=store.rooms.find(r=>r.id===el.dataset.speaker);if(!el.dataset.pending)el.disabled=!room?.online||!store.connected||!canControl(room);
  });
}
