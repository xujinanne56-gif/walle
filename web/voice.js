'use strict';
const $ = s => document.querySelector(s);
const all = s => Array.from(document.querySelectorAll(s));
const stacks = {livekit: 'LiveKit Agents', pipecat: 'Pipecat'};
const states = {idle: '待机', listening: '倾听', thinking: '思考', speaking: '说话'};
const icons = {web:'screen',gateway:'server',livekit:'livekit',pipecat:'pipecat',vad:'chip',
  livekit_turn:'chip',pipecat_turn:'chip',asr:'wave',llm:'chat',tts:'volume'};
const levels = {asr:'语音识别',llm:'语言模型',tts:'语音合成'};
const app = {framework:'pipecat', preset:'companion', muted:false, request:null, session:null, generation:0};
let statusTimer, refreshToken=0, data;
for (const line of all('.soundlines')) {
  for(let i=0;i<13;i++) line.append(document.createElement('i'));
}
function node(name, cls, text) {
  const n = document.createElement(name);
  if(cls) n.className=cls;
  if(text) n.textContent=text;
  return n;
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  const use = document.createElementNS(svg.namespaceURI,'use');
  use.setAttribute('href','#'+name); svg.setAttribute('aria-hidden','true'); svg.append(use);
  return svg;
}
function renderState(state) {
  if(!Object.prototype.hasOwnProperty.call(states,state)) return;
  if($('.stage').dataset.state===state) return;
  $('.stage').dataset.state=state;
  $('#state').textContent=states[state];
  $('.avatar').src='/walle.svg'+(state==='idle'?'':'#'+state);
}
function renderControls() {
  const busy = !!app.request, connected = !!app.session;
  const note = app.closing?'正在释放设备…':busy ? '正在连接语音服务…' : connected ? (app.muted?'通话中 · 已静音':'通话中') : app.muted ? '已设为静音开始' : '未开始通话';
  $('#context').textContent = stacks[app.framework]+' · '+note;
  $('#call').dataset.busy=String(busy);
  $('#call').dataset.active=String(connected);
  $('#call span').textContent=busy?'取消连接':connected?'结束通话':'开始通话';
  $('#call').disabled=!!app.closing||(!busy&&!connected&&!!data?.missing.length);
  $('#interrupt').disabled=!connected;
  for (const b of all('[data-stack]')) b.disabled=busy||connected||!!app.closing;
  $('#micBtn').setAttribute('aria-pressed',String(app.muted));
  $('#micBtn b').textContent=app.muted?'取消静音':'静音';
  $('#micBtn use').setAttribute('href',app.muted?'#mute':'#mic');
  for(const b of all('[data-stack]')) b.setAttribute('aria-pressed',String(app.framework===b.dataset.stack));
  for(const b of all('[data-preset]')) {
    b.setAttribute('aria-pressed',String(app.preset===b.dataset.preset));
    if (app.preset===b.dataset.preset) $('#presetName').textContent=b.textContent;
    b.disabled=busy||!!app.closing;
  }
  $('#micBtn').disabled=busy;
}
function showFailure(title, text) {
  $('#callError strong').textContent=title;
  $('#callError p').textContent=text;
  $('#callError').hidden=false;
}
function warning(title, missing=[]) {
  $('#warning').hidden=!title;
  $('#warning strong').textContent=title;
  $('#missing').replaceChildren(...missing.map(k=>node('code','',k)));
}
function renderLinks() {
  if(!data) return;
  const components=data.components;
  const groups=[['web','gateway'],['livekit','pipecat'],['vad',app.framework+'_turn'],['asr','llm','tts']];
  $('#links').replaceChildren();
  for(const keys of groups) {
    const group=node('div','group');
    for(const key of keys) {
      const c=components[key], row=node('div','row');
      const label=node('div','row-label');
      let title=c.label;
      if(key==='vad') title='本机 CPU · Silero VAD';
      if(key.endsWith('_turn')) title='话轮检测 · '+(key==='pipecat_turn'?'Smart Turn v3.2':'LiveKit 多语言');
      if(levels[key]) title+=' · '+levels[key];
      label.append(icon(icons[key]||'chip'),node('span','',title));
      const badge=node('span','badge',c.status);
      badge.dataset.result=c.status;
      row.title=c.reason; row.append(label,badge); group.append(row);
    }
    $('#links').append(group);
  }
  $('#reasons').replaceChildren();
  for (const [key,c] of Object.entries(components)) {
    const reason=node('p');
    reason.append(node('b','',c.label+' · '+c.status));
    if(c.model) reason.append(node('span','',c.model),node('br'));
    reason.append(document.createTextNode(c.reason));
    if(c.tested_at) reason.append(document.createTextNode(' · '+new Date(c.tested_at*1000).toLocaleString('zh-CN')));
    $('#reasons').append(reason);
  }
  warning(data.missing.length?'百炼未配置':'',data.missing);
  $('#refresh time').textContent=new Date(data.checked_at*1000).toLocaleTimeString('zh-CN',{hour12:false});
}
async function check(force=false) {
  const token=++refreshToken;
  clearTimeout(statusTimer);
  $('#refresh').setAttribute('aria-busy','true');
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),5000);
  try {
    const response=await fetch('/api/status'+(force?'?refresh=1':''),{cache:'no-store',signal:controller.signal});
    if(!response.ok) throw Error();
    const result=await response.json();
    if(token!==refreshToken) return;
    if(!data && result.pairing_required && typeof restorePairing==='function') restorePairing();
    data=result; renderLinks(); renderControls();
    if(!data.pairing_required || !window.PipecatAdapter)
      warning('当前网关尚未升级。请在项目目录运行 python3.11 -B ops/run_local.py --slot A，然后刷新。');
  } catch {
    if(token!==refreshToken) return;
    data=null;
    $('#links').replaceChildren(node('p','empty','本地服务未接通，无法获取链路状态'));
    $('#reasons').replaceChildren();
    $('#refresh time').textContent='';
    warning('请检查网关并重新检测');
  } finally {
    clearTimeout(timeout);
    if(token===refreshToken) {
      $('#refresh').setAttribute('aria-busy',String(!!data?.probing));
      statusTimer=setTimeout(()=>check(),data?.probing?1400:30000);
    }
  }
}
for(const b of all('[data-motion]')) b.onclick=()=>{
  const state=b.dataset.motion;
  $('#previewBot').src='/walle.svg'+(state==='idle'?'':'#'+state);
  $('#previewBot').alt='瓦力'+states[state]+'动画预览';
  for(const item of all('[data-motion]')) item.setAttribute('aria-pressed',String(item===b));
};
for(const b of all('[data-stack]')) b.onclick=()=>{
  if(app.framework===b.dataset.stack||app.session||app.request||app.closing) return;
  app.framework=b.dataset.stack; $('#callError').hidden=true; $('#pairBox').hidden=true;
  $('#pairCode').value='';
  renderControls(); renderLinks(); check();
};
for(const b of all('[data-preset]')) b.onclick=async()=>{
  try {
    if(app.session) await app.session.sendControl({type:'policy.set',payload:{preset:b.dataset.preset}});
    app.preset=b.dataset.preset; renderControls();
  } catch(err) {showFailure('策略暂未切换',err.message);}
};
$('#micBtn').onclick=async()=>{
  const muted=!app.muted;
  $('#micBtn').disabled=true;
  try {
    if(app.session) await app.session.setMuted(muted);
    app.muted=muted;
  } catch(err) {
    app.muted=true; showFailure('已关闭麦克风',err.message);
  } finally {renderControls();}
};
$('#interrupt').onclick=async()=>{
  const current=app.session;
  if(!current) return;
  current.playout.stop();
  renderState('listening');
  try {await current.sendControl({type:'interrupt.request'});}
  catch(err){if(current===app.session){showFailure('未确认打断，已结束通话',err.message);closeSafely('error');}}
};
$('#call').onclick=()=>{
  if(app.request||app.session) return closeSafely('end');
  if(!window.PipecatAdapter || !data?.pairing_required || typeof start!=='function') {
    showFailure(stacks[app.framework]+' 暂时无法通话','网关仍在运行旧版或服务未就绪。请在 Mac 上重启 8791 后刷新。');
    return;
  }
  start();
};
$('#pairBtn').onclick=()=>pair();
$('#pairCode').onkeydown=e=>{if(e.key==='Enter') pair();};
$('#callError button').onclick=()=>$('#callError').hidden=true;
$('#refresh').onclick=()=>check(true);
$('#expand').onclick=()=>{
  const expanded=$('.captions').classList.toggle('expanded');
  $('#expand').setAttribute('aria-expanded',String(expanded));
  $('#expand').setAttribute('aria-label',expanded?'收起实时字幕':'展开实时字幕');
};
function suspend() {
  $('#pairCode').value='';
  if(app.session||app.request) closeSafely('background');
}
document.addEventListener('visibilitychange',()=>{if(document.hidden) suspend();});
window.addEventListener('pagehide',()=>{clearTimeout(statusTimer);suspend();});
window.addEventListener('pageshow',()=>check());
renderControls();
