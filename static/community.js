"use strict";
const root=document.getElementById("community"),base=root.dataset.base,me=Number(root.dataset.account);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const button=(l,a,v="",cls="")=>'<button type="button" data-action="'+a+'" data-value="'+esc(v)+'" class="'+cls+'">'+esc(l)+'</button>';
const opt=(items,v)=>items.map(([k,l])=>'<option value="'+esc(k)+'" '+(String(k)===String(v)?"selected":"")+'>'+esc(l)+'</option>').join("");
const sel=(n,l,items,v)=>'<label>'+esc(l)+'<select name="'+n+'">'+opt(items,v)+'</select></label>';
const panel=(title,h)=>'<section class="panel setup"><h2>'+esc(title)+'</h2>'+h+'</section>';
const table=(headers,rows)=>'<div class="table-scroll"><table><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v??"—")+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
const sources=[["live","Live self-reported"],["manual_detail","Historical detailed"]];
const scopes=[["competitive","Competitive"],["solo","Solo"]];
let tab=new URLSearchParams(location.search).get("tab")==="linked"?"linked":"profile",busy=false,seq=0,search="",page=1,target=me,source="live",scope="competitive",dartType="all",windowSize=50,board={source:"live",scope:"competitive",n:50,metric:"average"},practice={drill:"P03",attempt:"",dart_type:"all"};
async function api(path,body){const r=await fetch(base+"/api/community"+path,{method:body?"POST":"GET",headers:body?{"Content-Type":"application/json","X-CSRF-Token":root.dataset.csrf}:{},body:body?JSON.stringify(body):undefined});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request rejected ("+r.status+")");return d}
function nav(){return '<div class="community-nav">'+[["profile","My profile"],["players","Players"],["friends","Friends"],["linked","Linked matches"],["leaderboard","Rankings"],["practice","Practice rankings"],["achievements","Achievements"]].map(([k,l])=>button(l,"tab",k,tab===k?"selected":"")).join("")+'</div>'}
function pager(d){return '<div class="actions">'+(page>1?button("Previous","page",page-1):"")+(page*25<d.total?button("Next","page",page+1):"")+'</div>'}
function player(p){return '<div class="match-row"><div><strong>'+esc(p.display_name)+'</strong><div class="muted">@'+esc(p.username)+'</div></div>'+button("Profile","view",p.id)+'</div>'}
const dartTypes=[["all","All darts"],["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Unspecified"]];
const metricRows=[["3-dart average","average"],["Completed legs","legs"],["Known darts","known_darts"],["Known-count visits","known_visits"],["Recorded individual darts","exact_darts"],["Declared checkout %","checkout_pct"],["Declared attempts","checkout_attempts"],["Darts per winning leg","darts_per_win"],["Leg win %","leg_win_pct"]];
const show=(v)=>v==null?"—":typeof v==="number"?v.toLocaleString(undefined,{maximumFractionDigits:2}):v;
function profileForm(p){
 const d=p.progression,c=d.current;
 const tile=[["Recent 3-dart average",show(c.average)],["Career average",show(d.career.average)],["Career legs",d.career.legs],["Division · 50 eligible legs",p.stats.division]];
 return '<div class="stat-grid">'+tile.map(([l,v])=>'<div class="panel stat-tile"><div class="eyebrow">'+esc(l)+'</div><div class="stat-value">'+esc(v)+'</div></div>').join("")+'</div>'+
 '<p class="muted">501 straight-in / double-out · rule v'+d.rule_version+' · '+esc(scopes.find(x=>x[0]===scope)[1])+' · '+esc(sources.find(x=>x[0]===source)[1])+' · '+esc(dartTypes.find(x=>x[0]===dartType)[1])+' · self-reported</p>'+
 '<p class="muted">Last '+c.legs+' of '+d.window+' legs · '+c.known_visits+' / '+c.visits+' visits with known dart counts · '+c.exact_darts+' / '+c.known_darts+' known darts individually recorded.</p>'+
 '<details class="advanced"><summary>Profile filters</summary><form id="profile-filter"><div class="form-grid">'+sel("source","Source",sources,source)+sel("scope","Play type",scopes,scope)+sel("dart_type","Dart type",dartTypes,dartType)+sel("n","Recent legs",[10,20,50].map(n=>[n,"Last "+n]),windowSize)+'</div><button>Apply</button></form></details>'+
 panel("Recent form",'<div id="profile-trend" class="analytics-chart"></div><p class="muted">Chronological completed legs; rolling line is weighted by known darts. Dates are UTC days.</p>')+
 panel("Career and recent performance",table(["Metric","Recent","Previous","Career"],metricRows.map(([l,k])=>[l,show(c[k]),show(d.previous[k]),show(d.career[k])]))+
 '<p class="muted">Career matches: '+d.career_matches+' · Recent average change: '+esc(show(d.change))+' · Unknown rates appear as —.</p>')+
 panel("Personal records",Object.keys(d.records).length?table(["Record","Value"],Object.entries(d.records).map(([k,v])=>[k.replaceAll("_"," "),show(v)])):'<p class="muted">No comparable records yet.</p>');
}
function comparison(p){
 const d=p.progression,a=p.comparison_progression;
 if(!a)return "";
 return panel("Player comparison",'<p class="muted">Same rules, source, equipment and play type. Each player has their own recent sample; these are not shared matches.</p>'+
 table(["Metric","You · recent",p.display_name+" · recent","You · career",p.display_name+" · career"],metricRows.map(([l,k])=>[l,show(a.current[k]),show(d.current[k]),show(a.career[k]),show(d.career[k])]))+
 '<h3>Your recent form</h3><div id="comparison-trend" class="analytics-chart"></div><p><button type="button" data-action="h2h" data-value="'+p.id+'">Confirmed 501 head-to-head</button></p><div id="linked-h2h"></div>');
}
function drawProfile(p){
 const draw=(id,data)=>{const node=document.getElementById(id);if(node)window.PrettyCharts.line(node,data.trend,[["individual","Leg average"],["rolling","Rolling "+data.window]],{title:"Three-dart average",unit:"profile",timezone:"UTC",ceiling:180})};
 draw("profile-trend",p.progression);if(p.comparison_progression)draw("comparison-trend",p.comparison_progression);
}

let linkedDetail=null;
function linkedButtons(m){
 let h='<p>'+esc(m.opponent.display_name)+' · '+esc(m.status.replaceAll("_"," "))+' · '+esc(m.rules.x01.start+" "+m.rules.x01.in_rule+" in / "+m.rules.x01.out_rule+" out")+'</p>';
 if(m.status==="pending"&&!m.host)h+='<p>Accepting allows both accounts to review the match score ledger.</p><label>Your equipment<select id="linked-equipment">'+opt(dartTypes.filter(x=>x[0]!=="all"),"unspecified")+'</select></label>'+button("Accept invitation","linked-action","accept")+button("Decline","linked-action","decline");
 if(m.status==="accepted"&&m.host)h+='<p><a href="'+base+'/play?resume='+m.id+'">Resume scoring</a></p>';
 if(m.status==="pending_confirmation"||m.status==="confirmed")h+='<p>Host '+(m.host_confirmed?"confirmed":"pending")+' · Opponent '+(m.guest_confirmed?"confirmed":"pending")+'</p>'+(m.status==="pending_confirmation"&&!(m.host?m.host_confirmed:m.guest_confirmed)?button("Confirm result","linked-action","confirm"):"")+button("Dispute result","linked-action","dispute");
 if(m.status==="disputed")h+='<p>Excluded from confirmed competition. A corrected revision requires fresh mutual confirmation.</p>';
 return h;
}
async function reviewLinked(id,visitPage=1){
 try{const d=await api("/linked/"+id+"?page="+visitPage);linkedDetail=d;
 document.getElementById("social-content").innerHTML=panel("Review linked match",linkedButtons(d)+
 '<p>Legs: '+esc(d.legs.join(" – "))+' · Sets: '+esc(d.sets.join(" – "))+' · Winner: '+(d.winner===null?"—":d.winner===d.slot?"You":esc(d.opponent.display_name))+'</p>'+
 '<p class="muted">Mutually confirmed self-reported results, not hardware verification. Both players may review this match’s scoring observations.</p>'+
 table(["Player","Leg","Darts","Credited"],d.visits.map(v=>[v.player===d.slot?"You":d.opponent.display_name,v.leg+1,v.darts?v.darts.join(" "):v.dart_count??"—",v.credited]))+
 (visitPage>1?button("Previous visits","linked-page",visitPage-1):"")+(visitPage*100<d.total_visits?button("Next visits","linked-page",visitPage+1):"")+
 button("Head-to-head · same rules","linked-h2h",d.opponent.id)+'<div id="linked-h2h"></div>'+button("Back to linked matches","tab","linked"));
 }catch(e){document.getElementById("social-message").textContent=e.message}
}
async function showH2H(target,params){
 try{const d=await api("/head-to-head/"+target+"?"+new URLSearchParams(params));const el=document.getElementById("linked-h2h");if(!el)return;
 el.innerHTML=panel("Confirmed head-to-head",'<p>Career: '+d.wins+' wins / '+d.losses+' losses · Recent: '+d.recent_wins+' / '+d.recent_losses+'</p><p class="muted">Mutual confirmation, not verified hardware scores. Starting score, in/out and version match; match lengths shown separately.</p>'+
 table(["Match","Result","Legs","Format"],d.recent.map(r=>[r.id,r.won?"Win":"Loss",r.legs_for+" – "+r.legs_against,r.rules.legs_format+" "+r.rules.legs+(r.rules.sets?" · sets "+r.rules.sets_format+" "+r.rules.sets:"")])));
 }catch(e){document.getElementById("social-message").textContent=e.message}
}
async function render(){const id=++seq;root.innerHTML=nav()+'<p id="social-message" role="status"></p><div id="social-content">Loading…</div>';let h="",profileData=null;
try{
if(tab==="profile"){const p=await api("/players/"+target+"?"+new URLSearchParams({source,scope,dart_type:dartType,n:windowSize}));profileData=p;h=panel(p.display_name+' · @'+p.username,profileForm(p)+comparison(p)+(target===me?"":'<div class="actions">'+'<a href="'+base+'/play?opponent='+target+'">Invite to X01</a>'+button("Friend request","request",target)+button("Block","block",target)+'</div><form id="report">'+sel("category","Report category",[["profile","Profile"],["score","Score"],["conduct","Conduct"]],"score")+'<label>Reason<input name="reason" maxlength="500" required></label><button>Report privately</button></form>'))+panel("Unlocked achievements",p.achievements.length?p.achievements.map(a=>'<p>'+esc(a.name)+'</p>').join(""):'<p class="muted">None yet.</p>');
if(target===me){const q=await api("/privacy");h+=panel("Privacy",'<form id="privacy"><label><input type="checkbox" name="public_profile" '+(q.public_profile?"checked":"")+'> Public profile (signed-in users)</label><label><input type="checkbox" name="leaderboard_opt_in" '+(q.leaderboard_opt_in?"checked":"")+'> Participate in public rankings</label><p class="muted">Both are off by default. Public sharing never includes private score logs or guest identities.</p><button class="btn-primary">Save privacy</button></form>')}}
else if(tab==="players"){const d=await api("/players?"+new URLSearchParams({q:search,page}));h=panel("Discover players",'<form id="search"><label>Name or username<input name="q" maxlength="50" value="'+esc(search)+'"></label><button>Search</button></form><p>'+d.total+' public players</p>'+d.items.map(player).join("")+pager(d))}
else if(tab==="friends"){const d=await api("/friends");h=panel("Friends and requests",d.friends.map(p=>'<div class="match-row"><div>'+esc(p.display_name)+" · @"+esc(p.username)+'<div class="muted">'+esc(p.status==="accepted"?"Friends":p.incoming?"Incoming request":"Outgoing request")+'</div></div><div>'+(p.public_profile?button("Profile","view",p.id):"")+(p.status==="pending"&&p.incoming?button("Accept","accept",p.id):"")+button("Remove","remove",p.id)+button("Block","block",p.id)+'</div></div>').join("")||'<p>No friends or requests.</p>')+panel("Blocked players",d.blocked.map(p=>'<div class="match-row">'+esc(p.display_name)+button("Unblock","unblock",p.id)+'</div>').join("")||'<p>No blocked players.</p>')}
else if(tab==="linked"){const d=await api("/linked?page="+page);h=panel("Account-linked matches",'<p class="muted">Explicit invitations, shared review and confirmation. Only confirmed current revisions count in head-to-head.</p>'+d.items.map(m=>'<div class="match-row"><div>'+esc(m.opponent.display_name)+" · "+esc(m.status.replaceAll("_"," "))+'</div>'+button("Review","linked-review",m.id)+'</div>').join("")+pager(d))}
else if(tab==="leaderboard"){const d=await api("/leaderboard?"+new URLSearchParams({...board,page}));h=panel("501 leaderboards",'<form id="board"><div class="form-grid">'+sel("source","Source",sources,board.source)+sel("scope","Play type",scopes,board.scope)+sel("n","Eligible leg window",[50,100,250].map(n=>[n,"Last "+n]),board.n)+sel("metric","Metric",[["average","Three-dart average"],["checkout","Checkout percentage"]],board.metric)+'</div><button>Apply</button></form><p class="muted">Self-reported. Minimum 50 eligible legs; checkout rankings also require 100 declared attempts. Equal exact ratios share rank.</p>'+table(["Rank","Player","Average","Checkout %","Legs","Division"],d.items.map(p=>[p.rank,p.display_name+" (@"+p.username+")",p.average,p.checkout_pct,p.legs,p.division]))+pager(d))}
else if(tab==="practice"){const params=new URLSearchParams({drill:practice.drill,page,dart_type:practice.dart_type||"all"});if(practice.attempt)params.set("attempt",practice.attempt);const d=await api("/practice?"+params);h=panel("Practice leaderboards",'<form id="practice-board">'+sel("dart_type","Dart type",[["all","All darts"],["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Unspecified"]],practice.dart_type||"all")+'<label>Standard drill ID (P01–P25)<input name="drill" value="'+esc(practice.drill)+'"></label><label>Or your saved attempt ID (uses exact configuration)<input name="attempt" type="number" min="1" value="'+esc(practice.attempt)+'"></label><button>Apply</button></form><p class="muted">'+esc(d.drill+" · rules v"+d.version+" · "+JSON.stringify(d.config))+' · self-reported best attempts</p>'+table(["Rank","Player",d.label||"Record","Completed attempts"],d.items.map(p=>[p.rank,p.display_name+" (@"+p.username+")",p.value,p.attempts]))+pager(d))}
else {const d=await api("/achievements");h=panel("Career achievements",d.map(a=>'<div class="match-row"><div><strong>'+esc(a.name)+'</strong><div class="muted">'+esc(a.progress)+" / "+esc(a.goal)+'</div></div><span class="'+(a.unlocked?"tone-positive":"muted")+'">'+(a.unlocked?"Unlocked":"In progress")+'</span></div>').join(""))}
}catch(e){h='<p role="alert">'+esc(e.message)+'</p>'}
if(id===seq){document.getElementById("social-content").innerHTML=h;if(profileData)drawProfile(profileData)}}
async function mutate(path,data){if(busy)return;busy=true;try{await api(path,data);await render();const el=document.getElementById("social-message");if(el)el.textContent=path==="/report"?"Report submitted for review.":"Saved."}catch(e){document.getElementById("social-message").textContent=e.message}finally{busy=false}}
root.addEventListener("click",e=>{const b=e.target.closest("[data-action]");if(!b||busy)return;const a=b.dataset.action,v=b.dataset.value;if(a==="linked-review"){reviewLinked(Number(v));return}else if(a==="linked-page"){reviewLinked(linkedDetail.id,Number(v));return}else if(a==="linked-action"){const d=linkedDetail;if(!d)return;busy=true;api("/linked/"+d.id,{action:v,revision:d.revision,match_revision:d.match_revision,dart_type:document.getElementById("linked-equipment")?.value||"unspecified"}).then(()=>reviewLinked(d.id)).catch(e=>document.getElementById("social-message").textContent=e.message).finally(()=>busy=false);return}else if(a==="h2h"){showH2H(v,{dart_type:dartType,n:windowSize});return}else if(a==="linked-h2h"){const d=linkedDetail;if(d)showH2H(v,{...d.rules.x01,dart_type:d.dart_type,n:20});return}else if(a==="tab"){tab=v;target=me;page=1;render()}else if(a==="view"){target=Number(v);tab="profile";render()}else if(a==="page"){page=Number(v);render()}else{if(a==="block"&&!confirm("Block this player and remove any connection?"))return;if(a==="block"&&tab==="profile"){tab="friends";target=me}mutate("/friends",{action:a,target:Number(v)})}});
root.addEventListener("change",e=>{if(e.target.name==="public_profile"&&!e.target.checked){const x=e.target.form.elements.leaderboard_opt_in;if(x)x.checked=false}});
root.addEventListener("submit",e=>{e.preventDefault();if(busy)return;const f=new FormData(e.target),o=Object.fromEntries(f);switch(e.target.id){case "privacy":mutate("/privacy",{public_profile:f.has("public_profile"),leaderboard_opt_in:f.has("leaderboard_opt_in")});break;case "search":search=o.q;page=1;render();break;case "profile-filter":source=o.source;scope=o.scope;dartType=o.dart_type;windowSize=Number(o.n);render();break;case "board":board=o;page=1;render();break;case "practice-board":practice=o;page=1;render();break;case "report":mutate("/report",{target,category:o.category,reason:o.reason});break}});
render();
