import {store} from './config.js';
import {api, badge, esc, icon, icons, toast} from './ui.js';

const labels={running:'Đang theo dõi',disabled:'Đã tắt',offline:'Mất kết nối',error:'Model lỗi',starting:'Chưa sẵn sàng'};
const defaults={fire_enabled:true,fire_confidence:.5,smoke_confidence:.6,fire_confirm_seconds:2,crowd_enabled:true,crowd_min_people:4,crowd_seconds:10,crowd_radius:.22,region:{x:0,y:0,w:1,h:1}};

function signals(room) {
  const state=room.safety,live=store.connected&&state;
  return [['flame','Lửa / khói',live?state.fire?.status:'offline'],['users-round','Tụ tập',live?state.crowd?.status:'offline']].map(([name,label,status])=>`<span>${icon(name)}${label}${badge(labels[status]||'Chưa sẵn sàng',status==='running'?'success':status==='error'?'danger':'muted',false)}</span>`).join('');
}
export function safetyStrip(room) {
  return `<div class="camera-safety-strip" data-safety-strip="${room.id}">${signals(room)}</div>`;
}
export function safetyPanel(room) {
  return `<section class="camera-safety-panel" data-safety-panel="${room.id}"><div class="safety-panel-head"><strong>${icon('shield-alert')}Giám sát an toàn</strong>${store.user?.role==='admin'?`<button class="text-link" data-safety-config="${room.id}">${icon('sliders-horizontal')}Cấu hình</button>`:''}</div>${safetyStrip(room)}<div class="safety-active" data-safety-active="${room.id}" role="status"></div><p>Tín hiệu hỗ trợ từ camera. Tụ tập được tính theo vùng, khoảng cách và thời gian.</p></section>`;
}
export function updateSafety() {
  document.querySelectorAll('[data-safety-strip]').forEach(el=>{
    const room=store.rooms.find(r=>r.id===el.dataset.safetyStrip);if(!room)return;
    const html=signals(room);if(el.innerHTML!==html)el.innerHTML=html;
  });
  document.querySelectorAll('[data-safety-active]').forEach(el=>{
    const room=store.rooms.find(r=>r.id===el.dataset.safetyActive);
    const events=store.connected?(room?.safety?.events||[]):[];
    el.textContent=events.map(e=>e.kind==='crowding'?`Tụ tập: ${e.count} người · ${Math.round(e.seconds)} giây`:e.kind==='fire'?'Nghi có lửa — kiểm tra camera':'Nghi có khói — kiểm tra camera').join(' • ');
    el.hidden=!events.length;
  });
  icons();
}

let dialog,roomId,policy;
async function openPolicy(id) {
  if(store.user?.role!=='admin')return;
  roomId=id;policy=null;
  if(!dialog){dialog=document.createElement('dialog');dialog.className='safety-dialog';document.body.append(dialog);}
  dialog.innerHTML='<div class="safety-dialog-body">Đang tải cấu hình camera…</div>';
  dialog.showModal();
  try {
    const data=await api(`/rooms/${id}/safety`);
    if(!dialog.open||roomId!==id)return;
    policy=data.settings;renderPolicy();
  }catch(error){dialog.close();toast(error.message,'danger');}
}
function field(label,name,value,{min,max,step=1}={}) {
  return `<label>${label}<input class="form-control" type="number" name="${name}" value="${value}" min="${min}" max="${max}" step="${step}" required></label>`;
}
function renderPolicy() {
  const room=store.rooms.find(r=>r.id===roomId),p=policy||defaults;
  dialog.innerHTML=`<form id="safety-policy-form"><header><div><h2>Giám sát an toàn</h2><p>${esc(room?.name||roomId)} · Camera Pi</p></div><button type="button" class="icon-button" data-safety-close aria-label="Đóng cấu hình">${icon('x')}</button></header><div class="safety-dialog-body"><section><label class="safety-toggle"><input type="checkbox" name="fire_enabled" ${p.fire_enabled?'checked':''}>Phát hiện lửa và khói</label><div class="safety-fields">${field('Ngưỡng lửa (%)','fire_confidence',Math.round(p.fire_confidence*100),{min:25,max:95})}${field('Ngưỡng khói (%)','smoke_confidence',Math.round(p.smoke_confidence*100),{min:25,max:95})}${field('Xác nhận liên tục (giây)','fire_confirm_seconds',p.fire_confirm_seconds,{min:.5,max:10,step:.5})}</div><p>Điểm model dùng để lọc tín hiệu, không phải xác suất xảy ra cháy. Thiết bị báo cháy chuyên dụng vẫn cần hoạt động độc lập.</p></section><section><label class="safety-toggle"><input type="checkbox" name="crowd_enabled" ${p.crowd_enabled?'checked':''}>Phát hiện nhóm tụ tập</label><div class="safety-fields">${field('Số người tối thiểu','crowd_min_people',p.crowd_min_people,{min:2,max:50})}${field('Duy trì (giây)','crowd_seconds',p.crowd_seconds,{min:3,max:120})}${field('Bán kính nhóm (% ảnh)','crowd_radius',Math.round(p.crowd_radius*100),{min:5,max:50})}</div><h3>Vùng theo dõi tụ tập</h3><p>Chọn khu vực cửa hoặc lối đi để giảm cảnh báo khi học sinh ngồi học. Vị trí được tính từ góc trên bên trái ảnh.</p><div class="safety-fields safety-region">${field('Trái (%)','x',Math.round(p.region.x*100),{min:0,max:95})}${field('Trên (%)','y',Math.round(p.region.y*100),{min:0,max:95})}${field('Rộng (%)','w',Math.round(p.region.w*100),{min:5,max:100})}${field('Cao (%)','h',Math.round(p.region.h*100),{min:5,max:100})}</div><p>Hệ thống dùng vị trí chân người và khoảng cách trên ảnh; chưa quy đổi sang mét hay kết luận hành vi đánh nhau.</p></section><p class="safety-form-error" role="alert" hidden></p></div><footer><button type="button" class="btn btn-light" data-safety-close>Hủy</button><button class="btn btn-primary" type="submit">Lưu cấu hình</button></footer></form>`;
  dialog.querySelectorAll('[data-safety-close]').forEach(button=>button.onclick=()=>dialog.close());
  dialog.querySelector('form').onsubmit=savePolicy;icons();
}
async function savePolicy(event) {
  event.preventDefault();const form=event.currentTarget,values=new FormData(form),error=form.querySelector('.safety-form-error');
  const number=name=>Number(values.get(name));
  const data={fire_enabled:values.has('fire_enabled'),fire_confidence:number('fire_confidence')/100,smoke_confidence:number('smoke_confidence')/100,fire_confirm_seconds:number('fire_confirm_seconds'),crowd_enabled:values.has('crowd_enabled'),crowd_min_people:number('crowd_min_people'),crowd_seconds:number('crowd_seconds'),crowd_radius:number('crowd_radius')/100,region:Object.fromEntries(['x','y','w','h'].map(key=>[key,number(key)/100]))};
  if(data.region.x+data.region.w>1.000001||data.region.y+data.region.h>1.000001){error.textContent='Vùng theo dõi vượt quá khung hình. Hãy giảm chiều rộng hoặc chiều cao.';error.hidden=false;return;}
  const button=form.querySelector('[type=submit]');button.disabled=true;error.hidden=true;
  try{await api(`/rooms/${roomId}/safety`,{method:'PUT',body:JSON.stringify(data)});dialog.close();toast('Đã lưu cấu hình giám sát camera. Bộ đếm xác nhận bắt đầu lại.');}
  catch(e){error.textContent=e.message;error.hidden=false;button.disabled=false;}
}
export function initSafety() {
  document.addEventListener('click',event=>{const button=event.target.closest('[data-safety-config]');if(button)openPolicy(button.dataset.safetyConfig);});
  window.addEventListener('hashchange',()=>dialog?.close());
  window.addEventListener('realtime',updateSafety);
  window.addEventListener('connection-change',updateSafety);
}

export function drawSafety(ctx,state,{vw,vh,ox,oy}) {
  if(!state)return;
  const region=state.region;
  if(region&&state.crowd?.status==='running') {
    ctx.strokeStyle='#80cfbe';ctx.setLineDash([5,5]);ctx.strokeRect(ox+region.x*vw,oy+region.y*vh,region.w*vw,region.h*vh);
  }
  const boxes=[...(state.fire?.detections||[]).map(item=>({...item,label:`${item.kind==='fire'?'Nghi có lửa':'Nghi có khói'} · ${Math.round(item.confidence*100)}%`,color:item.kind==='fire'?'#ff715b':'#f0c872'})),...(state.crowd?.groups||[]).map(item=>({...item,label:`Nhóm ${item.count} người · ${Math.round(item.seconds)}s`,color:item.active?'#ffad55':'#85cbd2'}))];
  for(const item of boxes){const b=item.bbox,x=ox+b.x*vw,y=oy+b.y*vh;ctx.setLineDash([]);ctx.strokeStyle=ctx.fillStyle=item.color;ctx.strokeRect(x,y,b.w*vw,b.h*vh);const top=Math.max(oy,y-21),width=Math.min(ctx.measureText(item.label).width+10,vw);ctx.fillRect(x,top,width,20);ctx.fillStyle='#172b23';ctx.fillText(item.label,x+5,top+10);}
  ctx.setLineDash([]);
}
