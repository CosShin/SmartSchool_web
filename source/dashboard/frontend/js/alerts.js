import {store} from './config.js';
import {ALERT_TYPES} from './mock-data.js';
import {api, icon, icons, esc, badge, dateTime, roomOptions, toast, empty} from './ui.js';
let filter={status:'all',room:'all',type:'all'},page=1;

export function renderAlerts() {
  filter={status:'all',room:'all',type:'all'};page=1;
  return `<div class="page-heading"><div><h1>Trung tâm cảnh báo</h1><p>Theo dõi sự kiện và chủ động giữ cho lớp học luôn an toàn.</p></div><a href="#settings" class="btn btn-outline-primary">${icon('sliders-horizontal')} Cấu hình ngưỡng</a></div><div class="alert-summary" id="alert-summary"></div><section class="panel"><div class="panel-heading alert-filters"><div><h3>Danh sách cảnh báo</h3><p>Tất cả sự kiện được ghi nhận trong hệ thống</p></div><div class="d-flex gap-2 flex-wrap"><select id="alerts-room" class="form-select" aria-label="Lọc phòng"><option value="all">Tất cả phòng</option>${roomOptions('all')}</select><select id="alerts-type" class="form-select" aria-label="Loại cảnh báo"><option value="all">Tất cả loại</option>${Object.entries(ALERT_TYPES).map(([k,m])=>`<option value="${k}">${m.label}</option>`).join('')}</select><select id="alerts-status" class="form-select" aria-label="Trạng thái cảnh báo"><option value="all">Tất cả trạng thái</option><option value="unresolved">Chưa xử lý</option><option value="resolved">Đã xử lý</option></select></div></div><div id="alerts-table"></div></section><div class="info-note">${icon('info')}Cảnh báo gồm ngưỡng cảm biến và tín hiệu camera AI. Kiểm tra hình ảnh trước khi xác nhận sự kiện camera. Xử lý cảnh báo sẽ lưu thời gian xác nhận.</div>`;
}

export function updateAlerts() {
  if(!document.querySelector('#alerts-table'))return;
  const unresolved=store.alerts.filter(a=>a.status==='unresolved').length;
  document.querySelector('#alert-summary').innerHTML=[['bell-ring','Chưa xử lý',unresolved,'amber'],['circle-check','Đã xử lý',store.alerts.length-unresolved,'green'],['list-filter','Tổng sự kiện',store.alerts.length,'blue']].map(([i,l,n,c])=>`<article class="panel alert-summary-card"><span class="summary-icon ${c}">${icon(i)}</span><div><span>${l}</span><strong>${n}</strong></div></article>`).join('');
  const rows=store.alerts.filter(a=>(filter.status==='all'||a.status===filter.status)&&(filter.room==='all'||a.room_id===filter.room)&&(filter.type==='all'||a.type===filter.type));
  page=Math.max(1,Math.min(page,Math.ceil(rows.length/10)));
  document.querySelector('#alerts-table').innerHTML=rows.length?`<div class="table-responsive"><table class="data-table alert-table"><thead><tr><th>Thời gian</th><th>Phòng học</th><th>Loại cảnh báo</th><th>Giá trị</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>${rows.slice((page-1)*10,page*10).map(a=>{const t=ALERT_TYPES[a.type]||{label:a.type,tone:'warning',unit:'',icon:'triangle-alert'};return `<tr><td><strong>${dateTime(a.created_at,{second:'2-digit'})}</strong><span class="table-subtext">${dateTime(a.created_at,{hour:undefined,minute:undefined,day:'2-digit',month:'2-digit',year:'numeric'})}</span></td><td>${esc(store.rooms.find(r=>r.id===a.room_id)?.name||'Hệ thống')}</td><td><span class="table-alert-type ${t.tone}">${icon(t.icon)}${esc(t.label)}</span>${a.source==='camera_ai'?`<a class="alert-evidence" href="#camera/${esc(a.room_id)}">${esc(cameraEvidence(a))} · Xem camera</a>`:''}</td><td><strong>${esc(a.value??'—')}</strong> <span class="text-muted">${t.unit}</span></td><td>${badge(a.status==='resolved'?'Đã xử lý':'Chưa xử lý',a.status==='resolved'?'success':'warning')}</td><td>${a.status==='unresolved'?`<button class="btn btn-sm btn-outline-primary" data-resolve="${a.id}">${icon('check')} Xử lý</button>`:`<span class="resolved-check" title="${esc(dateTime(a.resolved_at,{second:'2-digit'}))}">${icon('circle-check')} Đã xác nhận</span>`}</td></tr>`;}).join('')}</tbody></table></div><div class="pagination-bar"><span>${rows.length} cảnh báo</span><div><button class="pagination-button" id="alerts-prev" ${page===1?'disabled':''} aria-label="Trang trước">${icon('chevron-left')}</button><span>Trang ${page} / ${Math.ceil(rows.length/10)}</span><button class="pagination-button" id="alerts-next" ${page*10>=rows.length?'disabled':''} aria-label="Trang sau">${icon('chevron-right')}</button></div></div>`:empty('Không có cảnh báo phù hợp','Hệ thống sẽ hiển thị sự kiện mới tại đây.','shield-check');
  document.querySelector('#alerts-prev')?.addEventListener('click',()=>{page--;updateAlerts();});document.querySelector('#alerts-next')?.addEventListener('click',()=>{page++;updateAlerts();});icons();
}

export function mountAlerts() {
  ['room','type','status'].forEach(key=>document.querySelector(`#alerts-${key}`).onchange=e=>{filter[key]=e.target.value;page=1;updateAlerts();});
  updateAlerts();
}

export async function resolveAlert(button) {
  const id=Number(button.dataset.resolve);button.disabled=true;
  try {await api(`/alerts/${id}/resolve`,{method:'POST'});const alert=store.alerts.find(a=>a.id===id);if(alert)alert.status='resolved';updateAlerts();toast('Đã xác nhận xử lý cảnh báo.');}catch(e){button.disabled=false;toast(e.message,'danger');}
}

function cameraEvidence(alert) {
  let data={};try{data=JSON.parse(alert.details||'{}');}catch{}
  return alert.type==='crowding'?`Duy trì ${Number.isFinite(data.seconds)?Math.round(data.seconds):'—'} giây · Cần kiểm tra`: 'Camera AI · Cần kiểm tra hình ảnh';
}
