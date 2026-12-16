"use strict";
(()=>{
const dartLabel=v=>({bar:"Bar Darts",metal:"Metal Darts",unspecified:"Unspecified"})[v]||"Unspecified";

window.PrettyX01=function(root,selection={}){
const base=root.dataset.base;const byId=id=>root.querySelector("#"+id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=(v,s="")=>v==null?"—":(typeof v==="number"?v.toLocaleString(undefined,{maximumFractionDigits:2}):esc(v))+s;
const opts=(items,v)=>items.map(([k,l])=>'<option value="'+esc(k)+'" '+(String(k)===String(v)?"selected":"")+'>'+esc(l)+'</option>').join("");
const select=(n,l,items,v)=>'<label>'+l+'<select name="'+n+'">'+opts(items,v)+'</select></label>';
const input=(n,l,type,v)=>'<label>'+l+'<input name="'+n+'" type="'+type+'" value="'+esc(v)+'"></label>';
let filters={start:501,in_rule:"straight",out_rule:"double",...(selection.latest||{}),period:selection.period==="career"?"lifetime":"last",unit:"match",n:selection.n||10,source:"all",dart_type:selection.dartType||"all",opponent:"",after:"",before:"",...(selection.filters||{})},seq=0;
const equipmentChoices=[["all","All darts"],["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Unspecified"]];
const starts=[...new Set([301,501,701,Number(filters.start)])].sort((a,b)=>a-b);
root.innerHTML='<div class="quick-choices" role="group" aria-label="Starting score">'+starts.map(v=>'<button type="button" data-x01-start="'+v+'" aria-pressed="'+(Number(filters.start)===v)+'" class="'+(Number(filters.start)===v?"selected":"")+'">'+v+'</button>').join("")+'</div><details class="panel setup advanced"><summary>Advanced X01 filters</summary><div class="quick-choices x01-equipment" role="group" aria-label="Dart type">'+equipmentChoices.map(([v,l])=>'<button type="button" data-x01-equipment="'+v+'" aria-pressed="'+(filters.dart_type===v)+'" class="'+(filters.dart_type===v?"selected":"")+'">'+l+'</button>').join("")+'</div><form id="stats-filter"><div class="form-grid">'+input("start","Starting score","number",501)+select("in_rule","In",[["straight","Straight"],["double","Double"]],"straight")+select("out_rule","Out",[["double","Double"],["straight","Straight"],["master","Master"]],"double")+select("source","Source",[["all","All (summaries separate)"],["live","Live"],["manual_detail","Manual detailed"],["manual_summary","Summary only"]],"all")+select("dart_type","Dart type",[["all","All darts"],["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Unspecified"]],"all")+select("period","Period",[["last","Rolling"],["lifetime","Lifetime"],["week","This week"],["month","This month"],["year","This year"],["custom","Custom dates"]],"last")+select("unit","Unit",[["match","Matches"],["leg","Legs"]],"match")+select("n","Rolling size",[5,10,20,50,100,250].map(n=>[n,"Last "+n]),20)+input("opponent","Opponent (exact guest name)","text","")+input("after","From (account timezone)","date","")+input("before","Through (account timezone)","date","")+'</div><button class="btn-primary">Apply filters</button></form></details><div id="stats-result" aria-live="polite"></div>';
const out=byId("stats-result");
for(const [k,v] of Object.entries(filters)){const el=byId("stats-filter").elements.namedItem(k);if(el)el.value=v;}
function tiles(values){return '<div class="stat-grid">'+values.map(([label,v,note])=>'<div class="panel stat-tile"><div class="eyebrow">'+esc(label)+'</div><div class="stat-value">'+fmt(v)+'</div><div class="muted">'+esc(note||"")+'</div></div>').join("")+'</div>'}
function table(headers,rows){return '<div class="table-scroll"><table><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+esc(x)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>'}
function panel(name,html){return '<section class="panel setup"><h2>'+esc(name)+'</h2>'+html+'</section>'}
function detailPanel(name,html){return '<details class="panel setup advanced stats-detail"><summary>'+esc(name)+'</summary>'+html+'</details>'}
function graph(trend){if(!trend.some(t=>t.average!==null||t.rolling!==null))return '<p class="muted">No scored records yet.</p>';const w=680,h=200,values=trend.flatMap(t=>[t.average,t.rolling]).filter(x=>x!==null),max=Math.max(1,...values)*1.08;const x=i=>30+i*(w-50)/Math.max(1,trend.length-1),y=v=>h-22-v*(h-40)/max;let g='<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="Individual and rolling three-dart averages" class="trend-chart">';for(let i=0;i<=4;i++){const yy=y(max*i/4);g+='<line x1="30" x2="'+(w-20)+'" y1="'+yy+'" y2="'+yy+'" stroke="#312b36"/><text x="0" y="'+(yy+4)+'" fill="#bdb6c3" font-size="10">'+Math.round(max*i/4)+'</text>'}for(const [field,color] of [["average","#8e8795"],["rolling","#f3b4c6"]]){let prev=null;trend.forEach((t,i)=>{if(t[field]===null){prev=null;return}const p=[x(i),y(t[field])];if(prev)g+='<line x1="'+prev[0]+'" y1="'+prev[1]+'" x2="'+p[0]+'" y2="'+p[1]+'" stroke="'+color+'" stroke-width="2"/>';g+='<circle cx="'+p[0]+'" cy="'+p[1]+'" r="2.5" fill="'+color+'"/>';prev=p})}return g+'</svg><p class="muted">Silver: individual average · Pink: rolling average</p>'}

let chartGroup=groupsPlaceholder();function groupsPlaceholder(){return ["averages","scoring","finishing","dartboard","equipment","improvement"].includes(selection.chartGroup)?selection.chartGroup:"averages"}
const groups=[["averages","Averages"],["scoring","Scoring"],["finishing","Finishing"],["dartboard","Dartboard"],["equipment","Equipment"],["improvement","Improvement"]];
function renderEquipment(d){
 const sample=d.unit==="leg"?"legs":"matches";
 const selected=d.period==="last"?"Up to "+d.window+" "+sample+" per type":
  d.period==="lifetime"?"Career totals":"Same date range for both types";
 const [bar,metal]=[d.equipment.bar,d.equipment.metal];
 const quantity=(n,label)=>fmt(n)+" "+label+(n===1?"":"s");
 const signed=v=>v==null?"—":(v>0?"+":"")+fmt(v);
 const rows=[
  ["Selected "+sample, e=>fmt(e.records)],
  ["3-dart average",e=>fmt(e.average)+" · "+quantity(e.known_darts,"known dart")],
  ["Checkout % (declared)",e=>fmt(e.checkout_pct,"%")+" · "+quantity(e.checkout_attempts,"attempt")],
  ["Checkout turn %",e=>fmt(e.checkout_visit_pct,"%")+" · "+quantity(e.checkout_eligible_visits,"eligible turn")],
  ["Turn score spread",e=>fmt(e.consistency)+" · "+quantity(e.consistency_visits,"three-dart turn")],
  ["Previous 3-dart average",e=>fmt(e.previous_average)+" · "+quantity(e.previous_known_darts,"known dart")],
  ["Previous "+sample,e=>fmt(e.previous_records)],
  ["3-dart average change",e=>signed(e.average_change)]
 ];
 return panel("Equipment comparison",'<p class="muted">'+selected+
  ' · Completed detailed X01 · Rule version '+d.filters.rule_version+
  '</p>'+table(["Metric","Bar Darts","Metal Darts"],rows
   .filter((_,i)=>d.period!=="lifetime"||i<5).map(([label,value])=>[label,value(bar),value(metal)]))+
  '<p class="muted">'+(d.period==="last"?"Each type uses its own preceding window. ":
   d.period==="lifetime"?"":"Change compares against the preceding date window. ")+"Unknown metrics appear as —.</p>");
}
function renderImprovement(d){
 const a=d.improvement,b=d.dart_comparison;
 if(!a||!b)return "";
 const signed=(v,s="")=>v==null?"—":(v>0?"+":"")+fmt(v,s);
 const value=(v,k)=>fmt(v,k.unit==="pp"?"%":"");
 const status={improved:"Improved",declined:"Declined",changed:"Changed",unchanged:"Unchanged",unavailable:"Not enough data"};
 const unit=d.unit==="leg"?"legs":"matches";
 let h=panel("Personal improvement",'<p class="muted">'+a.current_records+' selected / '+a.previous_records+' preceding '+unit+' · same rules, equipment and source filters · differences use displayed rates. Changes are descriptive, not skill grades.</p>'+
 table(["Metric","Selected","Previous","Change","Direction"],a.metrics.map(k=>[
 k.label,value(k.current,k)+" · "+k.current_n+" "+k.sample_label,
 value(k.previous,k)+" · "+k.previous_n+" "+k.sample_label,
 signed(k.change,k.unit==="pp"?" pp":""),status[k.status]
 ]))+'<p class="muted">Lower spread means more consistent full turns, not necessarily better scoring. Unknown values or missing comparison windows remain —. Solo and competitive samples follow the selected opponent filter.</p>');
 const cur=b.current,prev=b.previous;
 const counts=sample=>new Map(sample.segments.map(s=>[s.segment,s.hits]));
 const x=counts(cur),y=counts(prev),keys=[...new Set([...x.keys(),...y.keys()])].sort((a,b)=>(x.get(b)||0)-(x.get(a)||0)||a.localeCompare(b));
 const share=(sample,n)=>sample.darts?100*n/sample.darts:null;
 const fmtShare=(sample,n)=>fmt(share(sample,n),"%");
 h+=panel("Last 100 recorded darts vs previous 100",'<p class="muted">Latest '+cur.darts+' and preceding '+prev.darts+' known individual throws in filtered history through the selected end date. Independent of the match/leg window; aggregates and unknown segments are excluded. Frequency is not intended-target accuracy.</p>'+
 '<div class="quick-choices" role="group" aria-label="Dart sample"><button type="button" data-dart-sample="current" aria-pressed="true" class="selected">Latest sample</button><button type="button" data-dart-sample="previous" aria-pressed="false">Previous sample</button></div><div id="comparison-board"></div>'+
 '<details class="advanced"><summary>Segment comparison</summary>'+table(["Segment","Latest hits / share","Previous hits / share","Change"],keys.map(k=>{
 const i=x.get(k)||0,j=y.get(k)||0,p=share(cur,i),q=share(prev,j);
 return [k,cur.darts?i+" / "+fmtShare(cur,i):"—",prev.darts?j+" / "+fmtShare(prev,j):"—",signed(p==null||q==null?null:Math.round((p-q)*100)/100," pp")];
 }))+'</details>');
 return h;
}

function renderCheckout(d){
 const a=d.checkout;if(!a)return "";
 const c=a.current,p=a.previous,l=a.lifetime;
 const date=r=>new Date(r.played_at*1000).toLocaleDateString(undefined,{timeZone:d.filters.timezone});
 const pct=v=>fmt(v,"%");
 const record=r=>r?[r.score,r.segment||"—",fmt(r.darts),date(r),r.source,dartLabel(r.dart_type)]:["—","—","—","—","—","—"];
 const priorSegments=new Map(p.segments.map(s=>[s.segment,s]));
 const priorScores=new Map(p.scores.map(s=>[s.score,s]));
 const scores=new Map(c.scores.map(s=>[s.score,s]));
 const keys=[...new Set([...scores.keys(),...priorScores.keys()])].sort((a,b)=>a-b);
 const visitRate=s=>s?pct(s.visit_pct)+" ("+s.finishes+"/"+s.eligible+")":"—";
 const attemptRate=s=>s?pct(s.attempt_pct)+" ("+s.declared_finishes+"/"+s.attempts+")":"—";
 let h=panel("Checkout analysis",tiles([
  ["Finishes",c.finishes,c.known_segments+" confirmed segments"],
  ["Double finishes",c.double_finishes,"Includes inner bull; not accuracy"],
  ["Double target accuracy",null,"No declared per-dart X01 targets"]
 ])+'<p class="muted">Selected and preceding windows share the X01 rules, source and equipment filters. All darts combines equipment. Confirmed finishing segments from exact or total entry are counted; successful hits never imply intended targets.</p>');
 h+=panel("Finishing segment frequency",'<p class="muted">'+c.known_segments+'/'+c.finishes+' selected and '+p.known_segments+'/'+p.finishes+' preceding finishes have a known segment. Share uses known finishing segments, not throws at a double.</p>'+
 table(["Segment","Selected finishes / share","Previous finishes / share"],c.segments.map(s=>{const q=priorSegments.get(s.segment);return [s.segment,s.finishes+" / "+pct(s.share),(q?q.finishes:0)+" / "+pct(q?q.share:p.known_segments?0:null)]}))+
 '<p class="muted">Double-specific attempt denominators are not recorded. Actual double accuracy is —.</p>');
 h+=panel("Checkout efficiency by remaining score",'<p class="muted">Legal checkout at the start of a turn; misses and busts remain eligible. Declared-attempt rates use only turns with explicitly supplied attempt counts. Scores are never reconstructed.</p>'+
 (keys.length?table(["Remaining","Selected turns","Previous turns","Selected attempts","Previous attempts","Declared turns (now / prior)"],keys.map(k=>{
 const s=scores.get(k),q=priorScores.get(k);return [k,visitRate(s),visitRate(q),attemptRate(s),attemptRate(q),(s?s.declared_visits:0)+" / "+(q?q.declared_visits:0)];
 })):'<p class="muted">No eligible checkout turns in these windows.</p>'));
 h+=panel("Checkout personal records",'<p class="muted">Career within these filters; earliest recorded result wins a tie. Shortest refers to finishing turn, not the entire leg.</p>'+
 table(["Record","Score","Segment","Darts","Date","Source","Equipment"],[["Highest checkout",...record(l.highest)],["Fewest darts in checkout",...record(l.shortest)]]));
 h+=panel("Recent checkout history",'<p class="muted">Latest '+c.recent.length+' of '+c.finishes+' selected finishes · dates use account timezone. Full match details remain in Stats → History.</p>'+
 (c.recent.length?table(["Date","Score","Segment","Darts","Attempts","Entry","Equipment"],c.recent.map(r=>[date(r),r.score,r.segment||"—",fmt(r.darts),fmt(r.attempts),r.granularity,dartLabel(r.dart_type)])):'<p class="muted">No recorded finishes.</p>'));
 return h;
}

function renderPracticeInsights(d){
 const rows=d.practice_insights||[];
 const sample={average:"known darts",checkout_pct:"declared attempts",checkout_visit_pct:"eligible turns",target_accuracy:"known target darts",consistency:"full turns"};
 const names={P02:"Count Up",P14:"Random Checkouts",P09:"100 Doubles",P24:"500 Darts"};
 const scope=d.filters.dart_type;
 return panel("Practice recommendations",'<p class="muted">Based on your selected and preceding compatible X01 windows. No universal skill rating; practice results stay separate.</p>'+
 (rows.length?rows.map(r=>'<div class="match-row"><div><strong>'+esc(r.category)+' · '+esc(names[r.drill])+'</strong><p>'+esc(r.reason)+'</p><div class="muted">'+esc(r.label)+': '+fmt(r.value)+' ('+r.sample+' '+esc(sample[r.metric])+') · Previous '+fmt(r.previous)+' ('+r.previous_sample+')</div></div><a href="'+esc(base)+'/stats?game=practice&amp;drill='+esc(r.drill)+'&amp;dart_type='+esc(scope)+'">Drill stats</a></div>').join(""):'<p class="muted">No observed detailed X01 results in this window. Play a match or choose a practice drill to establish a baseline.</p>'));
}
function renderGraphs(d){
 const c=d.current,unit=d.unit==="leg"?"legs":"matches";
 const points=d.charts||[];
 const choice=groups.map(([id,l])=>'<button type="button" data-chart-group="'+id+'" aria-pressed="'+(chartGroup===id)+'" class="'+(chartGroup===id?"selected":"")+'">'+l+'</button>').join("");
 const scope=chartGroup==="equipment"?"Bar Darts vs Metal Darts":
  d.filters.dart_type==="all"?"All darts":dartLabel(d.filters.dart_type);
 let h='<p class="muted">X01 · '+esc(d.filters.start)+' · '+esc(d.filters.in_rule)+' in / '+esc(d.filters.out_rule)+' out · '+scope+
  '</p><div class="quick-choices" role="group" aria-label="Chart category">'+choice+'</div>';
 if(["averages","scoring","finishing"].includes(chartGroup)){
  h+='<p class="muted">Showing '+points.length+' of '+d.trend_total+' selected '+unit+
   '. Rolling and career lines include earlier eligible records. Hover, tap, or use the slider to inspect.</p>';
 }
 const tasks=[];
 const graphPanel=(title,series,opts={})=>{const id="graph-"+tasks.length;tasks.push({id,title,series,opts});return panel(title,'<div id="'+id+'" class="analytics-chart"></div>')};
 if(chartGroup==="averages"){
   h+=tiles([["Selected average",c.average,c.known_darts+" known darts"],["Career average",d.lifetime.average,d.lifetime.known_darts+" known darts"],["First 9",c.prefix["9"].average,c.prefix["9"].legs+" eligible legs"]]);
   h+=graphPanel("Three-dart average",[["average","Individual"],["rolling10","Last 10"],["rolling20","Last 20"],["rolling50","Last 50"],["career","Career"]],{coverage:[["known_darts","Known darts in selected rolling window"]]});
   h+=graphPanel("Early and scoring-phase averages · rolling "+d.window,[["first9","First 9"],["scoring","Scoring phase"]],{coverage:[["first9_legs","First-nine eligible legs"],["scoring_darts","Scoring-phase known darts"]]});
 }else if(chartGroup==="scoring"){
   h+=panel("Scoring distribution",'<p class="muted">Credited points per turn in the selected period; busts count as zero.</p><div id="distribution-chart"></div>');
   h+=graphPanel("Scoring frequency · rolling "+d.window,[["rate100","100+"],["rate140","140+"],["rate180","180"]],{suffix:"%",ceiling:100,coverage:[["visits","Recorded turns"]]});
   h+=graphPanel("Bust rate · rolling "+d.window,[["bust_rate","Bust rate"]],{suffix:"%",ceiling:100,coverage:[["visits","Recorded turns"]]});
   h+=graphPanel("Scoring consistency · rolling "+d.window,[["consistency","Turn score spread"]],{coverage:[["full_visits","Three-dart turns"]]})+'<p class="muted">Lower standard deviation means more consistent credited scores, not necessarily higher scores.</p>';
 }else if(chartGroup==="finishing"){
   h+=graphPanel("Checkout success · rolling "+d.window,[["checkout_pct","Declared attempts"],["checkout_visit_pct","Eligible turns"]],{suffix:"%",ceiling:100,coverage:[["checkout_attempts","Declared attempts"],["checkout_eligible_visits","Eligible turns"]]});
   h+='<p class="muted">Declared attempts and legal starting-turn opportunities have different denominators. Missing attempts remain unknown.</p>';
   h+=graphPanel("Darts per winning leg · rolling "+d.window,[["darts_per_win","Darts per win"]],{coverage:[["winning_legs","Wins with known dart counts"]]});
   h+=panel("Checkout length",'<div id="finish-chart"></div><p class="muted">Known dart counts only. Other checkouts are excluded from these bars.</p>');
   h+=renderCheckout(d);
 }else if(chartGroup==="dartboard"){
   h+=panel("Dartboard frequency",'<div id="dartboard-frequency"></div>');
 }else if(chartGroup==="equipment"){
   h+=renderEquipment(d);
 }else{
   h+=renderImprovement(d);
   h+=renderPracticeInsights(d);
 }
 out.innerHTML=h;
 const board=out.querySelector("#dartboard-frequency");
 if(board)window.PrettyCharts.heatmap(board,c.segments,c.exact_darts);
 const comparison=out.querySelector("#comparison-board");
 if(comparison){
   const showSample=k=>{
     const sample=d.dart_comparison[k];
     window.PrettyCharts.heatmap(comparison,sample.segments,sample.darts);
     out.querySelectorAll("[data-dart-sample]").forEach(b=>{
       const selected=b.dataset.dartSample===k;b.classList.toggle("selected",selected);b.setAttribute("aria-pressed",String(selected));
     });
   };
   showSample("current");
   out.querySelectorAll("[data-dart-sample]").forEach(b=>b.addEventListener("click",()=>showSample(b.dataset.dartSample)));
 }
 for(const task of tasks)window.PrettyCharts.line(out.querySelector("#"+task.id),points,task.series,{title:task.title,timezone:d.filters.timezone,unit:d.unit,...task.opts});
 const dist=out.querySelector("#distribution-chart");if(dist)window.PrettyCharts.bars(dist,c.distribution);
 const finish=out.querySelector("#finish-chart");if(finish)window.PrettyCharts.bars(finish,Object.entries(c.finish_counts).map(([n,count])=>({label:n+" dart"+(n==="1"?"":"s"),count})),{label:"Known checkouts"});
 out.querySelectorAll("[data-chart-group]").forEach(b=>b.addEventListener("click",()=>{chartGroup=b.dataset.chartGroup;if(selection.onChartGroup)selection.onChartGroup(chartGroup);renderGraphs(d);out.querySelector('[data-chart-group="'+chartGroup+'"]').focus()}));
}
function render(d){if(selection.graphOnly){renderGraphs(d);return}const c=d.current,p=d.previous,l=d.lifetime,s=d.summary_only,sl=d.summary_lifetime;
let h='<p class="muted">Completed detailed '+esc(d.unit==="match"?"matches":"legs in completed matches")+' · '+esc(d.filters.timezone)+' · '+esc(d.filters.dart_type==="all"?"All darts":dartLabel(d.filters.dart_type))+' · owner scores only · unknown values shown as —</p>';
h+=panel(d.filters.start+" X01",tiles([["3-dart average",c.average,c.known_darts+" known darts"],["First 9",c.prefix["9"].average],["Checkout %",fmt(c.checkout_pct,"%")],["Legs",c.legs]]));
h+=panel("Dartboard · career",'<div id="x01-board"></div>');
h+=panel("Performance trend",graph(d.trend)+'<p class="muted">Showing '+d.trend.length+' of '+d.trend_total+' records in this selection.</p>');
h+=selection.recent||"";
const top=h;h=tiles([["Average change",d.average_change,"vs the window before"],["Points per dart",c.ppd],["Highest checkout",c.highest_checkout,c.checkout_count+" finishes"],["Darts per winning leg",c.darts_per_win,c.winning_legs+" wins counted"]]);
h+='<div class="quick-choices" role="group" aria-label="Detailed statistics"><button type="button" data-x01-graph="averages">Graphs</button><button type="button" data-x01-graph="finishing">Checkout analysis</button><button type="button" data-x01-graph="improvement">Improvement</button></div>';
h+=panel("Personal records · lifetime",table(["Record","Value","Match","Source"],Object.entries(d.records).map(([k,r])=>[k.replaceAll("_"," "),fmt(r.value),"#"+r.match_id,r.source+" · "+new Intl.DateTimeFormat(undefined,{timeZone:d.filters.timezone,dateStyle:"medium"}).format(new Date(r.played_at*1000))]))+'<p class="muted">Best match average requires at least three completed legs and complete dart counts.</p>');
h+=detailPanel("Period comparison",table(["Metric","Selected","Previous","Lifetime"],[["3-dart average",fmt(c.average),fmt(p.average),fmt(l.average)],["PPD",fmt(c.ppd),fmt(p.ppd),fmt(l.ppd)],["First 3",fmt(c.prefix["3"].average),fmt(p.prefix["3"].average),fmt(l.prefix["3"].average)],["First 9",fmt(c.prefix["9"].average),fmt(p.prefix["9"].average),fmt(l.prefix["9"].average)],["First 12",fmt(c.prefix["12"].average),fmt(p.prefix["12"].average),fmt(l.prefix["12"].average)],["Scoring-phase average",fmt(c.scoring_average),fmt(p.scoring_average),fmt(l.scoring_average)],["Legs",c.legs,p.legs,l.legs],["Turns with known counts",c.known_visits+" / "+c.visits,p.known_visits+" / "+p.visits,l.known_visits+" / "+l.visits],["Exact individual darts",c.exact_darts,p.exact_darts,l.exact_darts]]));
h+=detailPanel("Scoring distribution",table(["Score","Turns"],c.distribution.map(x=>[x.label,x.count]))+table(["Threshold (cumulative)","Count","Per 100 turns"],Object.entries(c.thresholds).map(([k,v])=>[k==="180"?k:k+"+",v.count,fmt(v.per100)]))+'<p>Bust rate: '+fmt(c.bust_rate,"%")+' · Full-turn spread: '+fmt(c.consistency)+' ('+c.consistency_visits+' turns)</p>');
h+=detailPanel("Finishing",table(["Metric","Value"],[["Checkout % (declared attempts)",fmt(c.checkout_pct,"%")],["Turns with declared attempt counts",c.attempt_known_visits],["Checkout turn % (finish was possible)",fmt(c.checkout_visit_pct,"%")],["Eligible starting turns",c.checkout_eligible_visits],["Highest / average checkout",fmt(c.highest_checkout)+" / "+fmt(c.average_checkout)],["100+ checkouts",c.checkouts_100],...Object.entries(c.finish_counts).map(([k,v])=>[k+"-dart finishes",v])]));
h+=detailPanel("Individual dart observations",'<p class="muted">Known segments only, including misses. Intended-target accuracy is unavailable until targets are recorded.</p>'+table(["Segment","Hits","Frequency"],c.segments.map(x=>[x.segment,x.hits,fmt(x.pct,"%")]))+table(["Position","Throws","Non-miss %","Raw points/dart"],c.positions.map((x,i)=>[i+1,x.throws,fmt(x.hit_pct,"%"),fmt(x.raw_ppd)])));
h+=detailPanel("Competitive results",'<p class="muted">Solo games excluded. Match/set results and win streaks are unavailable in leg-only windows.</p>'+table(["Metric","Value"],[["Match wins",d.unit==="leg"?"—":c.match_wins+" / "+c.competitive_matches],["Match win %",fmt(c.match_win_pct,"%")],["Leg wins",c.leg_wins+" / "+c.competitive_legs],["Leg win %",fmt(c.leg_win_pct,"%")],["Leg differential",c.leg_differential],["Set win %",fmt(c.set_win_pct,"%")],["Starting leg win %",fmt(c.starter_win_pct,"%")],["Non-starting leg win %",fmt(c.nonstarter_win_pct,"%")],["Longest match win streak",d.unit==="leg"?"—":c.best_win_streak]]));
h+=detailPanel("Summary-only records",'<p class="muted">Separate from detailed metrics. Rolling summary windows are independent; no inferred turns, legs or dart segments.</p>'+table(["Metric","Selected","Lifetime"],[["Records",s.matches,sl.matches],["Records with points and counts",s.known_matches,sl.known_matches],["Three-dart average",fmt(s.average),fmt(sl.average)],["Known darts",s.darts,sl.darts]]));
h+=renderPracticeInsights(d);
h=top+'<details class="panel setup advanced more-stats"><summary>More stats</summary>'+h+'</details>';
out.innerHTML=h;const hb=out.querySelector("#x01-board");fetch(base+"/api/board?"+new URLSearchParams({category:"x01",dart_type:filters.dart_type})).then(r=>r.json()).then(b=>{if(!hb.isConnected)return;window.PrettyCharts.heatmap(hb,b.segments,b.darts);window.PrettyCollapse(hb)});out.querySelectorAll("[data-x01-graph]").forEach(b=>b.addEventListener("click",()=>selection.openGraphs?.(b.dataset.x01Graph)))}
async function load(){const id=++seq;out.textContent="Loading statistics…";try{const q=new URLSearchParams(Object.entries(filters).filter(([k,v])=>v!==""));q.set("insights","true");if(selection.graphOnly){q.set("charts","true");q.set("compare_equipment","true");q.set("improvement","true");q.set("checkout","true");}const r=await fetch(base+"/api/stats?"+q);const d=await r.json();if(id!==seq)return;if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Invalid filters");render(d)}catch(e){if(id===seq)out.textContent=e.message}}
function syncEquipment(){root.querySelectorAll("[data-x01-equipment]").forEach(b=>{const selected=b.dataset.x01Equipment===filters.dart_type;b.classList.toggle("selected",selected);b.setAttribute("aria-pressed",String(selected))})}
function syncStart(){root.querySelectorAll("[data-x01-start]").forEach(b=>{const on=Number(b.dataset.x01Start)===Number(filters.start);b.classList.toggle("selected",on);b.setAttribute("aria-pressed",String(on))})}
root.querySelectorAll("[data-x01-start]").forEach(b=>b.addEventListener("click",()=>{filters={...filters,start:Number(b.dataset.x01Start)};byId("stats-filter").elements.namedItem("start").value=filters.start;syncStart();if(selection.onFilters)selection.onFilters(filters);load()}));
root.querySelectorAll("[data-x01-equipment]").forEach(b=>b.addEventListener("click",()=>{if(filters.dart_type===b.dataset.x01Equipment)return;filters={...filters,dart_type:b.dataset.x01Equipment};byId("stats-filter").elements.namedItem("dart_type").value=filters.dart_type;syncEquipment();if(selection.onFilters)selection.onFilters(filters);load()}));
byId("stats-filter").addEventListener("submit",e=>{e.preventDefault();filters=Object.fromEntries(new FormData(e.target));syncEquipment();syncStart();if(selection.onFilters)selection.onFilters(filters);load()});
load();
};

})();
