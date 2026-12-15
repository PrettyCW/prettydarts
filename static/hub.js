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
let tab=["overview","graphs","history"].includes(qs.get("tab"))?qs.get("tab"):"overview",game=categories.some(x=>x[0]===qs.get("game"))?qs.get("game"):"all",period=[10,20,50,"career"].includes(prefs.period)?prefs.period:10,dartType=equipment.some(x=>x[0]===prefs.dartType)?prefs.dartType:"all",drill=qs.get("drill")||"P02",attempt=Number(qs.get("attempt"))||null,detail=qs.get("id")?{id:Number(qs.get("id")),kind:qs.get("kind")==="practice"?"practice":"match"}:null,rounds=10,ring="any",seq=0;
const panel=(title,body)=>'<section class="panel setup"><h2>'+esc(title)+'</h2>'+body+'</section>';
const buttons=(group,items,current)=>'<div class="quick-choices" role="group" aria-label="'+esc(group)+'">'+items.map(([v,l])=>'<button type="button" data-group="'+group+'" data-value="'+esc(v)+'" aria-pressed="'+(v===current)+'" class="'+(v===current?"selected":"")+'">'+esc(l)+'</button>').join("")+'</div>';
const tiles=values=>'<div class="stat-grid">'+values.map(([k,v])=>'<div class="panel stat-tile"><div class="eyebrow">'+esc(k)+'</div><div class="stat-value">'+fmt(v)+'</div></div>').join("")+'</div>';
const date=t=>new Intl.DateTimeFormat(undefined,{timeZone:root.dataset.timezone,dateStyle:"medium",timeStyle:"short"}).format(new Date(t*1000));
const rows=items=>items.length?items.map(m=>'<div class="match-row activity-row"><div><strong>'+esc(m.name)+'</strong><div class="muted">'+esc((m.kind==="practice"?"Practice":"Match")+" · "+m.status+" · "+label(equipment,m.dart_type)+" · "+date(m.played_at))+'</div>'+(m.kind==="practice"?'<div>'+esc(m.record_label)+': '+fmt(m.record_value)+'</div>':m.points!=null?'<div>'+fmt(m.points)+' points</div>':"")+'</div><button type="button" data-view="'+m.id+'" data-kind="'+m.kind+'">View</button></div>').join(""):'<p class="muted">No recorded sessions yet.</p>';
function save(){try{localStorage.setItem("prettydarts-stats-"+account,JSON.stringify({period,dartType}))}catch(_){}}
async function get(path,params={}){const r=await fetch(base+path+"?"+new URLSearchParams(params));const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request rejected");return d}
function compare(title,values,report){const cols=["current","previous","lifetime"];const metrics=values.filter(([_,k])=>cols.some(c=>report[c]?.[k]!=null));return panel(title,tiles(metrics.slice(0,4).map(([name,k])=>[name,(period==="career"?report.lifetime:report.current)[k]]))+'<details class="advanced"><summary>Period comparison</summary><div class="table-scroll"><table><thead><tr><th>Metric</th><th>Selected</th><th>Previous</th><th>Career</th></tr></thead><tbody>'+metrics.map(([name,k])=>'<tr><td>'+esc(name)+'</td>'+cols.map(c=>'<td>'+fmt(report[c]?.[k])+'</td>').join("")+'</tr>').join("")+'</tbody></table></div></details>')}
function practiceReport(d){return compare(d.name+" · Practice",[["Sessions","sessions"],["3-dart average","average"],["Average score","mean_score"],[d.record_label||"Personal best","best"],["Darts","darts"],["Points","points"],["Target hit %","target_pct"],["Success %","success_pct"],["Known target darts","target_throws"],["Attempts","attempts"]],d)+'<p class="muted">Same drill configuration and rule version'+(d.config&&Object.keys(d.config).length?" · "+esc(JSON.stringify(d.config)):"")+'. Practice results are separate from matches.</p>'}
function modeReport(d){return compare(label(categories,d.game)+" · Matches",[["Sessions","matches"],...(d.game==="count_up"?[["3-dart average","average"],["Best score","best_score"],["Points","points"]]:d.game==="clock"?[["Target hit %","target_pct"],["Fewest darts","best_clock_darts"]]:[["Marks / 3 darts","marks_per_round"],["Raw marks / 3 darts","raw_marks_per_round"],["Points","points"]]),["Darts","darts"],["Visits","visits"],["Exact individual darts","exact_darts"],["Competitive wins","wins"],["Win %","win_pct"],["Draws","draws"],["Losses","losses"]],d)}
async function render(){
 const current=++seq;save();
 root.innerHTML=buttons("view",[["overview","Overview"],["graphs","Graphs"],["history","History"]],tab)+buttons("game",categories,game)+(tab!=="history"&&game!=="all"?buttons("period",[[10,"Last 10"],[20,"Last 20"],[50,"Last 50"],["career","Career"]],period):"")+'<details class="panel setup advanced hub-filters"><summary>Filters · '+esc(label(equipment,dartType))+'</summary>'+buttons("equipment",equipment,dartType)+(game==="count_up"?'<label>Match rounds<input id="hub-rounds" type="number" min="1" max="99" value="'+rounds+'"></label><button type="button" data-apply>Apply</button>':game==="clock"?'<label>Required ring<select id="hub-ring">'+[["any","Any"],["S","Single"],["D","Double"],["T","Triple"]].map(([v,l])=>'<option value="'+v+'" '+(v===ring?"selected":"")+'>'+l+'</option>').join("")+'</select></label><button type="button" data-apply>Apply</button>':"")+'</details><div id="hub-content" aria-live="polite"><p>Loading…</p></div>';
 const out=root.querySelector("#hub-content");out.dataset.base=base;out.dataset.csrf=root.dataset.csrf;out.dataset.timezone=root.dataset.timezone;
 if(tab==="history"){window.PrettyHistory(out,{category:game,dartType,...(detail||{})});detail=null;return}
 if(tab==="graphs"){
    if(game==="all"||game==="x01"){window.PrettyX01(out,{period,n:period==="career"?50:period,dartType,graphOnly:true});return}
    out.innerHTML=panel("Performance graphs",'<p>Detailed graphs for this mode are part of the analytics update. Your saved results and current statistics are already available in Overview and History.</p>');return
 }
 try{
    const n=period==="career"?50:period;
    if(game==="x01"){window.PrettyX01(out,{period,n,dartType});return}
    const activity=await get("/api/activity",{category:game,dart_type:dartType,limit:10});if(current!==seq)return;
    let h="";
    if(game==="all"){
      const m=activity.completed_matches,p=activity.completed_practice;
      h=panel("Career activity",tiles([["Completed matches",Object.values(m).reduce((a,b)=>a+b,0)],["Practice sessions",Object.values(p).reduce((a,b)=>a+b,0)]])+'<p class="muted">Choose a game for its performance statistics. Unlike scoring systems are never averaged together.</p>')+panel("Your games",categories.filter(([k])=>k!=="all").map(([k,l])=>'<div class="match-row"><div><strong>'+esc(l)+'</strong><div class="muted">'+(k==="practice"?Object.values(p).reduce((a,b)=>a+b,0):(m[k]||0)+(k==="count_up"?(p.P02||0):0))+' completed sessions</div></div><button data-group="game" data-value="'+k+'">Stats</button></div>').join(""));
    }else if(game==="practice"){
      const catalog=await get("/api/practice/catalog");if(current!==seq)return;
      const completed=activity.completed_practice;
      const choices=catalog.drills.filter(d=>completed[d.id]||d.id===drill);
      h=panel("Choose a drill",buttons("drill",choices.map(d=>[d.id,d.name+" ("+(completed[d.id]||0)+")"]),drill)+'<details class="advanced"><summary>All drills</summary>'+buttons("drill",catalog.drills.filter(d=>!choices.includes(d)).map(d=>[d.id,d.name]),drill)+'</details>');
      const d=await get("/api/practice-stats",{drill,dart_type:dartType,n,...(attempt?{attempt}:{})});if(current!==seq)return;h+=practiceReport(d);
    }else{
      const d=await get("/api/game-stats",{game,dart_type:dartType,n,rounds,ring});if(current!==seq)return;
      h=modeReport(d);
      if(game==="count_up"){
        const p=await get("/api/practice-stats",{drill:"P02",dart_type:dartType,n});if(current!==seq)return;h+=practiceReport(p);
      }
    }
    const recent=panel("Recent activity",rows(activity.items)+'<button data-group="view" data-value="history">All history</button>');out.innerHTML=game==="all"?recent+h:h+recent;
 }catch(e){if(current===seq)out.textContent=e.message}
}
root.addEventListener("click",e=>{
 const b=e.target.closest("button");if(!b)return;
 if(b.hasAttribute("data-view")){detail={id:Number(b.dataset.view),kind:b.dataset.kind};tab="history";render();return}
 if(b.hasAttribute("data-apply")){rounds=Math.min(99,Math.max(1,Number(root.querySelector("#hub-rounds")?.value)||10));ring=root.querySelector("#hub-ring")?.value||"any";render();return}
 const group=b.dataset.group,value=b.dataset.value;if(!group)return;
 if(group==="view")tab=value;else if(group==="game"){game=value;attempt=null}else if(group==="period")period=value==="career"?"career":Number(value);else if(group==="equipment")dartType=value;else if(group==="drill"){drill=value;attempt=null}
 detail=null;render();
});
render();
})();
