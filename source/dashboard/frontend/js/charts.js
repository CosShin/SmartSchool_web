import {SENSORS} from './mock-data.js';
import {dateTime} from './ui.js';
const charts = new Set();
export function trendChart(canvas, rows, keys = ['temperature'], options = {}) {
  if (!canvas || !window.Chart) return null;
  Chart.defaults.font.family = "'Be Vietnam Pro', 'Segoe UI', sans-serif";
  Chart.defaults.color = '#68748b';
  const chart = new Chart(canvas, {
    type: 'line',
    data: {
      labels: rows.map(r=>dateTime(r.created_at, options.longRange ? {day:'2-digit',month:'2-digit'} : {})),
      datasets: keys.map(key=>({label:SENSORS[key].label, data:rows.map(r=>r[key]), borderColor:SENSORS[key].color,
        backgroundColor:ctx=>{const gradient=ctx.chart.ctx.createLinearGradient(0,0,0,240);gradient.addColorStop(0,SENSORS[key].color+'20');gradient.addColorStop(1,SENSORS[key].color+'00');return gradient;},
        fill:keys.length===1,tension:.35,borderWidth:2,pointRadius:0,pointHoverRadius:4}))
    },
    options: {responsive:true,maintainAspectRatio:false,animation:{duration:400},interaction:{intersect:false,mode:'index'},
      plugins:{legend:{display:keys.length>1,position:'bottom',labels:{boxWidth:8,usePointStyle:true}},tooltip:{backgroundColor:'#1b295d',padding:12,displayColors:false}},
      scales:{x:{grid:{display:false},border:{display:false},ticks:{maxTicksLimit:options.compact?4:7,maxRotation:0,font:{size:11}}},
        y:{grid:{color:'#edf1f8',drawTicks:false},border:{display:false},ticks:{padding:10,maxTicksLimit:5,font:{size:11}},title:{display:true,text:keys.length===1?SENSORS[keys[0]].unit:'',align:'end',font:{size:10}}}}}
  });
  chart.$liveRoom=options.liveRoom;
  chart.$keys=keys;
  chart.$lastTimestamp=rows[rows.length-1]?.created_at;
  chart.$pointTime=Date.parse(chart.$lastTimestamp)||0;
  chart.$gap=rows.length>1?chart.$pointTime-Date.parse(rows[rows.length-2].created_at):0;
  charts.add(chart); return chart;
}
export function destroyCharts() { charts.forEach(chart=>chart.destroy()); charts.clear(); }
export function updateLiveCharts(rooms) {
  charts.forEach(chart=>{
    const room=rooms.find(r=>r.id===chart.$liveRoom);
    if(!room?.online||!room.updated_at||room.updated_at===chart.$lastTimestamp)return;
    chart.$lastTimestamp=room.updated_at;
    // Inside one history bucket the newest reading replaces the last point, so a day chart stays a day chart.
    const time=Date.parse(room.updated_at), keep=time-chart.$pointTime<chart.$gap?-1:undefined;
    if(keep===undefined)chart.$pointTime=time;
    // Replace arrays together so category-scale caches cannot retain indices
    // from a previous window when repeated minute labels leave the chart.
    chart.data.labels=[...chart.data.labels.slice(0,keep),dateTime(room.updated_at)].slice(-120);
    chart.data.datasets.forEach((data,i)=>{data.data=[...data.data.slice(0,keep),room[chart.$keys[i]]].slice(-120);});
    chart.stop();
    chart.update('none');
  });
}
