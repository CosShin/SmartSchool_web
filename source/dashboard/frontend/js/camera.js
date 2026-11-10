import {safetyPanel, updateSafety, drawSafety} from './camera-safety.js';
import {enrollmentButton} from './face-enrollment.js';
import {store} from './config.js';
import {SCENE_STUDENTS, MOCK_FACES} from './mock-data.js';
import {api, icon, icons, esc, badge, onlineBadge, roomOptions, toast, empty, dateTime} from './ui.js';

export function cameraScene(room, overlay = true) {
  const students=SCENE_STUDENTS.slice(0,Math.min(18,room.people));
  return `<svg viewBox="0 0 900 480" xmlns="http://www.w3.org/2000/svg" class="camera-scene" role="img" aria-label="Minh họa mô phỏng camera phòng học, không phải video thật">
  <defs><linearGradient id="scene-wall" x2="0" y2="1"><stop stop-color="#d4dbd2"/><stop offset="1" stop-color="#b2c0b5"/></linearGradient><linearGradient id="scene-floor" x2="0" y2="1"><stop stop-color="#b9b7a6"/><stop offset="1" stop-color="#8b9186"/></linearGradient><linearGradient id="scene-shade"><stop stop-color="#0d281f" stop-opacity=".12"/><stop offset="1" stop-color="#0d281f" stop-opacity=".03"/></linearGradient></defs>
  <rect width="900" height="480" fill="url(#scene-wall)"/><path d="M0 0H900L710 80H190Z" fill="#e4e8df"/><path d="M0 0 190 80V235L0 430Z" fill="#c3cec3"/><path d="M900 0 710 80V235L900 430Z" fill="#d1dacd"/>
  <path d="M0 430 190 235H710L900 430V480H0Z" fill="url(#scene-floor)"/><g stroke="#808a7b" opacity=".28"><path d="M50 480 230 235M220 480 320 235M450 480V235M680 480 580 235M850 480 670 235M65 365H840M125 300H775M0 450H900"/></g>
  <rect x="290" y="95" width="320" height="119" rx="3" fill="#e5e4d8"/><rect x="298" y="101" width="304" height="104" fill="#466453"/><text x="450" y="132" text-anchor="middle" font-size="12" letter-spacing="5" fill="#d9e4d5" font-family="Segoe UI">SMART CLASSROOM</text><path d="M332 153H449M332 168H411M469 154h94M469 168h72M332 183h231" stroke="#a5bba9" stroke-width="2" opacity=".6"/>
  <path d="M53 128 157 107V202L53 273Z" fill="#dce9e0" stroke="#b0bfb1" stroke-width="5"/><path d="M105 119V239M53 199l104-47" stroke="#afc0b1" stroke-width="4"/>
  <path d="M742 107 846 128V273L742 202Z" fill="#dce9e0" stroke="#b0bfb1" stroke-width="5"/><path d="M794 119V239M742 152l104 47" stroke="#afc0b1" stroke-width="4"/>
  <path d="M294 228H606L627 250H273Z" fill="#969d87"/><path d="M285 250v22M614 250v22" stroke="#737c6b" stroke-width="4"/>
  ${students.map(({row,col,known},i)=>{const scale=.7+row*.24;const x=190+col*(102+row*8)-row*20,y=272+row*78;return `<g transform="translate(${x} ${y}) scale(${scale})"><path d="M-31 14Q-32-24 0-24T31 14V47H-31Z" fill="${['#687c73','#7c8a9b','#a6977d','#758b84'][i%4]}"/><ellipse cy="-39" rx="16" ry="19" fill="#bfa98e"/><path d="M-16-43Q-14-68 3-59Q21-58 16-36L9-49-10-47Z" fill="#454c43"/><path d="M-41 28H41L52 43H-52Z" fill="#bcad8f" stroke="#978e76"/><path d="M-41 43v26M41 43v26" stroke="#6e786b" stroke-width="3"/><rect x="-20" y="31" width="25" height="8" rx="1" fill="#d5d8c6"/></g>`;}).join('')}
  <g class="ai-boxes" ${overlay?'':'style="display:none"'}>${students.filter((_,i)=>i%2===0).map(({row,col,known},i)=>{const scale=.7+row*.24,x=190+col*(102+row*8)-row*20,y=272+row*78;return `<g fill="none" stroke="${known?'#6ae0a3':'#eac15e'}" stroke-width="1.2" opacity=".9"><rect x="${x-25*scale}" y="${y-65*scale}" width="${50*scale}" height="${93*scale}" rx="2"/><rect x="${x-25*scale}" y="${y-65*scale-14}" width="${67*scale}" height="14" fill="${known?'#255942':'#7a6633'}" stroke="none"/><text x="${x-22*scale}" y="${y-65*scale-4}" fill="white" stroke="none" font-size="8" font-family="monospace">${known?'Person · 98%':'Unknown'}</text></g>`;}).join('')}</g>
  <rect width="900" height="480" fill="url(#scene-shade)"/><text x="28" y="457" fill="#eff6ed" font-size="12" font-family="monospace">TTL / ${room.id.toUpperCase()} / DEMO CAMERA</text></svg>`;
}

export function cameraFeed(room, small = false) {
  const mock=store.system?.mock_mode;
  return `<div class="camera-feed ${small?'compact':''}" id="camera-feed" data-camera-room="${room.id}">${mock?cameraScene(room,store.settings?.camera.overlay??true):`<div class="camera-offline">${empty('Camera chưa được cấu hình','Cấu hình địa chỉ WebRTC MediaMTX trong môi trường backend.','video-off')}</div>`}<div class="camera-top-overlay"><span class="live-badge"><span class="status-dot"></span>${mock?'DEMO LIVE':'CAMERA'}</span><span class="camera-source">${esc(room.name)} · CAM 01</span>${mock?'<span class="simulation-badge">MÔ PHỎNG</span>':''}</div><span class="camera-timestamp">${dateTime(new Date(),{second:'2-digit',day:'2-digit',month:'2-digit',year:'numeric'})}</span>${small?`<a class="camera-expand" href="#camera/${room.id}" aria-label="Mở camera">${icon('expand')}</a>`:''}</div>`;
}

export async function renderCamera(parts, embedded = false) {
  const room=store.rooms.find(r=>r.id===parts[1])||store.rooms[0];if(!room)return empty();
  const faces=store.system?.mock_mode?MOCK_FACES:await api(`/rooms/${room.id}/faces`);
  return `${embedded?'':`<div class="page-heading"><div><h1>Camera & AI</h1><p>Theo dõi không gian lớp học với phân tích hình ảnh theo thời gian thực.</p></div><select id="camera-room" class="form-select room-select" aria-label="Chọn phòng camera">${roomOptions(room.id)}</select></div>`}
  <div class="camera-layout"><section class="panel live-panel"><div class="panel-heading"><div><h3>${icon('video')} Camera trực tiếp</h3><p>${esc(room.name)} · ${esc(room.class_name)}</p></div><div class="camera-heading-actions">${onlineBadge(room.camera_online)}${enrollmentButton(room)}</div></div>${cameraFeed(room)}<div class="camera-controls"><label class="overlay-control"><input type="checkbox" id="ai-overlay" ${store.settings?.camera.overlay?'checked':''}>${icon('scan-face')} AI Overlay</label><div class="d-flex gap-2 ms-auto"><select class="form-select quality-select" id="video-quality" aria-label="Chất lượng video">${['360p','720p','1080p'].map(q=>`<option ${q===store.settings?.camera.quality?'selected':''}>${q}</option>`).join('')}</select><button class="icon-button" id="capture-image" aria-label="Chụp ảnh" title="Chụp ảnh">${icon('camera')}</button><button class="icon-button" id="camera-fullscreen" aria-label="Toàn màn hình" title="Toàn màn hình">${icon('maximize')}</button></div></div><div class="camera-caption">${icon('info')}${store.system?.mock_mode?'Hình ảnh minh họa cho chế độ demo. Dữ liệu AI đang được mô phỏng.':(store.system?.services.ai==='online'?'Luồng WebRTC từ Raspberry Pi. Số người và nhận diện do AI service xử lý từ luồng RTSP.':'Luồng WebRTC từ Raspberry Pi. AI service chưa chạy hoặc mất kết nối.')}</div></section>
  <aside class="panel ai-analytics"><div class="panel-heading"><h3>${icon('scan-face')} AI Analytics</h3>${aiBadge()}</div>${safetyPanel(room)}<div class="ai-count"><span>Tổng số người</span><strong data-ai="people">${room.people}</strong><span>người trong phòng</span></div><div class="recognition-stats"><div><span class="legend-dot green"></span><strong data-ai="recognized">${room.recognized}</strong><span>Đã nhận diện</span></div><div><span class="legend-dot gold"></span><strong data-ai="unknown">${room.people-room.recognized}</strong><span>Chưa xác định</span></div></div><div class="ai-services"><div><span>Tốc độ xử lý</span><strong><span data-ai="fps">${room.fps}</span> FPS</strong></div><div><span>YOLO Detection</span>${aiBadge()}</div><div><span>Face Recognition</span>${aiBadge()}</div><div><span>Chống ảnh giả</span><span data-liveness-status role="status">${livenessBadge(room)}</span></div><div><span>Camera</span>${onlineBadge(room.camera_online)}</div></div></aside></div>
  <section class="panel faces-panel"><div class="panel-heading"><div><h3>Nhận diện gần đây</h3><p>Danh sách người được phát hiện trong phòng học</p></div><span class="subtle-tag">${icon('shield-check')} ${store.system?.mock_mode?'Dữ liệu mô phỏng':'Dữ liệu AI'}</span></div><div class="face-grid">${faces.map((f,i)=>`<div class="face-card"><span class="avatar ${esc(f.color||'green')}">${esc(f.initials||f.name.slice(0,2))}</span><div><strong>${esc(f.name)}</strong><span>Đã nhận diện · Vừa xong</span></div><span class="confidence">${Math.round(f.confidence*100)}%</span></div>`).join('')}${room.people-room.recognized>0?`<div class="face-card unknown"><span class="avatar">${icon('user-round')}</span><div><strong>Chưa xác định</strong><span>Chưa xác minh danh tính</span></div><span class="confidence">×${room.people-room.recognized}</span></div>`:''}</div></section>`;
}

const aiBadge=()=>{const s=store.system?.services.ai;return badge(s==='online'?'Running':s==='offline'?'Offline':'Chưa cấu hình',s==='online'?'success':s==='offline'?'danger':'muted');};

function livenessBadge(room) {
  if(store.system?.mock_mode)return badge('Mô phỏng','muted');
  const pad=room.liveness;
  if(pad?.status==='running') {
    if(pad.spoof_count>0)return badge(`Nghi giả mạo · ${pad.spoof_count}`,'danger');
    if(pad.inconclusive_count>0)return badge(`Cần chụp lại · ${pad.inconclusive_count}`,'warning');
    return badge('Đã bật','success');
  }
  return badge(pad?.status==='offline'?'AI offline':'Chưa sẵn sàng','muted');
}

let cameraRoom;
export async function mountCamera(parts) {
  cameraRoom=parts[1]||store.rooms[0]?.id;
  document.querySelector('#camera-room')?.addEventListener('change',e=>location.hash=`camera/${e.target.value}`);
  document.querySelector('#ai-overlay')?.addEventListener('change',e=>{document.querySelector('.ai-boxes')?.setAttribute('style',`display:${e.target.checked?'block':'none'}`);document.querySelectorAll('.ai-overlay-canvas').forEach(c=>c.hidden=!e.target.checked);});
  document.querySelector('#video-quality')?.addEventListener('change',()=>toast(store.system.mock_mode?'Chất lượng xuất ảnh đã cập nhật cho camera mô phỏng.':'Chất lượng stream được thiết lập tại MediaMTX.'));
  document.querySelector('#camera-fullscreen')?.addEventListener('click',async()=>{try {await document.querySelector('#camera-feed').requestFullscreen();}catch {toast('Trình duyệt chưa hỗ trợ chế độ toàn màn hình.','danger');}});
  document.querySelector('#capture-image')?.addEventListener('click',capture);
  await mountWebrtc();
  updateSafety();
}

// HTTPS viewers use an authenticated preview; local viewers keep the low-latency WebRTC player.
export async function mountWebrtc() {
  const feed=document.querySelector('[data-camera-room]');
  if(store.system.mock_mode||!feed)return;
  const config=await api(`/rooms/${feed.dataset.cameraRoom}/camera`);
  if(location.protocol==='https:'&&config.stream_url) {
    const image=document.createElement('img');image.src=config.stream_url;
    image.alt='Camera Pi trực tiếp';image.className='webrtc-frame relay-camera';
    feed.querySelector('.camera-offline')?.replaceWith(image);aiOverlay(feed,image);
    let retry;
    const disconnect=()=>{clearTimeout(retry);image.removeAttribute('src');observer.disconnect();};
    const observer=new MutationObserver(()=>{if(!feed.isConnected)disconnect();});
    observer.observe(document.querySelector('#app'),{childList:true,subtree:true});
    image.onerror=()=>{if(feed.isConnected)retry=setTimeout(()=>{image.src=`${config.stream_url}?retry=${Date.now()}`;},5000);};
    return;
  }
  if(config.webrtc_url) {
    try {const url=new URL(config.webrtc_url,location.origin);if(!['https:','http:'].includes(url.protocol))throw new Error();const iframe=document.createElement('iframe');iframe.src=url.href;iframe.title='Camera WebRTC';iframe.allow='autoplay; fullscreen';iframe.className='webrtc-frame';feed.querySelector('.camera-offline')?.replaceWith(iframe);aiOverlay(feed,iframe);}catch{toast('Địa chỉ camera WebRTC không hợp lệ.','danger');}
  }
}

// AI boxes over the Pi video via the backend relay. Video and metadata travel separately, so boxes may lag slightly.
function aiOverlay(feed,iframe) {
  const canvas=document.createElement('canvas');canvas.className='ai-overlay-canvas';canvas.hidden=!(store.settings?.camera.overlay??true);
  iframe.after(canvas);
  let stale;
  const connect=()=>{
    if(!feed.isConnected)return;
    const socket=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws/ai`);
    socket.onmessage=({data})=>{
      if(!feed.isConnected){socket.close();return;}
      const result=JSON.parse(data);if(result.room_id!==feed.dataset.cameraRoom)return;
      drawBoxes(canvas,result);clearTimeout(stale);stale=setTimeout(()=>drawBoxes(canvas,null),1500);
    };
    socket.onclose=()=>{drawBoxes(canvas,null);if(feed.isConnected)setTimeout(connect,5000);};
  };
  connect();
}

function drawBoxes(canvas,result) {
  const w=canvas.clientWidth,h=canvas.clientHeight,ratio=window.devicePixelRatio||1;
  canvas.width=w*ratio;canvas.height=h*ratio;
  const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);
  const frame=result?.frame_size;if(!frame?.width||!frame?.height)return;
  // The MediaMTX player letterboxes the video inside the iframe (object-fit: contain).
  const scale=Math.min(w/frame.width,h/frame.height),vw=frame.width*scale,vh=frame.height*scale,ox=(w-vw)/2,oy=(h-vh)/2;
  ctx.lineWidth=2;ctx.font='600 12px system-ui, sans-serif';ctx.textBaseline='middle';
  for(const p of result.people) {
    const b=p.bbox,x=ox+b.x*vw,y=oy+b.y*vh,status=p.face?.status;
    const color=status==='known'?'#3fbf7f':status==='spoof'?'#f57575':['unknown','liveness_rejected'].includes(status)?'#f0b429':'#e8eef0';
    ctx.strokeStyle=ctx.fillStyle=color;ctx.setLineDash(p.observed===false?[6,4]:[]);ctx.strokeRect(x,y,b.w*vw,b.h*vh);
    const label=status==='known'&&p.face.name?p.face.name:`${status==='spoof'?'Nghi ảnh giả':status==='liveness_rejected'?'Chưa xác minh người thật':status==='unknown'?'Chưa xác định':'Người'} #${p.track_id}`,top=Math.max(0,y-20);
    ctx.fillRect(x,top,ctx.measureText(label).width+10,20);ctx.fillStyle='#10231a';ctx.fillText(label,x+5,top+10);
  }
  drawSafety(ctx,result.safety,{vw,vh,ox,oy});
}

async function capture() {
  const svg=document.querySelector('#camera-feed svg');
  if(!svg){toast('Chụp ảnh luồng WebRTC cần được hỗ trợ bởi camera gateway.','danger');return;}
  const quality=document.querySelector('#video-quality')?.value||'720p';
  const width={'360p':640,'720p':1280,'1080p':1920}[quality];
  const canvas=document.createElement('canvas');canvas.width=width;canvas.height=Math.round(width*480/900);
  const url=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml;charset=utf-8'}));
  const img=new Image();
  try {await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=reject;img.src=url;});canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);const a=document.createElement('a');a.href=canvas.toDataURL('image/png');a.download=`TTL-${cameraRoom}-${Date.now()}.png`;a.click();toast('Đã lưu ảnh camera mô phỏng.');}catch{toast('Không thể chụp ảnh. Vui lòng thử lại.','danger');}finally{URL.revokeObjectURL(url);}
}

export function updateCamera() {
  const feed=document.querySelector('[data-camera-room]');if(!feed)return;
  const room=store.rooms.find(r=>r.id===feed.dataset.cameraRoom);if(!room)return;
  const values={people:room.people,recognized:room.recognized,unknown:room.people-room.recognized,fps:room.fps};
  document.querySelectorAll('[data-ai]').forEach(el=>el.textContent=values[el.dataset.ai]);
  document.querySelectorAll('[data-liveness-status]').forEach(el=>el.innerHTML=livenessBadge(room));
  const stamp=document.querySelector('.camera-timestamp');if(stamp)stamp.textContent=dateTime(new Date(),{second:'2-digit',day:'2-digit',month:'2-digit',year:'numeric'});
}
