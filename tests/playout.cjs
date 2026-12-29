// Deterministic render quanta and device clocks, no browser, mic or speakers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
let Processor, meter, ctx, blocked = false;
const env = {
  sampleRate: 48000, currentFrame: 0, document: {hidden: false},
  AudioWorkletProcessor: class { constructor(){this.port = {postMessage: data => meter.port.onmessage?.({data})};} },
  registerProcessor: (_, ctor) => { Processor = ctor; },
  MediaStream: class { constructor(tracks){this.tracks=tracks;} },
  AudioWorkletNode: class {
    constructor(){ meter = this; this.port={}; this.processor = new Processor(); }
    connect(dest){ assert.equal(dest,ctx.destination); this.live=true; }
    disconnect(){ this.live=false; }
  },
  AudioContext: class {
    constructor(){
      ctx=this; this.sampleRate=48000; this.destination={}; this.state='suspended';
      this.currentTime=0; this.lower=0; this.baseLatency=.01; this.outputLatency=.02;
      this.audioWorklet = {addModule: async path => assert.equal(path,'/meter.js')};
    }
    async resume(){ if(blocked) throw Error('blocked'); this.state='running'; }
    async close(){ this.state='closed'; }
    getOutputTimestamp(){ return {contextTime:this.lower}; }
    createMediaStreamSource(stream){
      assert.equal(stream.tracks.length,1);
      return {connect: node => assert.equal(node, meter), disconnect(){}};
    }
  }
};
env.window=env;
vm.createContext(env);
for (const name of ['meter','playout']) vm.runInContext(fs.readFileSync('web/'+name+'.js','utf8'),env);
let receipts=[],problems=[],levels=[];
const make = () => new env.Playout({onAck:(turn,p)=>receipts.push([turn,p]),
  onProblem:message=>problems.push(message), onLevel:(s,v)=>levels.push([s,v])});
const track={kind:'audio',enabled:true,muted:false,readyState:'live'};
const energy=[42,58,75,76,61,44,53,56,67,79,84,65,43,47,70,66,78,66,49,53,72,65,58,61,56,72,80,73,56,48];
function mapping(id=1, bins=energy){
  return {output_id:'a',segment_id:id,samples:bins.length*480,energy:bins,alignment:'segment'};
}
function render(bins,advance=true){
  for (const level of bins){
    const wave = new Float32Array(960).fill(level ? 10**((level-100)/20):0);
    for(let k=0;k<960;k+=128){
      const input=wave.subarray(k,k+128), output=new Float32Array(input.length);
      ctx.currentTime=(env.currentFrame+input.length)/48000;
      if(advance)ctx.lower=ctx.currentTime-.02;
      meter.processor.process([[input]],[[output]]);
      assert.deepEqual(output,input);
      env.currentFrame+=input.length;
    }
  }
}
const settle = () => new Promise(resolve=>setImmediate(resolve));
(async()=>{
  blocked=true;
  const denied=make();
  await assert.rejects(denied.unlock());
  await denied.close();
  blocked=false;

  const p=make(); await p.unlock(); p.attach(track);
  render(energy,false);
  p.segment(1,mapping());
  await settle();
  assert.equal(receipts.length,0,'context rendered ahead of device');
  render(Array(15).fill(0)); await settle();
  assert.equal(receipts.length,1,'late metadata still matches delivered audio');
  assert.equal(receipts[0][0],1);
  assert.equal(receipts[0][1].played_samples_24k,energy.length*480);
  assert.equal(receipts[0][1].complete,true);
  assert.ok(levels.some(([s,v])=>s&&v>0));
  p.segment(1,mapping());
  p.segment(1,mapping(2));
  render(energy.slice(0,15));
  p.stop();
  assert.equal(meter.live,false);
  await settle(); assert.equal(receipts.length,1,'no prefix guess for interrupted segment');
  p.resume();
  p.segment(2,{...mapping(), output_id:'b'});
  render(Array(180).fill(0)); await settle();
  assert.equal(receipts.length,1,'silence cannot match');
  assert.ok(problems.some(m=>m.includes('未确认')));
  p.stop();p.resume();
  p.segment(3,{...mapping(),output_id:'c'});
  env.document.hidden=true;render(energy);env.document.hidden=false;
  render(Array(20).fill(0));await settle();
  assert.equal(receipts.length,1,'hidden freeze');
  await p.close();
  assert.equal(ctx.state,'closed');

  const q=make(); await q.unlock();
  let losses=0;
  q.attach(track,{getStats:async()=>new Map([['rx',{type:'inbound-rtp',kind:'audio',packetsLost:losses,concealedSamples:0}]])});
  await settle(); q.segment(1,mapping()); losses=1;
  render(energy.concat(Array(15).fill(0)));await settle();
  assert.equal(receipts.length,1,'packet loss invalidates segment');
  await q.close();
  const r=make(); await r.unlock(); r.attach(track);
  r.segment(1,mapping());
  r.segment(1,mapping(2));
  render(energy.concat(Array(15).fill(0))); await settle();
  assert.equal(receipts.length,2,'one render cannot confirm two equal segments');
  render(energy.concat(Array(15).fill(0))); await settle();
  assert.equal(receipts.length,3,'second actual render may confirm second segment');
  await r.close();

  const late=make(); await late.unlock(); late.attach(track);
  render(energy.concat(Array(15).fill(0),energy,Array(15).fill(0)));
  late.segment(1,mapping()); await settle();
  assert.equal(receipts.length,3,'ambiguous late duplicate match cannot confirm a segment');
  await late.close();
  console.log('OK');
})().catch(err=>{ console.error(err);process.exitCode=1; });
