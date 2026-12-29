// Local headless Chromium over an inherited pipe. No personal browser profile or debugging port.
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const dir=resolve('.runtime/chrome');
mkdirSync(dir,{recursive:true});
const chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless=new','--no-first-run','--no-default-browser-check','--disable-extensions',
  '--disable-background-networking','--disable-sync','--disable-component-update',
  '--disable-breakpad','--disable-crash-reporter','--disable-default-apps','--hide-scrollbars',
  '--user-data-dir='+dir+'/profile','--disk-cache-dir='+dir+'/cache','--remote-debugging-pipe','about:blank'
],{env:{HOME:dir,TMPDIR:dir,PATH:'/usr/bin:/bin:/usr/sbin:/sbin'},stdio:['ignore','ignore','ignore','pipe','pipe']});
let seq=0,buffer='',sessionId; const pending=new Map(),errors=[];
const timer=setTimeout(()=>{chrome.kill();console.error('Headless test timed out');process.exit(1)},45000);
chrome.on('exit',(code, signal)=>{
  for(const [,reject] of pending.values()) reject(Error('Chrome stopped: '+(signal||code)));
  pending.clear();
});
chrome.stdio[4].setEncoding('utf8');
chrome.stdio[4].on('data',s=>{
  buffer+=s;
  const parts=buffer.split('\0');buffer=parts.pop();
  for (const part of parts){
    const msg=JSON.parse(part);
    if (msg.method==='Runtime.exceptionThrown') errors.push('JS exception');
    if(msg.id && pending.has(msg.id)){
      const [res,rej]=pending.get(msg.id); pending.delete(msg.id);
      if(msg.error)rej(new Error(msg.error.message));else res(msg.result);
    }
  }
});
const send=(method,params={},sid=sessionId)=>new Promise((res,rej)=>{
  const id=++seq;pending.set(id,[res,rej]);
  chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId:sid})+'\0');
});
const run=async expression=>{
  const out=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
  if(out.exceptionDetails)throw Error(out.exceptionDetails.exception?.description||'browser error');
  return out.result.value;
};
const delay=ms=>new Promise(res=>setTimeout(res,ms));
async function until(expression) {
  for(let i=0;i<300;i++) {if(await run(expression))return;await delay(100)}
  throw Error('Browser check failed: '+expression);
}
async function size(width,height,mobile=false) {
  await send('Emulation.setDeviceMetricsOverride',{width,height,mobile,deviceScaleFactor:1});
  await delay(180);
  assert.equal(await run('document.documentElement.scrollWidth<=innerWidth'),true,'overflow '+width);
}
async function capture(name,full=false) {
  const params={format:'png',captureBeyondViewport:true};
  if(full) params.clip={x:0,y:0,width:await run('innerWidth'),height:await run('document.documentElement.scrollHeight'),scale:1};
  const {data}=await send('Page.captureScreenshot',params);
  writeFileSync('docs/'+name+'.png',Buffer.from(data,'base64'));
}
try{
  const {targetId}=await send('Target.createTarget',{url:'about:blank'});
  sessionId=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId;
  await send('Runtime.enable');await send('Page.enable');
  await size(1440,900);
  await send('Page.navigate',{url:'http://127.0.0.1:'+Number(process.argv[2]||8791)+'/'});
  await until("document.readyState==='complete' && document.querySelectorAll('#links .row').length===9 && document.querySelector('.avatar').naturalWidth>0");
  await until("document.querySelector('#refresh').getAttribute('aria-busy')==='false'");
  await delay(300);
  await capture('desktop');
  console.log('Desktop',await run("document.title+' / '+document.documentElement.scrollHeight+' px'"));
  await size(1280,720);await capture('laptop');
  for(const w of [1024,900,768,641,414,360,320]) await size(w,820,w<=414);
  await size(390,844,true);
  await capture('mobile',true);
  await run("document.querySelector('[data-stack=pipecat]').click()");
  await until("document.querySelector('[data-stack=pipecat]').getAttribute('aria-pressed')==='true' && document.querySelector('#links').textContent.includes('Smart Turn')");
  await run("document.querySelector('#micBtn').click();document.querySelector('summary').click();document.querySelector('[data-preset=fast_qa]').click()");
  assert.equal(await run("document.querySelector('#presetName').textContent==='快速问答' && document.querySelector('#micBtn').getAttribute('aria-pressed')==='true'"),true);
  await run("document.querySelector('summary').click()");
  await send('Runtime.evaluate',{expression:"document.querySelector('#call').click()",userGesture:true});
  await until("!document.querySelector('#pairBox').hidden || !document.querySelector('#callError').hidden");
  assert.equal(await run("document.querySelector('#interrupt').disabled && document.querySelector('#state').textContent==='待机' && !document.querySelector('#transcript').innerText.includes('Pipecat')"),true);
  await capture('preflight',true);
  await run("document.querySelector('[data-stack=livekit]').click()");
  await until("document.querySelector('#callError').hidden && document.querySelector('#context').textContent.includes('LiveKit')");
  await run("document.querySelector('#call').click()");
  await until("!document.querySelector('#callError').hidden && document.querySelector('#callError').textContent.includes('LiveKit')");
  await run("document.querySelector('#callError button').click();document.querySelector('#expand').click()");
  assert.equal(await run("document.querySelector('#expand').getAttribute('aria-expanded')==='true'"),true);
  assert.deepEqual(errors,[]);
  console.log('PASS · 10 widths, switch, strategy, mute preference, preflight and gating, captions, no JS exceptions');
} finally {
  clearTimeout(timer);
  chrome.stdio[3].write(JSON.stringify({id:++seq,method:'Browser.close'})+'\0');
  setTimeout(()=>{if(chrome.exitCode===null)chrome.kill()},2200).unref();
}
