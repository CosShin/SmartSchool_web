import {store} from './config.js';
import {api, badge, esc, icon, icons, toast} from './ui.js';

const ACTIVE=new Set(['countdown','capturing','saving','cancelling']);
let current=null, initialized=false;
const ready=room=>!store.system?.mock_mode&&store.system?.services.ai==='online'&&room?.camera_online&&room?.liveness?.status==='running';

export function enrollmentButton(room) {
  if(store.user?.role!=='admin')return '';
  return `<button type="button" class="btn btn-outline-primary face-enrollment-button" aria-label="Thêm khuôn mặt" data-face-enrollment="${esc(room.id)}" ${ready(room)?'':'disabled'} title="${ready(room)?'Đăng ký bằng camera đang dùng':'Chờ camera và AI sẵn sàng'}">${icon('user-plus')}<span>Thêm khuôn mặt</span></button>`;
}

function updateButtons() {
  document.querySelectorAll('[data-face-enrollment]').forEach(button=>{
    const available=store.user?.role==='admin'&&ready(store.rooms.find(room=>room.id===button.dataset.faceEnrollment));
    button.disabled=!available;
    button.title=available?'Đăng ký bằng camera đang dùng':'Chờ camera và AI sẵn sàng';
  });
}

export function initFaceEnrollment() {
  if(initialized)return;
  initialized=true;
  document.addEventListener('click',event=>{
    const button=event.target.closest('[data-face-enrollment]');
    if(button&&!button.disabled)openEnrollment(button.dataset.faceEnrollment,button);
  });
  window.addEventListener('realtime',updateButtons);
  window.addEventListener('connection-change',updateButtons);
  window.addEventListener('hashchange',detach);
  window.addEventListener('auth-required',detach);
  window.addEventListener('pagehide',detach);
}

function cancelInBackground(ctx) {
  if(!ctx.jobId||!ACTIVE.has(ctx.state)||ctx.state==='saving')return;
  fetch(`/api/rooms/${encodeURIComponent(ctx.room.id)}/face-enrollments/${ctx.jobId}`,
    {method:'DELETE',keepalive:true}).catch(()=>{});
}

function detach() {
  if(!current)return;
  const ctx=current;
  cancelInBackground(ctx);
  dispose(ctx);
}

function dispose(ctx) {
  ctx.disposed=true;
  clearTimeout(ctx.timer);clearInterval(ctx.clock);
  ctx.dialog.close();ctx.dialog.remove();
  if(current===ctx)current=null;
  if(ctx.trigger?.isConnected)ctx.trigger.focus();
}

function showNote(ctx,message,tone='') {
  ctx.note.textContent=message;
  ctx.note.className=`face-enrollment-note ${tone}`;
}

function renderState(ctx,data) {
  if(ctx.disposed)return;
  ctx.state=data.state;
  ctx.data=data;
  const busy=ACTIVE.has(ctx.state);
  if(!busy)ctx.unconfirmedClose=false;
  ctx.form.querySelector('fieldset').disabled=busy||ctx.state==='completed';
  ctx.submit.disabled=busy;
  ctx.submit.hidden=ctx.state==='completed';
  ctx.submit.textContent=ctx.state==='failed'?'Chụp lại 5 mẫu':'Chụp 5 mẫu';
  ctx.close.textContent=ctx.state==='completed'?'Hoàn tất':busy?'Hủy lượt chụp':'Đóng';
  ctx.close.disabled=ctx.state==='saving'||ctx.state==='cancelling';
  ctx.dialog.querySelector('[data-enrollment-dismiss]').disabled=ctx.close.disabled;
  const count=Math.max(0,Math.min(5,Number(data.captured)||0));
  ctx.dialog.querySelector('[data-enrollment-count]').textContent=`${count} / 5 mẫu`;
  const progress=ctx.dialog.querySelector('progress');progress.value=count;
  ctx.dialog.querySelectorAll('[data-enrollment-sample]').forEach((sample,index)=>{
    sample.classList.toggle('accepted',index<count);
    sample.textContent=index<count?'✓':String(index+1);
  });
  const labels={live:['Người thật đã xác minh','success'],spoof:['Nghi ảnh giả','danger'],inconclusive:['Cần chụp lại','warning']};
  const [label,tone]=labels[data.liveness]||['Kiểm tra người thật','muted'];
  ctx.dialog.querySelector('[data-enrollment-liveness]').innerHTML=badge(label,tone);
  showNote(ctx,data.message||'Giữ mặt rõ trong khung camera bên cạnh.',ctx.state==='failed'||data.liveness==='spoof'?'danger':ctx.state==='completed'?'success':'');
  updateCountdown(ctx);
  if(ctx.state==='completed'&&!ctx.announced){
    ctx.announced=true;
    toast(`Đã thêm khuôn mặt: ${ctx.name}. Camera có thể nhận diện ngay.`);
  }
  if(ctx.state==='cancelled'&&ctx.closeWhenCancelled)dispose(ctx);
}

function updateCountdown(ctx) {
  if(ctx.disposed)return;
  const remaining=ctx.state==='countdown'?Math.max(0,Math.ceil((ctx.data.countdown_until||0)-Date.now()/1000)):0;
  ctx.dialog.querySelector('[data-enrollment-stage]').textContent=ctx.state==='countdown'?`Chuẩn bị · ${remaining}s`:({capturing:'Đang chụp từ camera Pi',saving:'Đang lưu',completed:'Đăng ký hoàn tất',failed:'Chưa hoàn tất',cancelling:'Đang hủy',cancelled:'Đã hủy'}[ctx.state]||'Chụp trực tiếp · 5 mẫu');
}

async function poll(ctx) {
  if(ctx.disposed||!ctx.jobId||!ACTIVE.has(ctx.state))return;
  try {
    const data=await api(`/rooms/${ctx.room.id}/face-enrollments/${ctx.jobId}`);
    renderState(ctx,data);
  }catch(error){
    if(!ctx.disposed){
      if(error.status===404){ctx.jobId=null;renderState(ctx,{state:'failed',message:'Lượt chụp không còn tồn tại. Bạn có thể bắt đầu lại.',captured:0});}
      else showNote(ctx,`${error.message} Đang kiểm tra lại kết quả…`,'danger');
    }
  }
  if(!ctx.disposed&&ACTIVE.has(ctx.state))ctx.timer=setTimeout(()=>poll(ctx),800);
}

async function closeEnrollment(ctx) {
  if(ctx.unconfirmedClose){toast('Chưa xác nhận hủy. Hãy kiểm tra kết quả trước khi đăng ký lại.','danger');dispose(ctx);return;}
  if(ctx.starting){showNote(ctx,'Đang chờ AI xác nhận bắt đầu. Vui lòng chờ một chút.');return;}
  if(ctx.state==='saving'){showNote(ctx,'Đang lưu khuôn mặt. Hãy chờ hoàn tất.');return;}
  if(!ACTIVE.has(ctx.state)){dispose(ctx);return;}
  ctx.close.disabled=true;
  try {
    const data=await api(`/rooms/${ctx.room.id}/face-enrollments/${ctx.jobId}`,{method:'DELETE'});
    ctx.closeWhenCancelled=true;
    renderState(ctx,data);
  }catch(error){
    if(error.status===404){dispose(ctx);return;}
    ctx.close.disabled=false;
    ctx.unconfirmedClose=true;ctx.close.textContent='Đóng cửa sổ';
    showNote(ctx,`${error.message} Chưa xác nhận hủy lượt chụp.`,'danger');
  }
}

function openEnrollment(roomId,trigger) {
  if(current){current.dialog.focus();return;}
  const room=store.rooms.find(item=>item.id===roomId);
  if(store.user?.role!=='admin'||!ready(room)){toast('Camera hoặc AI chưa sẵn sàng đăng ký.','danger');return;}
  const dialog=document.createElement('dialog');
  dialog.className='face-enrollment-dialog';dialog.setAttribute('aria-labelledby','face-enrollment-title');
  dialog.innerHTML=`<div class="face-enrollment-header"><span class="face-enrollment-symbol">${icon('scan-face')}</span><div><span class="face-enrollment-eyebrow">CAMERA PI · ${esc(room.name)}</span><h2 id="face-enrollment-title">Thêm khuôn mặt</h2></div><button type="button" class="icon-button" data-enrollment-dismiss aria-label="Đóng đăng ký khuôn mặt">${icon('x')}</button></div>
    <form class="face-enrollment-form"><p class="face-enrollment-intro">Nhập thông tin, sau đó đứng trước camera đang xem để lấy 5 mẫu khuôn mặt.</p>
    <fieldset><label class="form-label" for="enrollment-name">Họ và tên</label><input class="form-control" id="enrollment-name" name="name" placeholder="Ví dụ: Nguyễn Văn An" required maxlength="120" autocomplete="off" autofocus>
    <label class="form-label" for="enrollment-code">Mã học sinh / mã người dùng</label><input class="form-control" id="enrollment-code" name="student_code" placeholder="Ví dụ: SV002" required maxlength="64" pattern="[A-Za-z0-9_-]+" autocomplete="off" spellcheck="false"><small>Dùng mã mới, gồm chữ không dấu, số, dấu gạch dưới hoặc gạch ngang.</small></fieldset>
    <div class="face-enrollment-guide">${icon('video')}<p>Chỉ một người trong khung camera. Nhìn thẳng rồi nghiêng đầu nhẹ; giữ mặt rõ và đủ sáng.</p></div>
    <div class="face-enrollment-progress"><div><strong data-enrollment-stage>Chụp trực tiếp · 5 mẫu</strong><span data-enrollment-count>0 / 5 mẫu</span></div><progress max="5" value="0" aria-label="Số mẫu khuôn mặt đạt yêu cầu"></progress><div class="face-enrollment-samples" aria-hidden="true">${[1,2,3,4,5].map(n=>`<span data-enrollment-sample>${n}</span>`).join('')}</div></div>
    <div data-enrollment-liveness>${badge('Liveness luôn bật','success')}</div><p class="face-enrollment-note" data-enrollment-note role="status" aria-live="polite">Chỉ đăng ký người đã đồng ý. Mẫu chỉ được lưu khi đủ 5 ảnh đạt kiểm tra người thật.</p>
    <div class="face-enrollment-footer"><button type="button" class="btn btn-outline-secondary" data-enrollment-close>Đóng</button><button type="submit" class="btn btn-primary" data-enrollment-submit>${icon('camera')}Chụp 5 mẫu</button></div></form>`;
  document.body.append(dialog);
  const ctx={room,trigger,dialog,state:'idle',jobId:null,data:{},disposed:false,announced:false};
  ctx.form=dialog.querySelector('form');ctx.note=dialog.querySelector('[data-enrollment-note]');
  ctx.submit=dialog.querySelector('[data-enrollment-submit]');ctx.close=dialog.querySelector('[data-enrollment-close]');
  current=ctx;
  ctx.close.onclick=()=>closeEnrollment(ctx);
  dialog.querySelector('[data-enrollment-dismiss]').onclick=()=>closeEnrollment(ctx);
  dialog.addEventListener('cancel',event=>{event.preventDefault();closeEnrollment(ctx);});
  ctx.form.onsubmit=async event=>{
    event.preventDefault();
    if(ctx.starting||ACTIVE.has(ctx.state))return;
    const name=ctx.form.elements.name.value.trim(),student_code=ctx.form.elements.student_code.value.trim();
    if(!name){showNote(ctx,'Vui lòng nhập họ tên.','danger');return;}
    ctx.starting=true;ctx.name=name;ctx.submit.disabled=true;ctx.close.disabled=true;
    ctx.form.querySelector('fieldset').disabled=true;
    showNote(ctx,'Đang bắt đầu lượt chụp từ camera Pi…');
    try {
      const data=await api(`/rooms/${room.id}/face-enrollments`,{method:'POST',body:JSON.stringify({name,student_code})});
      if(!/^[0-9a-f]{32}$/.test(data.job_id||''))throw new Error('AI chưa xác nhận lượt chụp.');
      ctx.jobId=data.job_id;ctx.state=data.state;
      if(ctx.disposed){cancelInBackground(ctx);return;}
      renderState(ctx,data);ctx.timer=setTimeout(()=>poll(ctx),400);
    }catch(error){
      if(!ctx.disposed){renderState(ctx,{state:'failed',message:error.message,captured:0});}
    }finally{ctx.starting=false;}
  };
  ctx.clock=setInterval(()=>updateCountdown(ctx),250);
  icons();dialog.showModal();
}
