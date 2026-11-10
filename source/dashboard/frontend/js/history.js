import {store, CONFIG} from './config.js';
import {SENSORS} from './mock-data.js';
import {icon, icons, esc, api, roomOptions, empty, dateTime} from './ui.js';
import {trendChart, destroyCharts} from './charts.js';

let filters, page=1, request=0, view='charts', embeddedView=false;
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:CONFIG.timezone,year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());

export async function renderHistory(parts,embedded=false) {
  filters={room:parts[1]||store.rooms[0]?.id,sensor:'all',range:'today',date:today()};page=1;view='charts';embeddedView=embedded;
  return `<div class="history-page ${embedded?'is-embedded':''}">
    ${embedded?'':`<div class="page-heading history-page-heading"><h1>Lịch sử cảm biến</h1><a class="btn btn-outline-primary" id="export-csv" href="#">${icon('download')} Xuất CSV</a></div>`}
    <section class="panel history-filters" aria-label="Bộ lọc lịch sử">
      <div><label for="filter-room">Phòng học</label><select id="filter-room" class="form-select">${roomOptions(filters.room)}</select></div>
      <div><label for="filter-sensor">Cảm biến</label><select id="filter-sensor" class="form-select"><option value="all">Tất cả cảm biến</option>${Object.entries(SENSORS).map(([key,m])=>`<option value="${key}">${m.label}</option>`).join('')}</select></div>
      <div><label for="filter-range">Khoảng thời gian</label><select id="filter-range" class="form-select"><option value="1h">1 giờ qua</option><option value="today" selected>Trong ngày</option><option value="7d">7 ngày</option><option value="30d">30 ngày</option></select></div>
      <div><label for="filter-date">Ngày kết thúc</label><input type="date" id="filter-date" class="form-control" value="${today()}" max="${today()}"></div>
      <button class="btn btn-primary filter-apply" id="apply-filters">${icon('sliders-horizontal')} Áp dụng</button>
    </section>
    <div id="history-results" class="history-results"><div class="loading-state"><div class="spinner-border spinner-border-sm"></div> Đang tải dữ liệu...</div></div>
  </div>`;
}

function query(extra={}) { return new URLSearchParams({range:filters.range,date:filters.date,sensor:filters.sensor,page:String(page),limit:String(CONFIG.pageSize),...extra}).toString(); }
function formatNumber(number) { return number==null?'—':Number(number).toLocaleString(CONFIG.locale,{maximumFractionDigits:1}); }

function summaryCards(data,keys) {
  return `<div class="history-summary ${keys.length===1?'is-single':''}" style="--summary-columns:${keys.length}">${keys.map(key=>{
    const meta=SENSORS[key], stats=data.summary[key];
    return `<article class="panel history-summary-card"><div class="history-summary-title"><h3><span style="color:${meta.color}">${icon(meta.icon)}</span>${meta.label}</h3><span class="history-unit">${meta.unit}</span></div><div class="summary-values">${[['min','Thấp nhất'],['max','Cao nhất'],['avg','Trung bình']].map(([stat,label])=>`<div><span>${label}</span><strong>${formatNumber(stats?.[stat])}</strong></div>`).join('')}</div></article>`;
  }).join('')}</div>`;
}

function chartPanels(data,keys,roomName) {
  return data.total?`<div class="history-chart-grid ${keys.length===1?'is-single':''}">${keys.map(key=>`<section class="panel history-chart"><div class="panel-heading"><h3>${icon(SENSORS[key].icon)}${SENSORS[key].label}</h3><span class="history-unit">${SENSORS[key].unit}</span></div><div class="chart-wrap"><canvas id="history-chart-${key}" role="img" aria-label="Biểu đồ ${SENSORS[key].label.toLowerCase()} ${esc(roomName)}"></canvas></div></section>`).join('')}</div>`:empty('Không có dữ liệu trong khoảng thời gian này','Chọn phòng hoặc ngày khác để xem dữ liệu cảm biến.','chart-no-axes-combined');
}

function recordsPanel(data) {
  return `<section class="panel records-panel history-workspace" id="history-records" role="tabpanel" aria-labelledby="history-records-tab" tabindex="0" hidden>
    <div class="panel-heading"><h3>Bản ghi cảm biến</h3><a class="text-link" href="${CONFIG.api}/rooms/${filters.room}/history?${query({export:'true'})}">${icon('download')} Xuất CSV</a></div>
    <div class="table-responsive"><table class="data-table"><thead><tr><th scope="col">Thời gian</th><th scope="col">Phòng học</th>${Object.values(SENSORS).map(meta=>`<th scope="col">${meta.label} <span>(${meta.unit})</span></th>`).join('')}</tr></thead><tbody>${data.records.map(row=>`<tr><td>${dateTime(row.created_at,{second:'2-digit',day:'2-digit',month:'2-digit'})}</td><td><span class="table-room-dot"></span>${esc(store.rooms.find(room=>room.id===row.room_id)?.name)}</td>${Object.keys(SENSORS).map(key=>`<td class="${key===filters.sensor?'selected-sensor':''}">${formatNumber(row[key])}</td>`).join('')}</tr>`).join('')||'<tr><td colspan="7" class="text-center py-4 text-muted">Chưa có bản ghi</td></tr>'}</tbody></table></div>
    <div class="pagination-bar"><span>Hiển thị ${data.total?(page-1)*CONFIG.pageSize+1:0}–${Math.min(page*CONFIG.pageSize,data.total)} / ${data.total.toLocaleString(CONFIG.locale)} bản ghi</span><div><button class="pagination-button" id="previous-page" ${page===1?'disabled':''} aria-label="Trang trước">${icon('chevron-left')}</button><span>Trang ${page} / ${Math.max(1,Math.ceil(data.total/CONFIG.pageSize))}</span><button class="pagination-button" id="next-page" ${page*CONFIG.pageSize>=data.total?'disabled':''} aria-label="Trang sau">${icon('chevron-right')}</button></div></div>
  </section>`;
}

async function loadHistory() {
  const current=++request;
  const results=document.querySelector('#history-results');if(!results)return;
  results.classList.add('is-loading');results.classList.remove('is-error');results.setAttribute('aria-busy','true');
  const exportLink=document.querySelector('#export-csv');
  if(exportLink)exportLink.href=`${CONFIG.api}/rooms/${filters.room}/history?${query({export:'true'})}`;
  try {
    const data=await api(`/rooms/${filters.room}/history?${query()}`);
    if(current!==request||!results.isConnected)return;
    destroyCharts();
    const keys=filters.sensor==='all'?Object.keys(SENSORS):[filters.sensor];
    const roomName=store.rooms.find(room=>room.id===filters.room)?.name||'';
    const summary=summaryCards(data,keys);
    results.innerHTML=`${embeddedView?`<details class="history-summary-drawer"><summary>${icon('chart-column')}Thống kê${icon('chevron-down','details-chevron')}</summary>${summary}</details>`:summary}
      <div class="history-view-bar"><div class="history-view-tabs" role="tablist" aria-label="Cách xem lịch sử"><button type="button" role="tab" id="history-charts-tab" data-history-view="charts" aria-controls="history-charts" aria-selected="true">${icon('chart-no-axes-combined')}Biểu đồ</button><button type="button" role="tab" id="history-records-tab" data-history-view="records" aria-controls="history-records" aria-selected="false" tabindex="-1">${icon('table-2')}Bản ghi</button></div><span class="history-result-count">${esc(roomName)}<span>${data.total.toLocaleString(CONFIG.locale)} bản ghi</span></span></div>
      <div class="history-workspace history-charts-view" id="history-charts" role="tabpanel" aria-labelledby="history-charts-tab" tabindex="0">${chartPanels(data,keys,roomName)}</div>
      ${recordsPanel(data)}`;
    icons();
    let chartsReady=false;
    const charts=[];
    const tabs=[...results.querySelectorAll('[data-history-view]')];
    function activateView(next) {
      view=next;
      tabs.forEach(tab=>{const active=tab.dataset.historyView===view;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;});
      results.querySelector('#history-charts').hidden=view!=='charts';
      results.querySelector('#history-records').hidden=view!=='records';
      if(view==='charts') {
        if(!chartsReady) { keys.forEach(key=>charts.push(trendChart(document.querySelector(`#history-chart-${key}`),data.chart,[key],{longRange:['7d','30d'].includes(filters.range),compact:keys.length>1})));chartsReady=true; }
        else charts.forEach(chart=>chart?.resize());
      }
    }
    tabs.forEach((tab,index)=>{
      tab.onclick=()=>activateView(tab.dataset.historyView);
      tab.onkeydown=event=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
        event.preventDefault();
        const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
        tabs[next].click();tabs[next].focus();
      };
    });
    activateView(view);
    document.querySelector('#previous-page').onclick=()=>{page--;loadHistory();};
    document.querySelector('#next-page').onclick=()=>{page++;loadHistory();};
  } catch(error) {if(current===request&&results.isConnected){results.classList.add('is-error');results.innerHTML=empty('Không tải được dữ liệu',esc(error.message),'wifi-off')+'<button class="btn btn-primary" id="retry-history">Thử lại</button>';document.querySelector('#retry-history').onclick=loadHistory;icons();}}
  finally {if(current===request){results.classList.remove('is-loading');results.setAttribute('aria-busy','false');}}
}

export async function mountHistory() {
  document.querySelector('#apply-filters').onclick=()=>{
    const dateInput=document.querySelector('#filter-date');
    if(!dateInput.value||!dateInput.checkValidity()){dateInput.reportValidity();return;}
    filters={room:document.querySelector('#filter-room').value,sensor:document.querySelector('#filter-sensor').value,range:document.querySelector('#filter-range').value,date:dateInput.value};page=1;loadHistory();
  };
  await loadHistory();
}
