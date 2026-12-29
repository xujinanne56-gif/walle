// In-process contract doubles. No network, audio samples or product code paths for test data.
const test = require('node:test');
const assert = require('node:assert/strict');
global.window = global;
require('../web/adapters/pipecat.js');

const options = {framework:'pipecat', muted:false, preset:'companion'};
const sid = 'a'.repeat(32);
const tick = () => new Promise(resolve => setImmediate(resolve));
const track = () => ({kind:'audio', enabled:true, stopped:false, stop(){this.stopped = true;}});
const stream = mic => ({getTracks:()=>[mic], getAudioTracks:()=>[mic]});

function setup({deny=false, preflight=false, holdMic, paused=false, closeLater=false}={}) {
  const calls = [], sent = [], events = [];
  const mic = track(), remote = track(), receiver = {};
  let reads = 0, seq = 0;
  const emit = (type, payload={}, turn_id=0, fields={}) => channel.onmessage?.({data:JSON.stringify({
    v:1,session_id:sid,seq:++seq,ts_ms:seq,type,turn_id,payload,...fields,
  })});
  const channel = {
    readyState:'connecting', bufferedAmount:0,
    send(message) {
      if (message.startsWith('ping')) return;
      const m = JSON.parse(message);
      sent.push(m);
      if (m.type==='playback.ack') return;
      queueMicrotask(()=>emit('control.ack',{request_id:m.payload.request_id}));
    },
    close() { this.readyState='closed'; }
  };
  Object.defineProperty(globalThis,'navigator',{configurable:true, value:{mediaDevices:{
    async getUserMedia(request) {
      reads++;
      assert.equal(request.video,false);
      for (const k of ['echoCancellation','noiseSuppression','autoGainControl']) assert.equal(request.audio[k],true);
      assert.equal(calls[0].path,'sessions');
      if (deny) throw new DOMException('denied','NotAllowedError');
      return holdMic || stream(mic);
    }
  }}});
  global.RTCPeerConnection = class {
    constructor({iceServers}) {assert.deepEqual(iceServers,[]); this.iceGatheringState='complete';}
    addTrack(t) {assert.equal(t,mic); assert.equal(t.enabled,false);}
    createDataChannel(label, opts) {assert.equal(opts.ordered,true); return channel;}
    async createOffer(){return {type:'offer',sdp:'local-sdp'};}
    async setLocalDescription(d){this.localDescription=d;}
    async setRemoteDescription(d){
      assert.equal(d.type,'answer');
      this.ontrack({track:remote, receiver});
      channel.readyState='open'; channel.onopen();
      if (!paused) emit('session.ready',{framework:'pipecat',preset:'companion', history_revision:0});
    }
    close(){ this.closed=true; }
  };
  const api = async (path, body) => {
    calls.push({path,body});
    if (path==='sessions') {
      if (preflight) throw Error('网关拒绝');
      return {session_id:sid,protocol_version:1,transport:'pipecat',history_revision:0};
    }
    if (path==='sessions/'+sid+'/offer') {
      assert.deepEqual(body,{type:'offer',sdp:'local-sdp'});
      return {type:'answer', sdp:'remote-sdp', pc_id:'test'};
    }
    if (path.endsWith('/close')) {
      assert.ok(!reads || holdMic || deny || mic.stopped);
      assert.ok(playout.closed);
      return {closed:!closeLater};
    }
    if (path.endsWith('/status')) return {closed:true};
    throw Error('Unexpected route');
  };
  const playout = {
    attach(t,r){assert.equal(t,remote);assert.equal(r,receiver);this.attached=true;},
    stop(){this.stopped=true;}, close(){this.closed=true;}
  };
  const a = new PipecatAdapter({api,playout});
  a.onEvent(e=>events.push(e));
  return {a,calls,sent,events,mic,remote,channel,emit,playout,reads:()=>reads};
}

test('refused preflight does not take the microphone', async()=>{
  const f=setup({preflight:true});
  await assert.rejects(f.a.connect(options),/网关拒绝/);
  assert.equal(f.reads(),0);
  assert.equal(f.calls.length,1);
});
test('denial closes reserved lease and explains permission recovery', async()=>{
  const f=setup({deny:true});
  await assert.rejects(f.a.connect(options),/麦克风/);
  assert.equal(f.calls.at(-1).path,'sessions/'+sid+'/close');
});
test('cancellation stops even a late microphone and never sends an offer',async()=>{
  let give;
  const f=setup({holdMic:new Promise(resolve=>give=resolve)});
  const ctrl=new AbortController();
  const connecting=f.a.connect({...options,signal:ctrl.signal});
  await tick();
  ctrl.abort();
  await assert.rejects(connecting);
  give(stream(f.mic)); await tick();
  assert.ok(f.mic.stopped);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/offer')).length,0);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/close')).length,1);
});
test('ready requires media plus session.ready, mic stays off meanwhile',async t=>{
  const f=setup({paused:true}); t.after(()=>f.a.disconnect('end'));
  let ready=false;
  const connecting=f.a.connect(options).then(()=>ready=true);
  await tick();
  assert.ok(f.playout.attached); assert.equal(ready,false); assert.equal(f.mic.enabled,false);
  f.emit('session.ready',{framework:'pipecat',preset:'companion',history_revision:0});
  await connecting;
  assert.equal(f.mic.enabled,true);
});
test('mute ack, sequence, late output suppression and idempotent close',async t=>{
  const f=setup({closeLater:true}); t.after(()=>f.a.disconnect('end'));
  await f.a.connect({...options,muted:true});
  assert.equal(f.mic.enabled,false);
  const unmuting=f.a.setMuted(false);
  assert.equal(f.mic.enabled,false);
  await unmuting; assert.equal(f.mic.enabled,true);
  const muting=f.a.setMuted(true);
  assert.equal(f.mic.enabled,false); await muting;
  f.emit('turn.end',{},1);
  f.emit('assistant.delta',{output_id:'x',text:'前'},1);
  assert.equal(f.a.outputId,'x'); assert.equal(f.a.turn,1);
  const ack={output_id:'x',segment_id:1,played_samples_24k:480,complete:true,alignment:'segment'};
  await f.a.sendControl({type:'playback.ack',payload:ack});
  assert.deepEqual(f.sent.at(-1).payload,ack);
  f.emit('playback.stop',{output_id:'x'},1);
  f.emit('assistant.delta',{output_id:'x',text:'后'},1);
  assert.equal(f.events.filter(e=>e.type==='assistant.delta').length,1);
  assert.deepEqual(f.sent.map(x=>x.seq),f.sent.map((_,i)=>i+1));
  await assert.rejects(f.a.sendControl({type:'other'}));
  const results=await Promise.all([f.a.disconnect('end'),f.a.disconnect('end')]);
  assert.ok(results.every(r=>r.closed)); assert.ok(f.remote.stopped); assert.ok(f.mic.stopped);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/close')).length,1);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/status')).length,1);
});
test('a reliable channel gap fails closed',async t=>{
  const f=setup(); t.after(()=>f.a.disconnect('error'));
  await f.a.connect(options);
  f.emit('assistant.delta',{output_id:'x'},1,{seq:500});
  await tick();
  assert.ok(f.events.some(e=>e.type==='error' && e.payload.fatal));
  assert.ok(f.mic.stopped); assert.ok(f.playout.closed);
});
test('a suspended playback graph rejects the session before unmuting',async t=>{
  const f=setup(); t.after(()=>f.a.disconnect('end'));
  f.playout.active=false;
  await assert.rejects(f.a.connect(options),/播放/);
  assert.ok(f.mic.stopped && !f.mic.enabled && f.playout.closed);
});
test('unsubscribe, old session, native signalling and duplicate events are isolated',async t=>{
  const f=setup(); t.after(()=>f.a.disconnect('end'));
  let called=0;
  const remove=f.a.onEvent(()=>called++);
  remove();
  await f.a.connect(options);
  const start=f.events.length;
  f.channel.onmessage({data:'{"type":"signalling","message":{"type":"peerLeft"}}'});
  f.channel.onmessage({data:'{"session_id":"previous","seq":50}'});
  f.channel.onmessage({data:JSON.stringify(f.events.at(-1))});
  assert.equal(called,0); assert.equal(f.events.length,start); assert.equal(f.mic.enabled,true);
});
test('a failed audio graph teardown cannot leak capture or the lease',async()=>{
  const f=setup();
  await f.a.connect(options);
  f.playout.stop=()=>{throw Error('Audio graph disposed');};
  const result=await f.a.disconnect('end');
  assert.ok(result.closed && f.mic.stopped && f.remote.stopped);
});
