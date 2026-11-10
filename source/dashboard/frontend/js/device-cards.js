import {store} from './config.js';
import {DEVICES} from './mock-data.js';
import {icon, esc, metric, onlineBadge, lightState, modeLabel, breached, canControl} from './ui.js';

function online(room,device) { return device.type==='camera'?room.camera_online===true:room.online===true; }
function sensorKeys(device) { return device.id==='temperature'?['temperature','humidity']:[device.id]; }
function warning(room,device) { return online(room,device)&&!(device.id==='smoke'&&room.mq2_warming_up)&&sensorKeys(device).some(key=>breached(room,key)); }
function health(room,device) {
  if(!online(room,device))return 'Ngoại tuyến';
  if(device.type==='light')return room[device.id]==null?'Chưa có trạng thái':modeLabel(room);
  if(device.id==='smoke'&&room.mq2_warming_up)return 'Đang làm nóng';
  if(device.type==='sensor'&&sensorKeys(device).some(key=>room[key]==null))return 'Chưa đủ dữ liệu';
  if(warning(room,device))return device.id==='light'?'Ánh sáng thấp':'Vượt ngưỡng';
  if(device.type==='sensor'&&!sensorKeys(device).some(key=>store.settings?.thresholds?.[key]?.enabled))return 'Đang đo';
  return device.type==='sensor'?'Trong ngưỡng':'Đã kết nối';
}
function state(room,device) {
  if(device.type==='light')return lightState(room,device.id);
  if(device.type==='camera')return online(room,device)?'Đã kết nối':'Chưa kết nối';
  if(device.type==='speaker')return !room.online?'Ngoại tuyến':room.speaker?'Đang phát':'Chờ lệnh';
  return online(room,device)?'Đã kết nối':'Ngoại tuyến';
}
function body(room,device) {
  if(device.type==='sensor') {
    const keys=sensorKeys(device);
    return `<div class="device-sensor-values ${keys.length===2?'is-dual':''}">${keys.map(key=>metric(room,key)).join('')}</div>`;
  }
  if(device.type==='controller')return `<div class="device-controller-values"><div><span>Wi-Fi</span><strong data-card-state>${esc(state(room,device))}</strong></div><div><span>Giao thức</span><strong>MQTT <small>· QoS 1</small></strong></div></div><span class="device-art" aria-hidden="true">${icon('cpu')}</span>`;
  const label=device.type==='light'?'Trạng thái đèn':device.type==='camera'?'Luồng camera':'Trạng thái loa';
  return `<div class="device-state-value"><span>${label}</span><strong ${device.type==='light'?`data-light-state="${room.id}:${device.id}"`:''} data-card-state>${esc(state(room,device))}</strong><small>${device.type==='light'?'Điều khiển tại menu đèn':device.type==='camera'?'Raspberry Pi · WebRTC':'Phát thông báo khi cần'}</small></div><span class="device-art" aria-hidden="true">${icon(device.icon)}</span>`;
}
function action(room,device) {
  if(device.type==='camera')return `<a class="btn btn-outline-primary" href="#camera/${room.id}">${icon('video')}Xem camera</a>`;
  if(device.type==='speaker')return `<button class="btn btn-primary" data-speaker="${room.id}" ${!room.online||!canControl(room)?'disabled':''}>${icon('volume-2')}Phát cảnh báo</button>`;
  return '';
}

export function deviceCards(room) {
  return `<div class="devices-grid room-devices-grid device-inventory" data-device-cards="${room.id}">${DEVICES.map(device=>`
    <article class="panel device-tile type-${device.type} device-kind-${device.id} ${!online(room,device)?'is-offline':''} ${warning(room,device)?'is-warning':''} ${device.type==='light'&&room.online&&room[device.id]===true?'is-on':''}" data-device-card="${device.id}" aria-label="${esc(device.name)}">
      <div class="device-tile-head"><span class="device-icon">${icon(device.icon)}</span><div><h3>${esc(device.name)}</h3><p>${esc(device.model)}</p></div><span data-card-online>${onlineBadge(online(room,device))}</span></div>
      <div class="device-tile-content">${body(room,device)}</div>
      <div class="device-tile-action">${action(room,device)}</div>
      <footer class="device-tile-foot"><span title="${esc(device.location)}">${icon('map-pin')}${esc(device.location)}</span><strong data-card-health>${esc(health(room,device))}</strong></footer>
    </article>`).join('')}</div>`;
}

export function updateDeviceCards() {
  document.querySelectorAll('[data-device-cards]').forEach(grid=>{
    const room=store.rooms.find(item=>item.id===grid.dataset.deviceCards);if(!room)return;
    grid.querySelectorAll('[data-device-card]').forEach(card=>{
      const device=DEVICES.find(item=>item.id===card.dataset.deviceCard);if(!device)return;
      const live=online(room,device);
      card.classList.toggle('is-offline',!live);card.classList.toggle('is-warning',warning(room,device));
      card.classList.toggle('is-on',device.type==='light'&&room.online&&room[device.id]===true);
      card.querySelector('[data-card-online]').innerHTML=onlineBadge(live);
      card.querySelector('[data-card-health]').textContent=health(room,device);
      const reading=card.querySelector('[data-card-state]');if(reading)reading.textContent=state(room,device);
      const speaker=card.querySelector('[data-speaker]');
      if(speaker&&!speaker.dataset.pending)speaker.disabled=!room.online||!canControl(room)||!store.connected;
    });
  });
}
