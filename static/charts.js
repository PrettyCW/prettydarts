"use strict";
(()=>{
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=(v,suffix="")=>v==null?"—":Number(v).toLocaleString(undefined,{maximumFractionDigits:2})+suffix;
const colors=["#b8b2c0","#f3b4c6","#b5e7d2","#c7b7ec","#e4cc8d"];
function line(container,points,series,{title="",suffix="",timezone="UTC",unit="match",ceiling=null,coverage=[]}={}){
 const valid=points.flatMap(p=>series.map(s=>p[s[0]])).filter(Number.isFinite);
 if(!valid.length){container.innerHTML='<p class="muted">No recorded values for '+esc(title.toLowerCase())+'.</p>';return}
 const w=640,h=240,left=50,right=16,top=14,bottom=32;
 const min=Math.min(0,...valid),max=ceiling??Math.max(1,...valid)*1.08;
 const x=i=>left+(w-left-right)*(points.length===1?.5:i/(points.length-1));
 const y=v=>h-bottom-(h-top-bottom)*(v-min)/(max-min);
 const date=t=>new Intl.DateTimeFormat(undefined,{timeZone:timezone,dateStyle:"medium"}).format(new Date(t*1000));
 let g='<svg class="analytics-svg" viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+esc(title)+'">';
 for(let i=0;i<=4;i++){const val=min+(max-min)*i/4,yy=y(val);g+='<line x1="'+left+'" x2="'+(w-right)+'" y1="'+yy+'" y2="'+yy+'" stroke="#393340"/><text x="'+(left-5)+'" y="'+(yy+5)+'" text-anchor="end" font-size="13" fill="#bdb6c3">'+esc(fmt(val,suffix))+'</text>'}
 series.forEach(([field,name],j)=>{
  let prev=null;points.forEach((p,i)=>{const v=p[field];if(!Number.isFinite(v)){prev=null;return}const a=x(i),b=y(v);if(prev)g+='<line x1="'+prev[0]+'" y1="'+prev[1]+'" x2="'+a+'" y2="'+b+'" stroke="'+colors[j]+'" stroke-width="2.5"/>';g+='<circle cx="'+a+'" cy="'+b+'" r="'+(points.length<25?3.4:1.9)+'" fill="'+colors[j]+'"/>';prev=[a,b]});
 });
 g+='<line class="chart-cursor" x1="'+x(points.length-1)+'" x2="'+x(points.length-1)+'" y1="'+top+'" y2="'+(h-bottom)+'" stroke="#f5e7ed" stroke-dasharray="4 4"/><text x="'+left+'" y="'+(h-8)+'" font-size="13" fill="#bdb6c3">'+esc(date(points[0].played_at))+'</text>';
 if(points.length>1)g+='<text x="'+(w-right)+'" y="'+(h-8)+'" text-anchor="end" font-size="13" fill="#bdb6c3">'+esc(date(points.at(-1).played_at))+'</text>';
 g+='</svg>';
 container.innerHTML=g+'<div class="chart-legend">'+series.map(([_,name],j)=>'<span><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="'+colors[j]+'"/></svg>'+esc(name)+'</span>').join("")+'</div><label class="chart-range">Explore data points<input aria-label="'+esc(title)+' data point" type="range" min="0" max="'+(points.length-1)+'" step="1" value="'+(points.length-1)+'" '+(points.length===1?"disabled":"")+'></label><div class="chart-values" aria-live="polite"></div>';
 const svg=container.querySelector("svg"),range=container.querySelector("input"),cursor=container.querySelector(".chart-cursor"),out=container.querySelector(".chart-values");
 let selected=-1;
 function show(i){i=Math.max(0,Math.min(points.length-1,Math.round(i)));if(i===selected)return;selected=i;range.value=i;cursor.setAttribute("x1",x(i));cursor.setAttribute("x2",x(i));const p=points[i];
  out.innerHTML='<strong>'+esc(date(p.played_at)+(unit==="profile"?" · Sample "+p.index:unit==="practice"?" · Practice #"+p.id:" · Match #"+p.match_id+(unit==="leg"&&p.leg?" · Leg "+p.leg:"")))+'</strong><div class="chart-value-grid">'+series.map(([field,name])=>'<span>'+esc(name)+' <b>'+esc(fmt(p[field],suffix))+'</b></span>').join("")+'</div>'+(coverage.length?'<p class="muted">'+coverage.map(([field,name])=>esc(name+": "+fmt(p[field]))).join(" · ")+'</p>':"");
 }
 range.addEventListener("input",()=>show(Number(range.value)));
 function pointer(e){const r=svg.getBoundingClientRect();if(!r.width)return;const local=(e.clientX-r.left)*w/r.width;show((local-left)/(w-left-right)*(points.length-1))}
 svg.addEventListener("pointermove",e=>{if(e.pointerType==="mouse"||e.buttons)pointer(e)});
 svg.addEventListener("pointerdown",pointer);
 show(points.length-1);
}
function bars(container,rows,{label="Visits"}={}){
 if(!rows.some(r=>r.count>0)){container.innerHTML='<p class="muted">No recorded visits in this selection.</p>';return}
 const w=640,h=210,l=36,r=12,t=10,b=36,m=Math.max(...rows.map(r=>r.count)),width=(w-l-r)/rows.length;
 let g='<svg class="analytics-svg" viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+esc(label)+'">';
 rows.forEach((row,i)=>{const height=row.count/m*(h-t-b),x=l+i*width+width*.15,yy=h-b-height;g+='<rect x="'+x+'" y="'+yy+'" width="'+(width*.7)+'" height="'+height+'" rx="3" fill="#d68da6"><title>'+esc(row.label+": "+row.count+" "+label.toLowerCase())+'</title></rect><text x="'+(x+width*.35)+'" y="'+(yy-4)+'" text-anchor="middle" fill="#f3b4c6" font-size="13">'+row.count+'</text><text x="'+(x+width*.35)+'" y="'+(h-b+17)+'" text-anchor="middle" fill="#bdb6c3" font-size="12">'+esc(row.label)+'</text>'});
 container.innerHTML=g+'</svg><div class="chart-value-grid">'+rows.map(row=>'<span>'+esc(row.label)+' <b>'+fmt(row.count)+'</b></span>').join("")+'</div>';
}
const boardNumbers=[20,1,18,4,13,6,10,15,2,17,3,19,7,16,8,11,14,9,12,5];
const segmentLabel=id=>({"25":"Outer bull",BULL:"Inner bull",MISS:"Miss"})[id]||
 ({S:"Single",D:"Double",T:"Triple"})[id[0]]+" "+id.slice(1);
const boardGroups=[
 ["Single",boardNumbers.map(n=>"S"+n)],["Double",boardNumbers.map(n=>"D"+n)],
 ["Triple",boardNumbers.map(n=>"T"+n)],["Outer bull",["25"]],
 ["Inner bull",["BULL"]],["Miss",["MISS"]]
];

function heatmap(container,segments,total){
 if(!total){
  container.innerHTML='<p class="muted">No individual darts recorded in this selection.</p>';
  return;
 }
 const counts=new Map(segments.map(s=>[s.segment,s.hits]));
 const count=id=>counts.get(id)||0;
 const percent=n=>fmt(100*n/total,"%");
 const peak=Math.max(1,...segments.filter(s=>s.segment!=="MISS").map(s=>s.hits));
 const fill=id=>count(id)
  ? "hsl(338 55% "+(28+50*Math.sqrt(count(id)/peak))+"%)" : "#29242f";
 const throws=n=>fmt(n)+(n===1?" throw":" throws");
 const aria=id=>segmentLabel(id)+", "+throws(count(id))+", "+percent(count(id));
 const attrs=id=>'data-segment="'+id+'" role="button" tabindex="-1" aria-pressed="false" aria-label="'+aria(id)+'" fill="'+fill(id)+'"';
 const point=(r,index)=>{
  const angle=index*Math.PI/10;
  return [+(160+r*Math.sin(angle)).toFixed(3),+(160-r*Math.cos(angle)).toFixed(3)].join(" ");
 };
 const sector=(i,inner,outer)=>{
  const a=i-.5,b=i+.5;
  return "M "+point(outer,a)+" A "+outer+" "+outer+" 0 0 1 "+point(outer,b)+
   " L "+point(inner,b)+" A "+inner+" "+inner+" 0 0 0 "+point(inner,a)+" Z";
 };
 const path=(i,inner,outer)=>'<path d="'+sector(i,inner,outer)+'"/>';
 let svg='<svg class="dartboard" viewBox="0 0 320 320" role="group" aria-label="Dartboard segments">';
 boardNumbers.forEach((n,i)=>{
  svg+='<g '+attrs("D"+n)+'>'+path(i,122,140)+'</g>';
  svg+='<g '+attrs("T"+n)+'>'+path(i,70,88)+'</g>';
  svg+='<g '+attrs("S"+n)+'>'+path(i,30,70)+path(i,88,122)+'</g>';
  const [x,y]=point(151,i).split(" ");
  svg+='<text x="'+x+'" y="'+y+'" text-anchor="middle" dominant-baseline="central">'+n+'</text>';
 });
 svg+='<circle '+attrs("25")+' cx="160" cy="160" r="30"/>';
 svg+='<circle '+attrs("BULL")+' cx="160" cy="160" r="14"/></svg>';
 const rows=boardGroups.map(([label,ids])=>{
  const n=ids.reduce((sum,id)=>sum+count(id),0);
  return '<tr><th scope="row">'+label+'</th><td>'+fmt(n)+'</td><td>'+percent(n)+'</td></tr>';
 }).join("");
 container.innerHTML='<p>'+fmt(total)+' recorded individual darts, including misses.</p>'+
  '<p class="muted">Brighter segments were hit more often. Tap, hover, or use the arrow keys on the board to inspect.</p>'+
  '<div class="dartboard-layout">'+svg+'<div><div class="dartboard-selection">'+
  '<button type="button" data-segment="MISS" aria-pressed="false">Miss</button>'+
  '<p data-segment-detail aria-live="polite"></p></div><table><thead><tr><th>Ring</th><th>Throws</th><th>Share</th></tr></thead><tbody>'+rows+'</tbody></table></div></div>';
 const board=container.querySelector("svg");
 const controls=Array.from(board.querySelectorAll("[data-segment]"));
 const detail=container.querySelector("[data-segment-detail]");
 const miss=container.querySelector("button");
 let selected;
 function show(control){
  if(selected===control)return;
  const id=control.dataset.segment;
  if(selected)selected.setAttribute("aria-pressed","false");
  selected=control;
  selected.setAttribute("aria-pressed","true");
  if(control!==miss){
   const previous=board.querySelector('[tabindex="0"]');
   if(previous)previous.setAttribute("tabindex","-1");
   control.setAttribute("tabindex","0");
  }
  const n=count(id);
  detail.textContent=segmentLabel(id)+" · "+throws(n)+" · "+percent(n);
 }
 for(const control of controls){
  control.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse")show(control)});
  control.addEventListener("click",()=>show(control));
  control.addEventListener("focus",()=>show(control));
 }
 miss.addEventListener("click",()=>show(miss));
 board.addEventListener("keydown",e=>{
  const i=controls.indexOf(e.target);
  if(i===-1)return;
  const direction=({ArrowLeft:-1,ArrowRight:1,ArrowUp:-1,ArrowDown:1})[e.key];
  if(direction){
   e.preventDefault();
   controls[(i+direction+controls.length)%controls.length].focus();
  }else if(e.key==="Enter"||e.key===" "){
   e.preventDefault();
   show(e.target);
  }
 });
 show(controls.find(control=>control.dataset.segment===segments.find(s=>s.segment!=="MISS")?.segment)||controls[0]);
 if(segments[0]?.segment==="MISS")show(miss);
}
window.PrettyCharts={line,bars,heatmap};
})();
