"use strict";
// Patch changed nodes rather than replacing the active scoring interface.
window.PrettyRender=(root,html)=>{
 const template=document.createElement("template");template.innerHTML=html;
 function patch(parent,wanted){
  for(let i=0;i<wanted.length;i++){
   const next=wanted[i],old=parent.childNodes[i];
   if(!old){parent.appendChild(next.cloneNode(true));continue}
   if(old.nodeType!==next.nodeType||old.nodeName!==next.nodeName){old.replaceWith(next.cloneNode(true));continue}
   if(old.nodeType===3||old.nodeType===8){if(old.nodeValue!==next.nodeValue)old.nodeValue=next.nodeValue;continue}
   if(old.isEqualNode(next))continue;
   for(const a of Array.from(old.attributes))if(!next.hasAttribute(a.name))old.removeAttribute(a.name);
   for(const a of Array.from(next.attributes))if(old.getAttribute(a.name)!==a.value)old.setAttribute(a.name,a.value);
   patch(old,Array.from(next.childNodes));
   if(old.nodeName==="INPUT"){if(old.type==="checkbox")old.checked=next.checked;else if(old.value!==next.value)old.value=next.value}
   if(old.nodeName==="SELECT"&&old.value!==next.value)old.value=next.value;
  }
  while(parent.childNodes.length>wanted.length)parent.lastChild.remove();
 }
 patch(root,Array.from(template.content.childNodes));
};
