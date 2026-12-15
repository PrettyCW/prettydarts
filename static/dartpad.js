"use strict";
// Same keypad builder for X01 and exact-target practice.
window.PrettyDartPad=(button, mult, locked)=>{
 const nums=Array.from({length:20},(_,i)=>i+1);
 return '<div class="special">'+["25","BULL","MISS"].map(d=>button(d,"dart",d,"",locked)).join("")+'</div><div class="dart-grid">'+nums.map(n=>button(mult+n,"dart",mult+n,"",locked)).join("")+'</div><div class="mode-row">'+[["S","Single"],["D","Double"],["T","Triple"]].map(([m,l])=>button(l,"mult",m,mult===m?"selected":"",locked)).join("")+'</div>';
};
