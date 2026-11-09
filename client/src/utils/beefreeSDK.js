let pending;
// One bounded SDK load per document; a failed attempt can be retried.
export function loadBeefreeSDK(){
 if(window.BeePlugin && typeof window.BeePlugin.create==='function')return Promise.resolve(window.BeePlugin);
 if(pending)return pending;
 pending=new Promise((resolve,reject)=>{
  const script=document.createElement('script');script.src='https://app-rsrc.getbee.io/plugin/BeePlugin.js';script.async=true;
  const finish=error=>{clearTimeout(timer);script.onload=script.onerror=null;pending=null;
   if(error){if(script.parentNode)script.parentNode.removeChild(script);reject(new Error('The email editor could not be loaded. Check your connection and retry.'));}
   else resolve(window.BeePlugin);
  };
  const timer=setTimeout(()=>finish(true),15000);
  script.onload=()=>finish(!(window.BeePlugin && typeof window.BeePlugin.create==='function'));
  script.onerror=()=>finish(true);document.head.appendChild(script);
 });
 return pending;
}
