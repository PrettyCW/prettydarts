"use strict";
(async()=>{
const root=document.getElementById("home"),base=root.dataset.base;
const zone=root.dataset.timezone==="UTC"?undefined:root.dataset.timezone;
const date=t=>new Intl.DateTimeFormat(undefined,{timeZone:zone,dateStyle:"medium",timeStyle:"short"}).format(new Date(t*1000));
const dartLabel=v=>({bar:"Bar Darts",metal:"Metal Darts"})[v]||"Unspecified";
const get=async status=>{const r=await fetch(base+"/api/activity?limit=3&status="+status);if(!r.ok)throw Error("Request rejected");return (await r.json()).items};
const link=(m,resume)=>resume?base+(m.kind==="practice"?"/practice":m.category==="x01"?"/play":"/games")+"?resume="+m.id:base+"/stats?tab=history&kind="+m.kind+"&id="+m.id;
const panel=(title,items,resume)=>items.length?'<section class="panel setup"><h2>'+title+'</h2>'+items.map(m=>window.PrettyRow(m,date,dartLabel,'data-go="'+link(m,resume)+'"').replace(">View</button>",">"+(resume?"Resume":"View")+"</button>")).join("")+'</section>':"";
root.addEventListener("click",e=>{const b=e.target.closest("[data-go]");if(b)location.href=b.dataset.go});
try{const [active,done]=await Promise.all([get("active"),get("completed")]);root.innerHTML=panel("Pick up where you left off",active,true)+panel("Latest results",done,false)}
catch(e){root.textContent="Could not load your recent games."}
})();
