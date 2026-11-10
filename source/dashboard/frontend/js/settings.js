import {store} from './config.js';
import {SENSORS} from './mock-data.js';
import {api, icon, icons, esc, badge, toast} from './ui.js';
let tab='thresholds',draft;
const labels={temperature:'Nhiệt độ cao',noise:'Độ ồn cao',light:'Ánh sáng thấp',smoke:'Nồng độ khói'};
const descriptions={temperature:'Cảnh báo khi nhiệt độ vượt ngưỡng cho phép.',noise:'Cảnh báo khi âm thanh ảnh hưởng đến việc học. Đơn vị dBFS tương đối (0 là to nhất), micro chưa hiệu chuẩn.',light:'Cảnh báo khi ánh sáng thấp hơn mức tối thiểu.',smoke:'Cảnh báo khi giá trị ADC thô của MQ-2 vượt ngưỡng. Chưa quy đổi ra ppm; cần thử với khói thật để chỉnh.'};

export function renderSettings() {
  tab='thresholds';draft=JSON.parse(JSON.stringify(store.settings));
  return `<div class="page-heading"><div><h1>Cài đặt</h1><p>Điều chỉnh hệ thống phù hợp với môi trường lớp học của bạn.</p></div>${badge(store.system.mock_mode?'Dữ liệu mô phỏng':'Chế độ thiết bị thật',store.system.mock_mode?'success':'warning')}</div><nav class="tabs settings-tabs" aria-label="Nhóm cài đặt">${[['thresholds','sliders-horizontal','Ngưỡng cảnh báo'],['rooms','school','Phòng học'],['system','server','Hệ thống'],['camera','scan-face','Camera & AI']].map(([id,ico,label])=>`<button data-settings-tab="${id}" class="${tab===id?'active':''}">${icon(ico)}${label}</button>`).join('')}</nav><form id="settings-form"><div id="settings-content"></div><div class="settings-save"><span id="settings-save-info">${icon('info')}Thay đổi được áp dụng cho toàn bộ hệ thống.</span><button type="submit" class="btn btn-primary" id="save-settings">${icon('save')} Lưu cài đặt</button></div></form>`;
}

function renderTab() {
  document.querySelectorAll('[data-settings-tab]').forEach(el=>el.classList.toggle('active',el.dataset.settingsTab===tab));
  const target=document.querySelector('#settings-content');
  if(tab==='thresholds')target.innerHTML=`<section class="panel settings-panel"><div class="panel-heading"><div><h3>Ngưỡng cảnh báo môi trường</h3><p>Tự động tạo cảnh báo khi giá trị cảm biến vượt giới hạn.</p></div><span class="settings-panel-icon">${icon('bell-ring')}</span></div>${Object.keys(labels).map(key=>`<div class="threshold-row"><span class="threshold-icon" style="color:${SENSORS[key].color}">${icon(SENSORS[key].icon)}</span><div class="threshold-description"><label for="threshold-${key}">${labels[key]}</label><p>${descriptions[key]}</p></div><div class="threshold-input"><input type="number" class="form-control" id="threshold-${key}" data-threshold="${key}" value="${draft.thresholds[key].value}" min="${SENSORS[key].min}" max="${SENSORS[key].max}" step="0.1" required aria-label="Ngưỡng ${labels[key]}"><span>${SENSORS[key].unit}</span></div><label class="device-switch"><input type="checkbox" role="switch" data-threshold-enabled="${key}" ${draft.thresholds[key].enabled?'checked':''} aria-label="Bật cảnh báo ${labels[key]}"><span class="switch-track"></span></label></div>`).join('')}<div class="threshold-help">${icon('shield-check')}Cảnh báo được ghi nhận tự động, tối đa một sự kiện cùng loại mỗi 5 phút cho từng phòng.</div></section>`;
  if(tab==='rooms')target.innerHTML=`<div class="room-grid">${draft.rooms.map((r,i)=>`<section class="panel settings-panel"><div class="panel-heading"><h3>${icon('school')} ${esc(r.name)}</h3><span class="subtle-tag">${r.id.toUpperCase()}</span></div><div class="settings-fields"><label>Tên phòng<input class="form-control" data-room-setting="${i}:name" value="${esc(r.name)}" maxlength="60" required></label><label>Tên lớp<input class="form-control" data-room-setting="${i}:class_name" value="${esc(r.class_name)}" maxlength="60" required></label><label>Sức chứa (người)<input type="number" class="form-control" data-room-setting="${i}:capacity" value="${r.capacity}" min="1" max="100" required></label></div></section>`).join('')}</div>`;
  if(tab==='system')target.innerHTML=`<section class="panel settings-panel"><div class="panel-heading"><div><h3>${icon('server')} Trạng thái hệ thống</h3><p>Thông tin kết nối và chế độ vận hành.</p></div>${badge('v1.0.0','muted',false)}</div><div class="system-setting-row"><div><strong>Chế độ mô phỏng</strong><p>Dữ liệu cảm biến và AI được tạo bởi backend.</p></div>${badge(store.system.mock_mode?'Đang bật':'Đang tắt',store.system.mock_mode?'success':'muted')}</div>${Object.entries(store.system.services).map(([key,status])=>`<div class="system-setting-row"><strong>${{'4g':'Kết nối 4G',mqtt:'MQTT Broker',raspberry:'Raspberry Pi',ai:'AI Analytics',camera:'Camera Gateway'}[key]}</strong>${badge(status==='online'?'Online':status==='offline'?'Offline':'Chưa cấu hình',status==='online'?'success':'muted')}</div>`).join('')}<div class="threshold-help">${icon('info')}Chuyển MOCK_MODE bằng biến môi trường khi khởi động backend. Xem hướng dẫn cấu hình MQTT và camera trong README.</div></section>`;
  if(tab==='camera')target.innerHTML=`<section class="panel settings-panel"><div class="panel-heading"><div><h3>${icon('scan-face')} Camera & AI</h3><p>Cấu hình hiển thị mặc định cho camera phòng học.</p></div></div><div class="system-setting-row"><div><strong>Chất lượng mặc định</strong><p>Độ phân giải khi xem và chụp ảnh camera mô phỏng.</p></div><select id="setting-quality" class="form-select quality-select">${['360p','720p','1080p'].map(q=>`<option ${q===draft.camera.quality?'selected':''}>${q}</option>`).join('')}</select></div><div class="system-setting-row"><div><strong>AI Overlay</strong><p>Hiển thị khung phát hiện người trên camera.</p></div><label class="device-switch"><input type="checkbox" role="switch" id="setting-overlay" ${draft.camera.overlay?'checked':''} aria-label="AI Overlay mặc định"><span class="switch-track"></span></label></div><div class="threshold-help">${icon('info')}${store.system.mock_mode?'YOLO và nhận diện khuôn mặt đang dùng dữ liệu giả lập. Kết nối AI thật ở giai đoạn tiếp theo.':'Cấu hình WebRTC và RTSP bằng biến môi trường trên backend.'}</div></section>`;
  icons();
}

function captureDraft() {
  document.querySelectorAll('[data-threshold]').forEach(el=>draft.thresholds[el.dataset.threshold].value=Number(el.value));
  document.querySelectorAll('[data-threshold-enabled]').forEach(el=>draft.thresholds[el.dataset.thresholdEnabled].enabled=el.checked);
  document.querySelectorAll('[data-room-setting]').forEach(el=>{const [i,key]=el.dataset.roomSetting.split(':');draft.rooms[i][key]=key==='capacity'?Number(el.value):el.value;});
  if(document.querySelector('#setting-quality'))draft.camera.quality=document.querySelector('#setting-quality').value;
  if(document.querySelector('#setting-overlay'))draft.camera.overlay=document.querySelector('#setting-overlay').checked;
}

export function mountSettings() {
  renderTab();
  document.querySelectorAll('[data-settings-tab]').forEach(el=>el.onclick=()=>{
    if(!document.querySelector('#settings-form').reportValidity())return;
    captureDraft();tab=el.dataset.settingsTab;renderTab();
  });
  document.querySelector('#settings-form').onsubmit=async event=>{
    event.preventDefault();captureDraft();const button=document.querySelector('#save-settings');button.disabled=true;button.innerHTML=icon('loader-circle')+' Đang lưu...';icons();
    try {const result=await api('/settings',{method:'PUT',body:JSON.stringify(draft)});store.settings=result.settings;document.querySelector('#settings-save-info').textContent='Đã lưu lúc '+new Date().toLocaleTimeString('vi-VN');toast('Đã lưu cài đặt thành công.');}catch(e){toast(e.message,'danger');}finally{button.disabled=false;button.innerHTML=icon('save')+' Lưu cài đặt';icons();}
  };
}
