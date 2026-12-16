"use strict";
(()=>{
const allowed=["unspecified","bar","metal"];
const account=document.querySelector("[data-account]")?.dataset.account||"local";const key="prettydarts-equipment-"+account;
let selected="unspecified";
try{const v=localStorage.getItem(key);if(allowed.includes(v))selected=v}catch(_){}
const saved=name=>"prettydarts-last-"+name+"-"+account;
window.PrettySetup={
  last(name,fallback){try{const v=Number(localStorage.getItem(saved(name)));if(v>0)return v}catch(_){}return fallback},
  remember(name,v){try{localStorage.setItem(saved(name),String(v))}catch(_){}},
  // Home links with ?quick=1 start a standard game straight away, once.
  quick(formId,values){const u=new URL(location.href);if(u.searchParams.get("quick")!=="1")return;u.searchParams.delete("quick");history.replaceState(null,"",u);const f=document.getElementById(formId);if(!f)return;for(const [k,v] of Object.entries(values)){const el=f.elements.namedItem(k);if(el)el.value=v}f.requestSubmit()},
  equipment(){return '<fieldset class="equipment-choices"><legend>Dart type</legend><div class="quick-choices">'+[["bar","Bar Darts"],["metal","Metal Darts"],["unspecified","Not specified"]].map(([v,l])=>'<label><input type="radio" name="dart_type" value="'+v+'" '+(v===selected?"checked":"")+'><span>'+l+'</span></label>').join("")+'</div></fieldset>'},
  quickStarts(){return '<div class="quick-choices" aria-label="Starting score"><button type="button" data-start-score="301">301</button><button type="button" data-start-score="501">501</button><button type="button" data-start-score="701">701</button></div>'}
};
document.addEventListener("change",e=>{if(e.target.name==="dart_type"&&allowed.includes(e.target.value)&&e.target.type==="radio"){selected=e.target.value;try{localStorage.setItem(key,selected)}catch(_){}}});
document.addEventListener("click",e=>{const b=e.target.closest("[data-start-score]");if(b){const input=b.closest("form")?.elements.namedItem("start");if(input){input.value=b.dataset.startScore;input.dispatchEvent(new Event("change",{bubbles:true}))}}});
})();
