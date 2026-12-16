"use strict";
(()=>{
const me=document.currentScript.dataset;
// Accounts start on UTC; adopt the device's zone so week/month filters match the calendar.
const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
if(me.zone==="UTC"&&zone&&zone!=="UTC")fetch(me.base+"/api/timezone",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":me.csrf},body:JSON.stringify({timezone:zone})}).catch(()=>{});
// Keep the screen on while a game is being scored.
let lock=null,asking=false;
async function sync(){
 const wanted=!!document.querySelector(".scoring")&&document.visibilityState==="visible";
 if(asking||!navigator.wakeLock)return;
 asking=true;
 try{if(wanted&&(!lock||lock.released))lock=await navigator.wakeLock.request("screen");else if(!wanted&&lock){await lock.release();lock=null}}catch(_){}
 asking=false;
}
new MutationObserver(sync).observe(document.querySelector("main"),{childList:true,subtree:true});
document.addEventListener("visibilitychange",sync);sync();
})();
