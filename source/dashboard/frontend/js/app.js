import {disposeRoomScene} from './room-scene.js';
import {initSafety} from './camera-safety.js';
import {initFaceEnrollment} from './face-enrollment.js';
import {store} from './config.js';
import {renderLayout} from './layout.js';
import {api,icon,icons,esc,toast,confirmCommand,updateReadings,dateTime,canControl} from './ui.js';
import {startRealtime} from './websocket.js';
import {renderDashboard,mountDashboard,updateDashboard} from './dashboard.js';
import {renderRooms,renderRoom,mountRoom,updateRooms,holdMessage} from './rooms.js';
import {renderCamera,mountCamera,updateCamera} from './camera.js';
import {renderHistory,mountHistory} from './history.js';
import {renderAlerts,mountAlerts,updateAlerts,resolveAlert} from './alerts.js';
import {renderSettings,mountSettings} from './settings.js';
import {destroyCharts,updateLiveCharts} from './charts.js';

const titles={dashboard:'Tổng quan',rooms:'Phòng học',room:'Phòng học',camera:'Camera & AI',history:'Lịch sử',alerts:'Cảnh báo',settings:'Cài đặt'};
let currentParts=[],navigation=0;

function shell() {
  document.querySelector('#app').innerHTML=renderLayout(store);
  document.querySelector('#sidebar-collapse').onclick=event=>{const collapsed=document.body.classList.toggle('sidebar-collapsed');event.currentTarget.setAttribute('aria-expanded',String(!collapsed));};
  document.querySelector('#menu-toggle').onclick=()=>document.body.classList.toggle('sidebar-open');
  document.querySelector('#sidebar-backdrop').onclick=()=>document.body.classList.remove('sidebar-open');
  document.querySelector('#profile-button').onclick=()=>{const pop=document.querySelector('#profile-popover');pop.hidden=!pop.hidden;};
  document.addEventListener('click',e=>{if(!e.target.closest('#profile-button,#profile-popover'))document.querySelector('#profile-popover').hidden=true;});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){document.body.classList.remove('sidebar-open');document.querySelector('#profile-popover').hidden=true;}});
  const tick=()=>{document.querySelector('#header-clock').textContent=dateTime(new Date(),{second:'2-digit'});};tick();setInterval(tick,1000);
  document.querySelector('#main-content').addEventListener('change',handleChange);
  document.querySelector('#main-content').addEventListener('click',handleClick);
  document.querySelector('#smoke-alarm-banner').addEventListener('click',handleClick);
  updateHeader();icons();
}

function updateHeader() {
  if(!document.querySelector('#header-services'))return;
  const labels={'4g':'4G',mqtt:'MQTT',raspberry:'Raspberry Pi',ai:'AI',camera:'Camera'};
  document.querySelector('#header-services').innerHTML=Object.entries(labels).map(([key,label])=>{const state=store.system?.services[key];return `<span class="service-status ${state==='online'?'online':state==='offline'?'offline':'unconfigured'}" title="${label}: ${store.system?.mock_mode?'Online (mô phỏng)':state}"><span class="status-dot"></span>${label}</span>`;}).join('');
  const alerts=store.alerts.filter(a=>a.status==='unresolved').length;
  document.querySelector('#nav-alert-count').textContent=alerts||'';
  document.querySelector('#nav-alert-count').hidden=!alerts;
  document.querySelector('#notification-dot').hidden=!alerts;
  document.querySelector('#connection-banner').hidden=store.connected;
  const alarms=store.rooms.filter(r=>r.smoke_alarm),banner=document.querySelector('#smoke-alarm-banner');
  if(!banner.querySelector('[data-pending]')){
    banner.hidden=!alarms.length;
    banner.innerHTML=alarms.map(r=>`<div>${icon('flame')}<span><strong>${esc(r.name)}</strong> · Phát hiện khói${r.alarm_muted?' · đã tắt loa':' · loa đang kêu'}</span>${r.alarm_muted?'':`<button class="btn btn-sm btn-light" data-mute-alarm="${r.id}" ${canControl(r)&&store.connected?'':'disabled'}>${icon('volume-x')}Tắt loa</button>`}</div>`).join('');
    icons();
  }
  document.querySelector('.sidebar-system strong').textContent=store.connected?'Hệ thống sẵn sàng':'Đang kết nối lại';
  document.querySelector('#room-subnav').querySelectorAll('[data-room-nav]').forEach(el=>{const room=store.rooms.find(r=>r.id===el.dataset.roomNav);if(room){el.querySelector('span').textContent=room.name+' · '+room.class_name.replace('Lớp ','');el.querySelector('.sidebar-room-dot').classList.toggle('offline',!room.online);}});
}

async function navigate() {
  const token=++navigation;
  disposeRoomScene();
  currentParts=location.hash.slice(1).split('/').filter(Boolean);
  if(!currentParts.length){const initial=location.pathname.split('/').pop().replace('.html','');currentParts=[titles[initial]?initial:'dashboard'];}
  const page=currentParts[0],main=document.querySelector('#main-content');
  document.title=`${titles[page]||'Smart Classroom'} · THPT Trần Văn Ơn · Smart Classroom`;
  document.querySelector('#breadcrumb-current').textContent=titles[page]||'Trang không tồn tại';
  document.querySelectorAll('[data-nav]').forEach(el=>el.classList.toggle('active',el.dataset.nav===(page==='room'?'rooms':page)));
  document.querySelectorAll('[data-room-nav]').forEach(el=>el.classList.toggle('active',page==='room'&&el.dataset.roomNav===currentParts[1]));
  document.body.classList.remove('sidebar-open');destroyCharts();
  main.innerHTML='<div class="loading-state"><div class="spinner-border spinner-border-sm"></div> Đang tải không gian làm việc...</div>';
  try {
    const routes={dashboard:[renderDashboard,mountDashboard],rooms:[renderRooms,()=>{}],room:[renderRoom,mountRoom],camera:[renderCamera,mountCamera],history:[renderHistory,mountHistory],alerts:[renderAlerts,mountAlerts],settings:[renderSettings,mountSettings]};
    if(!routes[page]){main.innerHTML='<div class="empty-state"><h1>Trang không tồn tại</h1><a class="btn btn-primary" href="#dashboard">Về Dashboard</a></div>';return;}
    const [render,mount]=routes[page];const html=await render(currentParts);if(token!==navigation)return;
    main.innerHTML=html;icons();window.scrollTo(0,0);await mount(currentParts);
  }catch(error){if(token!==navigation)return;main.innerHTML=`<div class="empty-state">${icon('wifi-off')}<h3>Không tải được trang</h3><p>${esc(error.message)}</p><button class="btn btn-primary" id="retry-page">Thử lại</button></div>`;document.querySelector('#retry-page').onclick=navigate;icons();}
}

// After a failed or unconfirmed command, show what the ESP32 last reported instead of what was asked for.
async function resync() {
  try { store.rooms=await api('/rooms'); } catch { /* the next WebSocket snapshot resyncs */ }
  updateReadings();updateRooms();updateDashboard();
}

async function handleChange(event) {
  const input=event.target.closest('[data-control]');if(!input)return;
  const [room,key]=input.dataset.control.split(':'),next=input.checked,target=store.rooms.find(r=>r.id===room),light=key==='relay1'?'đèn 1':'đèn 2';
  const message=document.querySelector(`[data-command-status="${room}:${key}"]`);
  if(target?.mode==='auto'){input.checked=!next;toast('Phòng đang AUTO: ESP32 tự điều khiển đèn. Chuyển sang MANUAL trước.','danger');return;}
  input.disabled=true;input.dataset.pending='true';
  if(message){message.textContent='Đang chờ ESP32 xác nhận…';message.classList.add('sending');}
  try {const result=await api(`/rooms/${room}/relays`,{method:'POST',body:JSON.stringify({[key]:next})});Object.assign(target,result.room);holdMessage(message,`ESP32 đã xác nhận · ${target[key]?'BẬT':'TẮT'}`,'success');toast(`ESP32 đã ${target[key]?'bật':'tắt'} ${light} · ${target.name}`);}
  catch(error){input.checked=!next;holdMessage(message,error.message,'danger',10000);toast(error.message,'danger');await resync();}
  finally{delete input.dataset.pending;message?.classList.remove('sending');updateReadings();updateRooms();}
}

async function changeMode(button) {
  const [roomId,mode]=button.dataset.mode.split(':'),room=store.rooms.find(r=>r.id===roomId);
  if(!room||button.getAttribute('aria-pressed')==='true')return;
  const group=button.closest('[data-mode-group]'),note=document.querySelector(`[data-mode-note="${roomId}"]`);
  group.dataset.pending='true';group.querySelectorAll('button').forEach(b=>{b.disabled=true;});button.classList.add('pending');
  holdMessage(note,`Đang chờ ESP32 xác nhận chế độ ${mode.toUpperCase()}…`,'pending',60000);
  try {const result=await api(`/rooms/${roomId}/mode`,{method:'POST',body:JSON.stringify({mode})});Object.assign(room,result.room);holdMessage(note,`ESP32 đã chuyển sang ${mode.toUpperCase()}.`,'success');toast(`${room.name}: ESP32 đã chuyển sang ${mode.toUpperCase()}`);}
  catch(error){holdMessage(note,error.message,'danger',10000);toast(error.message,'danger');await resync();}
  finally{delete group.dataset.pending;button.classList.remove('pending');updateRooms();updateReadings();}
}

async function muteAlarm(button) {
  // No confirm dialog: silencing the siren must take one tap.
  const room=store.rooms.find(r=>r.id===button.dataset.muteAlarm);
  button.disabled=true;button.dataset.pending='true';
  try {const result=await api(`/rooms/${room.id}/alarm/mute`,{method:'POST'});Object.assign(room,result.room);toast('Đã tắt loa báo khói · '+room.name);}
  catch(error){toast(error.message,'danger');}
  finally{delete button.dataset.pending;updateHeader();}
}

async function handleClick(event) {
  const resolve=event.target.closest('[data-resolve]');if(resolve){await resolveAlert(resolve);return;}
  const mode=event.target.closest('[data-mode]');if(mode){await changeMode(mode);return;}
  const mute=event.target.closest('[data-mute-alarm]');if(mute){await muteAlarm(mute);return;}
  const button=event.target.closest('[data-speaker]');if(!button)return;
  const room=store.rooms.find(r=>r.id===button.dataset.speaker);
  if(!await confirmCommand('Phát cảnh báo trong phòng?',`Loa cảnh báo tại ${room.name} · ${room.class_name} sẽ phát thông báo.${store.system.mock_mode?' Trong chế độ demo, âm thanh chỉ được mô phỏng.':''}`))return;
  button.disabled=true;button.dataset.pending='true';button.innerHTML=icon('audio-lines')+' Đang phát...';icons();
  try {await api(`/rooms/${room.id}/speaker`,{method:'POST',body:JSON.stringify({speaker:'warning'})});button.innerHTML=icon('circle-check')+' Đã phát cảnh báo';toast('Đã phát cảnh báo · '+room.name);}
  catch(error){toast(error.message,'danger');button.innerHTML=icon('volume-2')+' Thử lại';}
  finally{setTimeout(()=>{delete button.dataset.pending;button.disabled=!store.connected;button.innerHTML=icon('volume-2')+' Phát cảnh báo';icons();},1500);}
}

window.addEventListener('hashchange',navigate);
window.addEventListener('realtime',()=>{updateHeader();updateReadings();updateDashboard();updateRooms();updateAlerts();updateLiveCharts(store.rooms);});
window.addEventListener('connection-change',()=>{updateHeader();updateReadings();updateRooms();updateDashboard();});

let signingIn=false;
function showLogin(message='') {
  signingIn=true;
  document.querySelector('#app').innerHTML=`<main class="login-screen"><form class="panel login-card" id="login-form"><img class="login-logo" src="/assets/tran-van-on-logo.png" alt="Logo Trường THPT Trần Văn Ơn" width="1280" height="1280"><h1>Đăng nhập</h1><p>Đăng nhập để xem và quản lý hệ thống Smart Classroom.</p><label class="form-label" for="login-username">Tên đăng nhập</label><input class="form-control" id="login-username" autocomplete="username" required maxlength="32"><label class="form-label" for="login-password">Mật khẩu</label><input class="form-control" id="login-password" type="password" autocomplete="current-password" required><p class="login-error" id="login-error" role="alert">${esc(message)}</p><button class="btn btn-primary w-100" type="submit">Đăng nhập</button></form></main>`;
  document.querySelector('#login-username').focus();
  document.querySelector('#login-form').onsubmit=async event=>{
    event.preventDefault();const button=event.target.querySelector('button');button.disabled=true;
    try {await api('/auth/login',{method:'POST',body:JSON.stringify({username:document.querySelector('#login-username').value,password:document.querySelector('#login-password').value})});location.reload();}
    catch(error){document.querySelector('#login-error').textContent=error.message;button.disabled=false;}
  };
}
// Any 401 (expired session, account removed) or a WebSocket closed with 4401 leads back to the sign-in form.
window.addEventListener('auth-required',()=>{if(!signingIn)showLogin(store.user?'Phiên đăng nhập đã hết. Vui lòng đăng nhập lại.':'');});
document.addEventListener('click',async event=>{if(event.target.closest('[data-logout]')){await api('/auth/logout',{method:'POST'}).catch(()=>{});location.reload();}});

async function boot() {
  try {
    store.user=await api('/auth/me');
    const [rooms,alerts,system,settings]=await Promise.all([api('/rooms'),api('/alerts'),api('/system/status'),api('/settings')]);
    Object.assign(store,{rooms,alerts,system,settings});shell();startRealtime();await navigate();
  }catch(error){if(signingIn)return;document.querySelector('#app').innerHTML=`<div class="boot-error">${icon('server-off')}<h1>Chưa kết nối được máy chủ</h1><p>${esc(error.message)}</p><p>Khởi động FastAPI và truy cập http://localhost:8000.</p><button class="btn btn-primary" id="retry-boot">Kết nối lại</button></div>`;icons();document.querySelector('#retry-boot').onclick=boot;}
}
initFaceEnrollment();
initSafety();
boot();
