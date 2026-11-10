import {DEVICES} from './mock-data.js';
import {icon, esc, breached, lightState, value} from './ui.js';

let active=null;
const WIDTH=8.4, DEPTH=5.6, HEIGHT=2.8;

function connected(room,device) { return device.type==='camera'?room.camera_online===true:room.online===true; }
function reading(room,device) {
  if(!connected(room,device))return 'Ngoại tuyến';
  if(device.type==='light')return lightState(room,device.id);
  if(device.id==='temperature')return `${value(room,'temperature')} °C · ${value(room,'humidity')} %`;
  if(device.id==='light')return `${value(room,'light')} lux`;
  if(device.id==='noise')return `${value(room,'noise')} dBFS`;
  if(device.id==='smoke')return `${value(room,'smoke')} ADC`;
  return 'Đang kết nối';
}

export function sceneMarkup(room) {
  return `<div class="room-scene" data-scene-room="${esc(room.id)}" aria-label="Mô hình 3D ${esc(room.name)}">
    <div class="scene-canvas-host"></div><div class="scene-loading" role="status">Đang dựng không gian 3D…</div>
    <div class="scene-caption"><span class="scene-caption-icon">${icon('box')}</span><div><strong>Không gian lớp học</strong><span>Bố trí minh họa · 24 chỗ học sinh</span></div></div>
    <div class="scene-tools" role="group" aria-label="Điều chỉnh góc nhìn 3D">
      <button type="button" data-scene-action="home" aria-label="Góc nhìn ban đầu" title="Góc nhìn ban đầu">${icon('rotate-ccw')}</button>
      <button type="button" data-scene-action="top" aria-label="Nhìn từ trên xuống" title="Nhìn từ trên xuống">${icon('scan')}</button>
      <span></span><button type="button" data-scene-action="zoom-in" aria-label="Phóng to sơ đồ" title="Phóng to">${icon('plus')}</button>
      <button type="button" data-scene-action="zoom-out" aria-label="Thu nhỏ sơ đồ" title="Thu nhỏ">${icon('minus')}</button>
    </div>
    <div class="scene-hotspots">${DEVICES.map(device=>`<button type="button" class="scene-marker" data-device="${device.id}" aria-label="${esc(device.name)}" aria-pressed="false" title="${esc(device.name)} · ${esc(device.model)}">${icon(device.icon)}<span class="scene-marker-label"><strong>${esc(device.name)}</strong><span data-scene-value="${device.id}">${esc(reading(room,device))}</span></span></button>`).join('')}</div>
    <div class="scene-footer"><span>${icon('mouse-pointer-2')}Kéo để xoay <i>·</i> Cuộn để thu phóng</span><span data-scene-people>${room.online?room.people:'—'} người trong phòng</span></div>
  </div>`;
}

export function disposeRoomScene() {
  if(!active)return;
  active.disposed=true;
  active.cleanup?.();
  active=null;
}

export function selectSceneDevice(id) { active?.select?.(id); }
export function updateRoomScene(room) { if(active?.roomId===room.id)active.update?.(room); }

export async function mountRoomScene(host,room,selected,onSelect,onError) {
  disposeRoomScene();
  const ctx={host,roomId:room.id,disposed:false};
  active=ctx;
  host.querySelector('.scene-loading').hidden=false;
  try {
    const [THREE,{OrbitControls}]=await Promise.all([
      import('../vendor/three/three.module.min.js'),import('../vendor/three/OrbitControls.js')
    ]);
    if(ctx.disposed||!host.isConnected)return;
    createScene(THREE,OrbitControls,ctx,room,selected,onSelect,onError);
  }catch(error){
    if(!ctx.disposed){disposeRoomScene();onError(error);}
  }
}

function createScene(T,OrbitControls,ctx,initialRoom,selected,onSelect,onError) {
  const root=ctx.host, canvasHost=root.querySelector('.scene-canvas-host');
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true,powerPreference:'low-power'});
  // Keep the drawing buffer bounded while the AI service uses the GPU.
  renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.5));
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
  renderer.outputColorSpace=T.SRGBColorSpace;renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=0.97;
  const canvas=renderer.domElement;
  canvas.className='scene-canvas';canvas.tabIndex=0;
  canvas.setAttribute('aria-label','Phòng học 3D; kéo chuột để xoay, dùng các nút để thu phóng');
  canvasHost.append(canvas);
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(38,1,0.1,100);
  const controls=new OrbitControls(camera,canvas);
  controls.enableDamping=false;controls.enablePan=false;controls.rotateSpeed=0.65;
  controls.minPolarAngle=0.12;controls.maxPolarAngle=Math.PI*0.46;
  controls.minDistance=6;controls.maxDistance=28;
  const abort=new AbortController(), options={signal:abort.signal};
  const geometries=new Map(), materials=new Set(), textures=new Set();
  let frame=0, moved=false, stateSignature='', room=initialRoom;
  const hotspots=new Map(), hardware=new Map(), lamps=new Map(), targets=[];
  const point=new T.Vector3(), raycaster=new T.Raycaster(), pointer=new T.Vector2();
  const defaultDirection=new T.Vector3(0.65,0.9,1.55).normalize();
  let presetDirection=defaultDirection;

  function material(color,extra={}) {
    const result=new T.MeshStandardMaterial({color,roughness:0.82,metalness:0.03,...extra});
    materials.add(result);return result;
  }
  const palette={floor:material('#f1f2e8'),base:material('#ced9d0'),wall:material('#e4ece5'),
    trim:material('#b1c6ba'),wood:material('#c7a777'),woodEdge:material('#b49770'),
    legs:material('#607d6d'),chair:material('#7fa48b'),white:material('#fcfdf8'),
    dark:material('#27463c'),green:material('#0a8058'),metal:material('#9fada7'),
    window:material('#d0e7eb',{transparent:true,opacity:0.66}),black:material('#1b2c29')};

  function box(w,h,d,x,y,z,mat,parent=scene,shadow=true) {
    const key=`${w}/${h}/${d}`;
    if(!geometries.has(key))geometries.set(key,new T.BoxGeometry(w,h,d));
    const mesh=new T.Mesh(geometries.get(key),mat);mesh.position.set(x,y,z);
    mesh.castShadow=shadow;mesh.receiveShadow=true;parent.add(mesh);return mesh;
  }
  function round(radius,height,x,y,z,mat,parent=scene) {
    const geometry=new T.CylinderGeometry(radius,radius,height,24);
    geometries.set(`round-${geometries.size}`,geometry);
    const mesh=new T.Mesh(geometry,mat);mesh.position.set(x,y,z);mesh.castShadow=true;
    parent.add(mesh);return mesh;
  }
  function texture(draw,w=512,h=256) {
    const element=document.createElement('canvas');element.width=w;element.height=h;
    draw(element.getContext('2d'),w,h);
    const result=new T.CanvasTexture(element);result.colorSpace=T.SRGBColorSpace;
    textures.add(result);return result;
  }

  scene.add(new T.HemisphereLight('#ffffff','#a2b7a7',1.9));
  const sun=new T.DirectionalLight('#fff8e8',2.8);sun.position.set(3.5,9,4);
  sun.castShadow=true;sun.shadow.mapSize.set(1024,1024);
  sun.shadow.camera.left=-8;sun.shadow.camera.right=8;sun.shadow.camera.top=8;
  sun.shadow.camera.bottom=-8;sun.shadow.normalBias=0.035;sun.shadow.bias=-0.0001;
  scene.add(sun);
  const fill=new T.DirectionalLight('#d9f1ff',0.8);fill.position.set(-4,5,-2);scene.add(fill);

  // Open front/right walls keep the interior visible, as in an architectural cutaway.
  box(WIDTH+0.3,0.2,DEPTH+0.3,0,-0.14,0,palette.base);
  box(WIDTH,0.08,DEPTH,0,-0.025,0,palette.floor);
  box(WIDTH+0.18,HEIGHT,0.13,0,HEIGHT/2,-DEPTH/2,palette.wall);
  box(0.13,HEIGHT,DEPTH,-WIDTH/2,HEIGHT/2,0,palette.wall);
  box(WIDTH+0.18,0.07,0.16,0,HEIGHT+0.035,-DEPTH/2,palette.trim);
  box(0.16,0.07,DEPTH+0.06,-WIDTH/2,HEIGHT+0.035,0,palette.trim);
  box(WIDTH,0.1,0.06,0,0.07,-DEPTH/2+0.1,palette.trim);
  box(0.06,0.1,DEPTH,-WIDTH/2+0.1,0.07,0,palette.trim);
  box(0.1,0.18,DEPTH,WIDTH/2,0.09,0,palette.trim);
  box(6.0,0.18,0.1,1.2,0.09,DEPTH/2,palette.trim);
  box(0.75,0.18,0.1,-3.83,0.09,DEPTH/2,palette.trim);

  const grid=[];
  for(let x=-WIDTH/2+0.7;x<WIDTH/2;x+=0.7)grid.push(x,0.022,-DEPTH/2,x,0.022,DEPTH/2);
  for(let z=-DEPTH/2+0.7;z<DEPTH/2;z+=0.7)grid.push(-WIDTH/2,0.022,z,WIDTH/2,0.022,z);
  const gridGeometry=new T.BufferGeometry();gridGeometry.setAttribute('position',new T.Float32BufferAttribute(grid,3));
  geometries.set('grid',gridGeometry);
  const gridMaterial=new T.LineBasicMaterial({color:'#c6d5cb',transparent:true,opacity:0.65});
  materials.add(gridMaterial);scene.add(new T.LineSegments(gridGeometry,gridMaterial));

  // Blackboard and teacher's desk.
  box(3.75,1.35,0.12,0,1.75,-DEPTH/2+0.12,palette.woodEdge);
  const boardMap=texture((c,w,h)=>{
    c.fillStyle='#245544';c.fillRect(0,0,w,h);
    c.fillStyle='#ecf4df';c.font='500 30px "Be Vietnam Pro",sans-serif';
    c.fillText('Smart Classroom',34,66);
    c.strokeStyle='#98bca2';c.lineWidth=2;c.globalAlpha=0.65;
    for(let i=0;i<4;i++){c.beginPath();c.moveTo(36,105+i*28);c.lineTo(i%2?320:445,105+i*28);c.stroke();}
  });
  const boardMaterial=material('#ffffff',{map:boardMap});
  box(3.59,1.19,0.018,0,1.75,-DEPTH/2+0.19,boardMaterial);
  box(3.75,0.045,0.2,0,1.055,-DEPTH/2+0.2,palette.woodEdge);
  box(1.65,0.09,0.65,0,0.78,-2.02,palette.wood);
  box(1.4,0.64,0.08,0,0.38,-2.23,palette.wall);
  for(const x of [-0.7,0.7])box(0.07,0.74,0.48,x,0.37,-2.02,palette.legs);
  box(0.3,0.035,0.22,-0.28,0.85,-2.0,palette.green);

  for(let row=0;row<4;row++)for(let column=0;column<3;column++) {
    const x=(column-1)*2.36,z=-1.18+row*1.02;
    box(1.42,0.08,0.52,x,0.77,z,palette.wood);
    box(1.34,0.045,0.46,x,0.71,z,palette.woodEdge);
    for(const dx of [-0.59,0.59])for(const dz of [-0.17,0.17])box(0.035,0.70,0.035,x+dx,0.35,z+dz,palette.legs);
    box(1.15,0.035,0.035,x,0.18,z+0.17,palette.legs);
    for(const dx of [-0.38,0.38]) {
      const chairZ=z+0.49;
      box(0.37,0.06,0.34,x+dx,0.43,chairZ,palette.chair);
      box(0.37,0.32,0.055,x+dx,0.65,chairZ+0.15,palette.chair);
      for(const side of [-0.14,0.14]) {
        box(0.027,0.41,0.027,x+dx+side,0.205,chairZ-0.11,palette.legs);
        box(0.027,0.70,0.027,x+dx+side,0.35,chairZ+0.13,palette.legs);
      }
    }
  }

  // Two windows, retained on the cutaway side of the original plan.
  for(const z of [-1.25,1.1]) {
    box(0.07,1.4,1.35,WIDTH/2,1.72,z,palette.window,scene,false);
    for(const dz of [-0.7,0,0.7])box(0.09,1.48,0.045,WIDTH/2,1.72,z+dz,palette.white);
    for(const y of [0.98,2.46])box(0.09,0.05,1.45,WIDTH/2,y,z,palette.white);
    box(0.2,0.045,1.5,WIDTH/2-0.04,0.95,z,palette.trim);
  }
  // Entrance at the same corner as the 2D view.
  for(const x of [-3.38,-2.39])box(0.065,2.2,0.09,x,1.1,DEPTH/2,palette.woodEdge);
  box(1.06,0.065,0.09,-2.885,2.22,DEPTH/2,palette.woodEdge);
  const door=new T.Group();door.position.set(-3.35,0,DEPTH/2);door.rotation.y=-Math.PI/3.5;scene.add(door);
  box(0.92,2.11,0.045,0.46,1.08,0,palette.wood,door);
  box(0.04,0.04,0.1,0.8,1.05,0.06,palette.metal,door);

  const glowMap=texture((c,w,h)=>{
    const gradient=c.createRadialGradient(w/2,h/2,0,w/2,h/2,w/2);
    gradient.addColorStop(0,'rgba(255,214,117,.65)');gradient.addColorStop(1,'rgba(255,214,117,0)');
    c.fillStyle=gradient;c.fillRect(0,0,w,h);
  },128,128);

  for(const device of DEVICES) {
    const x=((device.x*5.8-42)/496-0.5)*WIDTH;
    const z=((device.y*4-30)/332-0.5)*DEPTH;
    const y=({relay1:2.7,relay2:2.7,temperature:1.3,light:1.5,noise:0.95,smoke:2.65,camera:2.35,speaker:1.9,esp32:0.7})[device.id];
    const group=new T.Group();group.position.set(x,y,z);group.userData.deviceId=device.id;scene.add(group);
    hardware.set(device.id,group);targets.push(group);
    if(device.type==='light') {
      box(0.82,0.065,0.26,0,0,0,palette.white,group);
      const panel=material('#dee4db',{emissive:'#000000',emissiveIntensity:0});
      box(0.71,0.02,0.2,0,-0.046,0,panel,group);
      const poolMaterial=new T.MeshBasicMaterial({map:glowMap,transparent:true,depthWrite:false,opacity:0});
      materials.add(poolMaterial);
      const poolGeometry=new T.PlaneGeometry(3.1,3.1);geometries.set(`pool-${device.id}`,poolGeometry);
      const pool=new T.Mesh(poolGeometry,poolMaterial);pool.rotation.x=-Math.PI/2;pool.position.set(x,0.028,z);scene.add(pool);
      lamps.set(device.id,{panel,poolMaterial});
    }else if(device.id==='camera') {
      group.rotation.y=Math.PI/4;
      box(0.25,0.17,0.32,0,0,0,palette.white,group);
      const lens=round(0.074,0.08,0,0,0.19,palette.black,group);lens.rotation.x=Math.PI/2;
      box(0.08,0.16,0.07,0,-0.12,-0.08,palette.metal,group);
    }else if(device.id==='smoke') {
      round(0.19,0.09,0,0,0,palette.white,group);
      round(0.12,0.025,0,-0.06,0,palette.metal,group);
    }else if(device.id==='speaker') {
      box(0.13,0.4,0.26,0,0,0,palette.dark,group);
      box(0.014,0.31,0.2,-0.08,0,0,palette.black,group);
    }else if(device.id==='esp32') {
      box(0.13,0.3,0.24,0,0,0,palette.white,group);
      box(0.015,0.23,0.17,0.075,0,0,palette.green,group);
    }else {
      box(0.18,0.22,0.12,0,0,0,palette.white,group);
      box(0.1,0.08,0.025,0,0,0.075,palette.green,group);
    }
    hotspots.set(device.id,{element:root.querySelector(`[data-device="${device.id}"]`),position:new T.Vector3(x,y+0.28,z)});
  }

  const ringGeometry=new T.TorusGeometry(0.28,0.025,8,48);geometries.set('selection-ring',ringGeometry);
  const ringMaterial=new T.MeshBasicMaterial({color:'#0b9669'});materials.add(ringMaterial);
  const ring=new T.Mesh(ringGeometry,ringMaterial);ring.rotation.x=-Math.PI/2;scene.add(ring);

  // Fit the actual cutaway geometry, rather than the missing front wall/roof corners.
  const fitPoints=[];
  scene.updateMatrixWorld(true);
  scene.traverse(object=>{
    if(!object.isMesh||object===ring)return;
    object.geometry.computeBoundingBox();
    const bounds=object.geometry.boundingBox;
    for(const x of [bounds.min.x,bounds.max.x])for(const y of [bounds.min.y,bounds.max.y])for(const z of [bounds.min.z,bounds.max.z])
      fitPoints.push(new T.Vector3(x,y,z).applyMatrix4(object.matrixWorld));
  });

  function render() {
    frame=0;
    if(ctx.disposed||document.hidden||!root.isConnected)return;
    renderer.render(scene,camera);
    const width=canvasHost.clientWidth,height=canvasHost.clientHeight;
    for(const item of hotspots.values()) {
      point.copy(item.position).project(camera);
      const visible=point.z>-1&&point.z<1&&Math.abs(point.x)<0.94&&Math.abs(point.y)<0.91;
      item.element.hidden=!visible;
      item.element.style.left=`${(point.x+1)*width/2}px`;
      item.element.style.top=`${(1-point.y)*height/2}px`;
    }
    root.dataset.sceneReady='true';root.querySelector('.scene-loading').hidden=true;
  }
  function requestRender() { if(!frame&&!ctx.disposed)frame=requestAnimationFrame(render); }
  function fit(direction=presetDirection) {
    presetDirection=direction;
    const target=new T.Vector3(0,0.8,0),right=new T.Vector3().crossVectors(new T.Vector3(0,1,0),direction).normalize();
    const up=new T.Vector3().crossVectors(direction,right).normalize(),tan=Math.tan(T.MathUtils.degToRad(camera.fov/2));
    let distance=6;
    for(const vertex of fitPoints) {
      point.copy(vertex).sub(target);
      distance=Math.max(distance,point.dot(direction)+Math.abs(point.dot(up))/tan,
        point.dot(direction)+Math.abs(point.dot(right))/(tan*camera.aspect));
    }
    controls.target.copy(target);camera.position.copy(target).addScaledVector(direction,distance*1.09);
    controls.update();moved=false;requestRender();
  }
  function resize() {
    if(ctx.disposed)return;
    const width=canvasHost.clientWidth,height=canvasHost.clientHeight;
    if(!width||!height)return;
    renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
    if(!moved)fit();else requestRender();
  }
  function select(id) {
    selected=id;
    const selectedObject=hardware.get(id);
    if(selectedObject)ring.position.copy(selectedObject.position).add(new T.Vector3(0,-0.09,0));
    for(const [key,item] of hotspots){item.element.classList.toggle('selected',key===id);item.element.setAttribute('aria-pressed',String(key===id));}
    requestRender();
  }
  function update(nextRoom) {
    room=nextRoom;
    for(const device of DEVICES) {
      const button=hotspots.get(device.id).element;
      const online=connected(room,device),on=online&&device.type==='light'&&room[device.id]===true;
      button.classList.toggle('is-offline',!online);button.classList.toggle('is-on',on);
      button.classList.toggle('has-alert',online&&breached(room,device.id));
      button.querySelector('[data-scene-value]').textContent=reading(room,device);
      button.setAttribute('aria-label',`${device.name} · ${reading(room,device)}`);
      const lamp=lamps.get(device.id);
      if(lamp){lamp.panel.emissive.set(on?'#ffe3a1':'#000000');lamp.panel.emissiveIntensity=on?0.7:0;lamp.poolMaterial.opacity=on?0.55:0;}
    }
    root.querySelector('[data-scene-people]').textContent=`${room.online?room.people:'—'} người trong phòng`;
    const signature=DEVICES.map(d=>`${connected(room,d)}:${room[d.id]===true}:${breached(room,d.id)}`).join('|');
    if(signature!==stateSignature){stateSignature=signature;requestRender();}
  }
  controls.addEventListener('change',requestRender);
  controls.addEventListener('start',()=>{moved=true;});
  root.querySelector('.scene-tools').addEventListener('click',event=>{
    const action=event.target.closest('[data-scene-action]')?.dataset.sceneAction;
    if(action==='home')fit(defaultDirection);
    if(action==='top')fit(new T.Vector3(0,1,0.001).normalize());
    if(action==='zoom-in'||action==='zoom-out'){
      point.copy(camera.position).sub(controls.target);
      point.setLength(T.MathUtils.clamp(point.length()*(action==='zoom-in'?0.85:1.18),controls.minDistance,controls.maxDistance));
      camera.position.copy(controls.target).add(point);controls.update();moved=true;requestRender();
    }
  },options);
  let down=null;
  canvas.addEventListener('pointerdown',event=>{down={x:event.clientX,y:event.clientY};},options);
  canvas.addEventListener('pointerup',event=>{
    if(!down||Math.hypot(event.clientX-down.x,event.clientY-down.y)>5)return;
    const rect=canvas.getBoundingClientRect();pointer.set((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1);
    raycaster.setFromCamera(pointer,camera);
    const hit=raycaster.intersectObjects(targets,true)[0];
    let object=hit?.object;
    while(object&&!object.userData.deviceId)object=object.parent;
    if(object){select(object.userData.deviceId);onSelect(object.userData.deviceId);}
    down=null;
  },options);
  canvas.addEventListener('webglcontextlost',event=>{
    event.preventDefault();if(!ctx.disposed)onError(new Error('WebGL context lost'));
  },options);
  document.addEventListener('visibilitychange',requestRender,options);
  const observer=new ResizeObserver(resize);observer.observe(canvasHost);
  ctx.select=select;ctx.update=update;
  ctx.cleanup=()=>{
    cancelAnimationFrame(frame);observer.disconnect();abort.abort();controls.dispose();
    for(const geometry of geometries.values())geometry.dispose();
    for(const mat of materials)mat.dispose();for(const tex of textures)tex.dispose();
    sun.shadow.dispose();renderer.dispose();renderer.forceContextLoss();canvas.remove();
    root.removeAttribute('data-scene-ready');
  };
  select(selected);update(room);resize();
}
