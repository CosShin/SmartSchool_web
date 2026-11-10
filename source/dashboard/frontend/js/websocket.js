import {CONFIG, store} from './config.js';
export function startRealtime() {
  let socket, attempts = 0, retryTimer, heartbeat, closed = false;
  function connection(connected) { store.connected = connected; window.dispatchEvent(new CustomEvent('connection-change')); }
  function connect() {
    if (closed || !navigator.onLine) return;
    socket = new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}${CONFIG.ws}`);
    socket.onopen = () => { attempts = 0; connection(true); heartbeat = setInterval(()=>{if(socket.readyState===1)socket.send('ping');},20000); };
    socket.onmessage = event => {
      let payload; try { payload = JSON.parse(event.data); } catch { return; }
      if (payload.type === 'snapshot') {
        Object.assign(store, {rooms:payload.rooms, alerts:payload.alerts, system:payload.system,lastUpdate:Date.now()});
        window.dispatchEvent(new CustomEvent('realtime', {detail:payload}));
      }
    };
    socket.onerror = () => socket.close();
    socket.onclose = event => {
      connection(false); clearInterval(heartbeat);
      if (event.code === 4401) { closed = true; window.dispatchEvent(new CustomEvent('auth-required')); return; }
      // On reconnect the server sends a fresh snapshot first, so nothing stale survives the gap.
      if(!closed&&navigator.onLine)retryTimer=setTimeout(connect, Math.min(1000*2**attempts++, CONFIG.reconnectMax));
    };
  }
  document.addEventListener('visibilitychange',()=>{ if(!document.hidden && socket?.readyState===3){clearTimeout(retryTimer);connect();} });
  window.addEventListener('offline',()=>{connection(false);clearTimeout(retryTimer);socket?.close();});
  window.addEventListener('online',()=>{clearTimeout(retryTimer);if(!socket||socket.readyState>=2)connect();});
  // Downloads may trigger beforeunload while the document stays open. Only
  // dispose the socket when the document actually leaves the page.
  window.addEventListener('pagehide',()=>{closed=true;clearTimeout(retryTimer);clearInterval(heartbeat);socket?.close();});
  window.addEventListener('pageshow',event=>{if(event.persisted){closed=false;connect();}});
  connect();
}
