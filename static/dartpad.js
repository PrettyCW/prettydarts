"use strict";
// Tap-the-board scoring, shared by X01, the other games and practice.
window.PrettyDartPad=(button, locked, thrown=[])=>{
 const name=id=>id==="25"?"Outer bull":id==="BULL"?"Inner bull":({S:"Single",D:"Double",T:"Triple"})[id[0]]+" "+id.slice(1);
 const attrs=(id,part)=>'data-segment="'+id+'" data-value="'+id+'" role="button" aria-label="'+name(id)+'" fill="'+(thrown.includes(id)?"#b85c7e":"#29242f")+'" '+
  (locked?'aria-disabled="true"':'data-action="dart"')+(part||locked?"":' tabindex="0"');
 return '<div class="dartpad">'+window.PrettyBoard.svg(attrs,"Tap where your dart landed","dart-input")+button("MISS","dart","MISS","miss",locked)+'</div>';
};
document.addEventListener("keydown",e=>{
 const s=e.target.closest?.(".dart-input [data-action]");
 if(!s||(e.key!=="Enter"&&e.key!==" "))return;
 e.preventDefault();e.stopImmediatePropagation();
 s.dispatchEvent(new MouseEvent("click",{bubbles:true}));
},true);
