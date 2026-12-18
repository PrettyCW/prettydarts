"use strict";
(()=>{
const root=document.getElementById("stats-hub"),base=root.dataset.base,account=root.dataset.account;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=v=>v==null?"—":typeof v==="number"?v.toLocaleString(undefined,{maximumFractionDigits:2}):esc(v);
const categories=[["all","All"],["x01","X01"],["count_up","Count Up"],["cricket","Cricket"],["cutthroat","Cutthroat"],["clock","Around the Clock"],["practice","Practice"]];
const equipment=[["all","All darts"],["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Unspecified"]];
const label=(items,k)=>items.find(x=>x[0]===k)?.[1]||k;
const qs=new URLSearchParams(location.search);
let prefs={};try{prefs=JSON.parse(localStorage.getItem("prettydarts-stats-"+account))||{}}catch(_){}
let tab=["overview","graphs","history"].includes(qs.get("tab"))?qs.get("tab"):"overview",game=categories.some(x=>x[0]===qs.get("game"))?qs.get("game"):"all",period=[10,20,50,"career"].includes(prefs.period)?prefs.period:10,dartType=equipment.some(x=>x[0]===qs.get("dart_type"))?qs.get("dart_type"):equipment.some(x=>x[0]===prefs.dartType)?prefs.dartType:"all",drill=qs.get("drill")||"P02",attempt=Number(qs.get("attempt"))||null,detail=qs.get("id")?{id:Number(qs.get("id")),kind:qs.get("kind")==="practice"?"practice":"match"}:null,rounds=10,ring="any",seq=0,x01Filters=null,catalogPromise=null,chartGroup="averages";
const x01Period=()=>x01Filters?(x01Filters.period==="lifetime"?"career":x01Filters.period==="last"?Number(x01Filters.n):null):period;
function rememberX01(filters){
 x01Filters={...filters};dartType=filters.dart_type||dartType;save();
 root.querySelectorAll('[data-group="period"]').forEach(b=>{
   const selected=String(x01Period())===b.dataset.value;
   b.classList.toggle("selected",selected);b.setAttribute("aria-pressed",String(selected));
 });
}
const x01Selection=()=>({period,n:period==="career"?50:period,dartType,filters:x01Filters,onFilters:rememberX01,chartGroup,onChartGroup:g=>{chartGroup=g},openGraphs:g=>{chartGroup=g;tab="graphs";render()}});
function catalogOnce(){if(!catalogPromise)catalogPromise=get("/api/practice/catalog").catch(e=>{catalogPromise=null;throw e});return catalogPromise}
const panel=(title,body)=>'<section class="panel setup"><h2>'+esc(title)+'</h2>'+body+'</section>';
const buttons=(group,items,current)=>'<div class="quick-choices" role="group" aria-label="'+esc(group)+'">'+items.map(([v,l])=>'<button type="button" data-group="'+group+'" data-value="'+esc(v)+'" aria-pressed="'+(v===current)+'" class="'+(v===current?"selected":"")+'">'+esc(l)+'</button>').join("")+'</div>';
const tiles=values=>'<div class="stat-grid">'+values.map(([k,v])=>'<div class="panel stat-tile"><div class="eyebrow">'+esc(k)+'</div><div class="stat-value">'+fmt(v)+'</div></div>').join("")+'</div>';
const zone=root.dataset.timezone==="UTC"?Intl.DateTimeFormat().resolvedOptions().timeZone:root.dataset.timezone;
const date=t=>new Intl.DateTimeFormat(undefined,{timeZone:zone,dateStyle:"medium",timeStyle:"short"}).format(new Date(t*1000));
const more=body=>'<details class="panel setup advanced more-stats"><summary>More stats</summary>'+body+'</details>';
const nothing=(title,href)=>panel(title,'<p class="muted">No finished games yet. Play one and your stats show up here.</p><p><a class="btn-primary" href="'+esc(base+href)+'">Play</a></p>');
const boardSlot='<section class="panel setup" data-board><h2>Dartboard · career</h2><div id="hub-board"></div></section>';
const rows=items=>items.length?items.map(m=>window.PrettyRow(m,date,k=>label(equipment,k),'data-view="'+m.id+'" data-kind="'+m.kind+'"')).join(""):'<p class="muted">No recorded sessions yet.</p>';
function save(){try{localStorage.setItem("prettydarts-stats-"+account,JSON.stringify({period,dartType}))}catch(_){}}
async function get(path,params={}){const r=await fetch(base+path+"?"+new URLSearchParams(params));const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request rejected");return d}
function compare(title,values,report,compact=false){const cols=["current","previous","lifetime"];const metrics=values.filter(([_,k])=>cols.some(c=>report[c]?.[k]!=null));const heading=compact?"Practice period comparison":"Period comparison";return (compact?"":panel(title,tiles(metrics.slice(0,4).map(([name,k])=>[name,(period==="career"?report.lifetime:report.current)[k]])))+'<details class="advanced"><summary>'+heading+'</summary><div class="table-scroll"><table><thead><tr><th>Metric</th><th>Recent window</th><th>Previous window</th><th>Career</th></tr></thead><tbody>'+metrics.map(([name,k])=>'<tr><td>'+esc(name)+'</td>'+cols.map(c=>'<td>'+fmt(report[c]?.[k])+'</td>').join("")+'</tr>').join("")+'</tbody></table></div></details>')}
const practiceMetrics={average:"3-dart average",target_pct:"Target hit %",success_pct:"Checkout success %",mean_score:"Average Bob’s score",darts_per_session:"Darts per completed session"};
const configLabel=c=>c==null?"No configuration":Object.entries(c).map(([k,v])=>k.replaceAll("_"," ")+": "+(Array.isArray(v)?v.join(", "):v)).join(" · ")||"Standard";

let goalContext=null;
function goalPanel(d){
 const p=d.progress;if(!p||!d.config)return "";
 const selected=period==="career"?d.lifetime:d.current,metric=p.metric;
 const current=selected[metric],n=selected[p.sample_key];
 const name=practiceMetrics[metric],pct=metric==="target_pct"||metric==="success_pct";
 const key="prettydarts-goal-"+JSON.stringify([account,d.drill,d.version,d.config,d.dart_type,period,metric]);
 goalContext={key,current,n,direction:p.direction,pct};
 let target=null;try{const raw=localStorage.getItem(key);if(raw!==null&&Number.isFinite(Number(raw)))target=Number(raw)}catch(_){}
 const reached=target!==null&&current!=null&&n>0&&(p.direction==="min"?current<=target:current>=target);
 const status=target===null?"No goal set.":current==null||!n?"Not enough recorded data.":reached?"Goal reached.":"Goal in progress.";
 const sampleNames={darts:"darts",target_throws:"known target throws",attempts:"completed checkout attempts",sessions:"completed sessions"};
 const sample=sampleNames[p.sample_key];
 return panel("Personal practice goal",'<p class="muted">Your goal is saved on this device.</p>'+
 '<p>'+esc(name)+': '+fmt(current)+(period==="career"?'':' · before that '+fmt(p.previous))+'</p>'+
 '<form id="practice-goal"><label>Goal · '+(p.direction==="min"?"at most ":"at least ")+esc(name)+'<input name="target" type="number" step="0.01" '+(pct?'min="0" max="100"':metric==="mean_score"?'min="-100000" max="100000"':metric==="average"?'min="0" max="180"':'min="1" max="1000000"')+' required value="'+esc(target??"")+'"></label><div class="actions"><button class="btn-primary">Save goal</button><button type="button" data-goal-clear>Clear goal</button></div></form><p id="practice-goal-status" role="status">'+esc(status)+'</p>');
}
function updateGoal(target){
 const c=goalContext,el=root.querySelector("#practice-goal-status");if(!c||!el)return;
 try{if(target===null)localStorage.removeItem(c.key);else localStorage.setItem(c.key,String(target))}
 catch(_){el.textContent="Goal storage unavailable in this browser.";return}
 el.textContent=target===null?"No goal set.":c.current==null||!c.n?"Not enough recorded data.":(c.direction==="min"?c.current<=target:c.current>=target)?"Goal reached.":"Goal in progress.";
}
function practiceReport(d,chooser=""){
 const selected=period==="career"?d.lifetime:d.current,metric=practiceMetrics[d.metric]||"Performance",best=d.lifetime.best_session;
 const choices=d.configurations||[];
 const top=chooser+panel(d.name+" · Practice",tiles([["Completed sessions",selected.sessions],[metric,d.metric?selected[d.metric]:null],["Best ever · "+(d.record_label||"Result"),d.lifetime.best]]));
 let extra=panel("About these numbers",'<p class="muted">'+esc(configLabel(d.config))+' · '+esc(label(equipment,d.dart_type))+'</p>'+
   '<p class="muted">'+selected.exact_darts+' of '+selected.darts+' darts recorded one by one · '+selected.target_throws+' throws with a known target · '+selected.attempts+' checkout attempts.</p>'+
   (best?'<div class="match-row"><div>Personal best · '+esc(date(best.played_at))+' · '+esc(label(equipment,best.dart_type))+'</div><button data-view="'+best.id+'" data-kind="practice">View</button></div>':"")+
   (choices.length>1?'<details class="advanced"><summary>Drill configurations</summary>'+choices.map(c=>'<div class="match-row"><div>'+esc(configLabel(c.config))+' · '+c.sessions+' sessions</div><button type="button" data-group="configuration" data-value="'+c.attempt+'" '+(c.attempt===d.selected_attempt?'disabled':'')+'>Select</button></div>').join("")+(d.more_configurations?'<p class="muted">Showing your latest 100 setups. Older sessions are in History.</p>':"")+'</details>':""));
 const recentTable=items=>'<div class="table-scroll"><table><thead><tr><th>Date</th><th>Result</th><th>'+esc(metric)+'</th><th>Recorded darts</th><th></th></tr></thead><tbody>'+items.map(x=>'<tr><td>'+esc(date(x.played_at))+' · '+esc(label(equipment,x.dart_type))+'</td><td>'+fmt(x.record_value)+'</td><td>'+fmt(d.metric==="mean_score"?x.metrics.score:d.metric==="darts_per_session"?x.metrics.throws:x.metrics[d.metric])+'</td><td>'+x.metrics.exact_darts+' / '+x.metrics.throws+'</td><td><button data-view="'+x.id+'" data-kind="practice">View</button></td></tr>').join("")+'</tbody></table></div>';
 const records=[...d.recent].reverse();
 const recent=panel("Recent practice results",records.length?recentTable(records.slice(0,10))+(records.length>10?'<details class="advanced"><summary>More recent results ('+(records.length-10)+')</summary>'+recentTable(records.slice(10))+'</details>':""):'<p class="muted">No completed comparable sessions yet.</p>');
 const chart=panel("Practice progression",'<p class="muted">Your last '+d.trend.length+' sessions, with a running average.</p><div id="practice-trend" class="analytics-chart"></div>');
 extra+=compare("Practice period comparison",[["Sessions","sessions"],[metric,d.metric||"average"],["Darts","darts"],["Exact individual darts","exact_darts"],["Points","points"],["Target hit %","target_pct"],["Known target throws","target_throws"],["Target hits","hits"],["Checkout success %","success_pct"],["Successful attempts","successes"],["Attempts","attempts"],["Darts per successful finish","darts_per_finish"]],d,true);
 return {top,trend:chart+recent+goalPanel(d),extra:more(extra)};
}
function drawPractice(out,d){
 const node=out.querySelector("#practice-trend");if(!node)return;
 const metric=practiceMetrics[d.metric]||"Practice performance",pct=d.metric==="target_pct"||d.metric==="success_pct";
 window.PrettyCharts.line(node,d.trend,[["individual","Session"],["rolling","Rolling "+(d.window||20)]],{title:metric,unit:"practice",timezone:zone,suffix:pct?"%":"",ceiling:pct?100:null,coverage:[["sessions","Rolling sessions"],["darts","Rolling darts"],["exact_darts","Recorded individual darts"],["target_throws","Known target throws"],["attempts","Checkout attempts"]]});
}
function modeReport(d){
 const c=period==="career"?d.lifetime:d.current,clock=d.game==="clock";
 const metrics=[["Sessions","matches"],...(d.game==="count_up"?[["3-dart average","average"],["Best score","best_score"],["Points","points"]]:d.game==="clock"?[["Target hit %","target_pct"],["Fewest darts","best_clock_darts"]]:[["Marks per dart","marks_per_dart"],["Raw marks per dart","raw_marks_per_dart"],["Marks / 3 darts","marks_per_round"],["Raw marks / 3 darts","raw_marks_per_round"],[d.game==="cutthroat"?"Points (lower wins)":"Points","points"]]),["Darts","darts"],["Turns","visits"],["Exact individual darts","exact_darts"],["Competitive wins","wins"],["Win %","win_pct"],["Draws","draws"],["Losses","losses"]];
 const cols=["current","previous","lifetime"];
 const table='<div class="table-scroll"><table><thead><tr><th>Metric</th><th>Recent</th><th>Previous</th><th>Career</th></tr></thead><tbody>'+metrics.map(([name,k])=>'<tr><td>'+esc(name)+'</td>'+cols.map(x=>'<td>'+fmt(d[x]?.[k])+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
 return {top:panel(label(categories,d.game),tiles(clock?[["Games",c.matches],["Target hit %",c.target_pct],["Fewest darts",c.best_clock_darts],["Win %",c.win_pct]]:[["Games",c.matches],["Marks per dart",c.marks_per_dart],["Marks / 3 darts",c.marks_per_round],[d.game==="cutthroat"?"Points (lower wins)":"Points",c.points],["Win %",c.win_pct]])),
   trend:panel(clock?"Target hit % by game":"Marks / 3 darts by game",d.trend.length?'<div id="mode-trend" class="analytics-chart"></div>':'<p class="muted">No finished games yet.</p>'),
   extra:more(table)};
}
async function countUp(out,current){
 const d=await get("/api/count-up",{dart_type:dartType});if(current!==seq)return;
 const all=d.games,shown=period==="career"?all:all.slice(-period);
 const darts=shown.reduce((n,g)=>n+g.darts,0),points=shown.reduce((n,g)=>n+g.score,0);
 const full=all.filter(g=>g.rounds===10);
 let running=[];
 const trend=all.map(g=>{running.push(g);running=running.slice(-10);const n=running.reduce((a,x)=>a+x.darts,0);return {id:g.id,played_at:g.played_at,individual:g.darts?Math.round(g.score*300/g.darts)/100:null,rolling:n?Math.round(running.reduce((a,x)=>a+x.score,0)*300/n)/100:null}}).slice(-50);
 out.innerHTML=panel("Count Up",all.length?tiles([["Games",shown.length],["3-dart average",darts?points*3/darts:null],["Best 10-round score",full.length?Math.max(...full.map(g=>g.score)):null],["Last score",all[all.length-1].score]]):'<p class="muted">No finished Count Up games yet.</p><p><a class="btn-link" href="'+esc(base)+'/games?game=count_up">Play Count Up</a></p>')+
  (all.length?panel("Dartboard · career",'<div id="hub-board"></div>')+panel("3-dart average by game",'<div id="count-up-trend" class="analytics-chart"></div>')+panel("Recent games",rows([...all].reverse().slice(0,10).map(g=>({kind:g.kind,id:g.id,name:"Count Up",played_at:g.played_at,status:"completed",dart_type:g.dart_type,points:g.score,record_value:g.score})))+'<button type="button" data-group="view" data-value="history">All history</button>'):"");
 if(!all.length)return;
 window.PrettyCharts.line(out.querySelector("#count-up-trend"),trend,[["individual","Game"],["rolling","Last 10 games"]],{title:"3-dart average",unit:"game",timezone:zone});
 const b=await get("/api/board",{category:"count_up",dart_type:dartType});if(current!==seq)return;
 window.PrettyCharts.heatmap(out.querySelector("#hub-board"),b.segments,b.darts);window.PrettyCollapse(out.querySelector("#hub-board"));
}
async function drawBoard(out,current){
 const el=out.querySelector("#hub-board");if(!el)return;
 const d=await get("/api/board",{category:game,dart_type:dartType});if(current!==seq)return;
 window.PrettyCharts.heatmap(el,d.segments,d.darts);window.PrettyCollapse(el);
}
async function render(){
 if(tab==="graphs"&&game==="all")game="x01";
 const current=++seq;goalContext=null;save();
 root.innerHTML=(tab!=="overview"?'<button type="button" class="btn-link" data-group="view" data-value="overview">← Back to stats</button>':"")+buttons("game",categories,game)+(tab!=="history"&&game!=="all"?buttons("period",[[10,"Last 10"],[20,"Last 20"],[50,"Last 50"],["career","Career"]],game==="x01"?x01Period():period):"")+((game==="x01"&&tab!=="history")?"":'<details class="panel setup advanced hub-filters"><summary>Filters · '+esc(label(equipment,dartType))+'</summary>'+buttons("equipment",equipment,dartType)+(game==="clock"?'<label>Required ring<select id="hub-ring">'+[["any","Any"],["S","Single"],["D","Double"],["T","Triple"]].map(([v,l])=>'<option value="'+v+'" '+(v===ring?"selected":"")+'>'+l+'</option>').join("")+'</select></label><button type="button" data-apply>Apply</button>':"")+'</details>')+'<div id="hub-content" aria-live="polite"><p>Loading…</p></div>'+(tab==="overview"?'<div class="quick-choices">'+(game==="x01"?'<button type="button" data-group="view" data-value="graphs">Graphs</button>':"")+'<button type="button" data-group="view" data-value="history">Full history</button></div>':"");
 const out=root.querySelector("#hub-content");out.dataset.base=base;out.dataset.csrf=root.dataset.csrf;out.dataset.timezone=root.dataset.timezone;
 if(tab==="history"){window.PrettyHistory(out,{category:game,dartType,...(detail||{})});detail=null;return}
 if(game==="count_up"&&tab!=="history"){try{await countUp(out,current)}catch(e){if(current===seq)out.textContent=e.message}return}
 if(tab==="graphs"){
    if(game==="all"||game==="x01"){const a=await get("/api/activity",{category:"x01",dart_type:dartType,limit:1});if(current!==seq)return;window.PrettyX01(out,{...x01Selection(),latest:a.latest_x01,graphOnly:true});return}
    if(game!=="practice"){out.innerHTML=panel("Performance graphs",'<p>This mode has statistics in Overview and saved results in History. Detailed trend graphs are not included for this mode.</p><button type="button" data-group="view" data-value="overview">View statistics</button>');return}
 }
 try{
    const n=period==="career"?50:period;
    const activity=await get("/api/activity",{category:game,dart_type:dartType,limit:10});if(current!==seq)return;
    if(game==="x01"&&!activity.completed_matches.x01){out.innerHTML=nothing("X01","/play")+(activity.items.length?panel("Recent games",rows(activity.items)):"");return}
    if(game==="x01"){window.PrettyX01(out,{...x01Selection(),latest:activity.latest_x01,recent:panel("Recent games",rows(activity.items))});return}
    let h="",practiceData=null,report=null;
    if(game==="all"){
      const m=activity.completed_matches,p=activity.completed_practice;
      h=panel("Career activity",tiles([["Completed matches",Object.values(m).reduce((a,b)=>a+b,0)],["Practice sessions",Object.values(p).reduce((a,b)=>a+b,0)]])+'<p class="muted">Pick a game to see its stats.</p>')+panel("Your games",categories.filter(([k])=>k!=="all").map(([k,l])=>'<div class="match-row"><div><strong>'+esc(l)+'</strong><div class="muted">'+(k==="practice"?Object.values(p).reduce((a,b)=>a+b,0):(m[k]||0)+(k==="count_up"?(p.P02||0):0))+' completed sessions</div></div><button data-group="game" data-value="'+k+'">Stats</button></div>').join(""));
    }else if(game==="practice"){
      const catalog=await catalogOnce();if(current!==seq)return;
      const completed=activity.completed_practice;
      const choices=catalog.drills.filter(d=>completed[d.id]||d.id===drill);
      const chooser=panel("Choose a drill",buttons("drill",choices.map(d=>[d.id,d.name+" ("+(completed[d.id]||0)+")"]),drill)+'<details class="advanced"><summary>All drills</summary>'+buttons("drill",catalog.drills.filter(d=>!choices.includes(d)).map(d=>[d.id,d.name]),drill)+'</details>');
      const d=await get("/api/practice-stats",{drill,dart_type:dartType,n,career:period==="career",...(attempt?{attempt}:{})});if(current!==seq)return;if(!d.lifetime.sessions){out.innerHTML=chooser+nothing(d.name,"/practice");return}
      practiceData=d;report=practiceReport(d,chooser);
    }else{
      const d=await get("/api/game-stats",{game,dart_type:dartType,n,rounds,ring});if(current!==seq)return;
      if(!d.lifetime.matches){out.innerHTML=nothing(label(categories,game),"/games?game="+game)+(activity.items.length?panel("Recent games",rows(activity.items)):"");return}
      report=modeReport(d);report.points=d.trend;
    }
    const recent=panel("Recent games",rows(activity.items)+'<button type="button" data-group="view" data-value="history">All history</button>');
    if(game==="all")out.innerHTML=recent+boardSlot+h+'<div class="quick-choices"><a class="btn-link" href="'+esc(base)+'/more?tab=players">Find players</a><a class="btn-link" href="'+esc(base)+'/more?tab=linked">Invitations and linked matches</a></div>';
    else out.innerHTML=report.top+boardSlot+report.trend+(game==="practice"?"":recent)+report.extra;
    if(practiceData)drawPractice(out,practiceData);
    const node=out.querySelector("#mode-trend");if(node)window.PrettyCharts.line(node,report.points,[["individual","Game"],["rolling","Last 10 games"]],{title:game==="clock"?"Target hit %":"Marks / 3 darts",unit:"game",timezone:zone});
    await drawBoard(out,current);
 }catch(e){if(current===seq)out.textContent=e.message}
}
root.addEventListener("submit",e=>{if(e.target.id!=="practice-goal")return;e.preventDefault();const value=Number(new FormData(e.target).get("target"));if(Number.isFinite(value)&&e.target.checkValidity())updateGoal(value)});
root.addEventListener("click",e=>{
 const b=e.target.closest("button");if(!b)return;
 if(b.hasAttribute("data-goal-clear")){const input=root.querySelector("#practice-goal input");if(input)input.value="";updateGoal(null);return}
 if(b.hasAttribute("data-view")){detail={id:Number(b.dataset.view),kind:b.dataset.kind};tab="history";render();return}
 if(b.hasAttribute("data-apply")){rounds=Math.min(99,Math.max(1,Number(root.querySelector("#hub-rounds")?.value)||10));ring=root.querySelector("#hub-ring")?.value||"any";render();return}
 const group=b.dataset.group,value=b.dataset.value;if(!group)return;
 if(group==="view")tab=value;else if(group==="game"){game=value;attempt=null}else if(group==="period"){period=value==="career"?"career":Number(value);if(game==="x01"&&x01Filters){x01Filters={...x01Filters,period:period==="career"?"lifetime":"last",n:period==="career"?50:period}}}else if(group==="equipment"){dartType=value;attempt=null;if(x01Filters)x01Filters={...x01Filters,dart_type:value}}else if(group==="drill"){drill=value;attempt=null}else if(group==="configuration"){attempt=Number(value)}
 detail=null;render();
});
render();
})();
