"use strict";
// The one dartboard: used for scoring input and for every heatmap.
// Singles are recorded by side: SI20 inner, SO20 outer. PrettyBase gives the scoring segment.
window.PrettyBase=d=>String(d).replace(/^S[IO]/,"S");
window.PrettyDarts=darts=>darts.map(window.PrettyBase).join(" ");
(()=>{
const numbers=[20,1,18,4,13,6,10,15,2,17,3,19,7,16,8,11,14,9,12,5];
const point=(r,i)=>{const a=i*Math.PI/10;return [+(160+r*Math.sin(a)).toFixed(3),+(160-r*Math.cos(a)).toFixed(3)].join(" ")};
const path=(i,inner,outer)=>'<path d="M '+point(outer,i-.5)+" A "+outer+" "+outer+" 0 0 1 "+point(outer,i+.5)+" L "+point(inner,i+.5)+" A "+inner+" "+inner+" 0 0 0 "+point(inner,i-.5)+' Z"/>';
// attrs(segmentId, part) returns the attributes for one clickable region.
window.PrettyBoard={numbers,svg(attrs,label,cls=""){
 let svg='<svg class="dartboard '+cls+'" viewBox="0 0 320 320" role="group" aria-label="'+label+'">';
 numbers.forEach((n,i)=>{
  svg+='<g '+attrs("D"+n,0)+'>'+path(i,122,140)+'</g>';
  svg+='<g '+attrs("T"+n,0)+'>'+path(i,70,88)+'</g>';
  svg+='<g '+attrs("SO"+n,0)+'>'+path(i,88,122)+'</g><g '+attrs("SI"+n,1)+'>'+path(i,30,70)+'</g>';
  const [x,y]=point(151,i).split(" ");
  svg+='<text x="'+x+'" y="'+y+'" text-anchor="middle" dominant-baseline="central">'+n+'</text>';
 });
 return svg+'<circle '+attrs("25",0)+' cx="160" cy="160" r="30"/><circle '+attrs("BULL",0)+' cx="160" cy="160" r="14"/></svg>';
}};
})();

// One row format for every saved game, shared by History and Stats.
window.PrettyRow=function(m,date,dartLabel,attrs){
 const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const drill=m.kind==="practice"&&m.name!=="Count Up";
 const info=[date(m.played_at),drill?"Practice":"",m.status==="completed"?"":m.status==="active"?"In progress":"Abandoned",m.dart_type&&m.dart_type!=="unspecified"?dartLabel(m.dart_type):""].filter(Boolean).join(" · ");
 const result=m.name==="Count Up"?(m.kind==="practice"?"Score "+m.record_value:m.points!=null?"Score "+m.points:""):m.kind==="practice"?m.record_label+": "+m.record_value:m.points!=null?m.points+" points":m.legs!=null?m.legs+(m.legs===1?" leg":" legs"):"";
 return '<div class="match-row activity-row"><div><strong>'+esc(m.name)+'</strong><div class="muted">'+esc(info)+'</div>'+(result?'<div>'+esc(result)+'</div>':'')+'</div><button type="button" '+attrs+'>View</button></div>';
};

// Keep result screens short: the ring-by-ring table opens on demand.
window.PrettyCollapse=el=>{
 const table=el.querySelector("table");if(!table)return;
 const box=document.createElement("details");box.className="advanced";box.innerHTML="<summary>Ring breakdown</summary>";
 table.before(box);box.append(table);
};
