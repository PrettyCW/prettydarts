"use strict";
// Tap-the-board scoring, shared by X01, the other games and practice.
window.PrettyDartPad=(button, locked, thrown=[], aim=[])=>{
 const name=id=>id==="25"?"Outer bull":id==="BULL"?"Inner bull":({S:"Single",D:"Double",T:"Triple"})[id[0]]+" "+id.slice(1);
 const odd=id=>window.PrettyBoard.numbers.indexOf(Number(id.slice(1)))%2;
 const shade=id=>id==="25"?"#35495a":id==="BULL"?"#5a3446":id[0]==="S"?(odd(id)?"#221e29":"#39323f"):(odd(id)?"#35495a":"#5a3446");
 const attrs=(id,part)=>(aim.includes(id)?'class="aim" ':"")+'data-segment="'+id+'" data-value="'+id+'" role="button" aria-label="'+name(id)+'" fill="'+(thrown.includes(id)?"#e58aa8":shade(id))+'" '+
  (locked?'aria-disabled="true"':'data-action="dart"')+(part||locked?"":' tabindex="0"');
 return '<div class="dartpad">'+window.PrettyBoard.svg(attrs,"Tap where your dart landed","dart-input")+button("MISS","dart","MISS","miss",locked)+'</div>';
};
document.addEventListener("keydown",e=>{
 const s=e.target.closest?.(".dart-input [data-action]");
 if(!s||(e.key!=="Enter"&&e.key!==" "))return;
 e.preventDefault();e.stopImmediatePropagation();
 s.dispatchEvent(new MouseEvent("click",{bubbles:true}));
},true);
