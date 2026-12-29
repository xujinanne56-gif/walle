(() => {
  'use strict';
  const MAX_BINS = 6000; // 30 s rolling window. Store energies only.
  const zeros = () => {};
  const db = power => Math.max(0, Math.min(100, Math.round(100 + 10 * Math.log10(Math.max(1e-10, power)))));

  // Match source and output 20 ms envelopes at 5 ms offsets. A constant tone,
  // silence, a large unexplained dropout or a weak match cannot prove delivery.
  function matchError(history, start, source) {
    let sx=0, sy=0, xx=0, yy=0, xy=0, error=0, voiced=0;
    for (let i=0; i<source.length; i++) {
      const x = Math.max(35,source[i]);
      const at = start + 4*i;
      let power = 0;
      for (let j=0; j<4; j++) {
        const p = history[at+j];
        if (p < 0) return Infinity;
        power += p;
      }
      const y = Math.max(35,db(power/4));
      if (x > 55) {
        if (y < 40) return Infinity;
        voiced++;
      }
      sx+=x; sy+=y; xx+=x*x; yy+=y*y; xy+=x*y; error+=Math.abs(x-y);
    }
    const n=source.length, vx=n*xx-sx*sx, vy=n*yy-sy*sy;
    return voiced >= 10 && vx > 16*n*n && vy > 12*n*n && error < 7*n &&
      n*xy-sx*sy > .82*Math.sqrt(vx*vy) ? error : Infinity;
  }

  async function counters(receiver) {
    if (!receiver) return 'unavailable';
    try {
      const stats = await receiver.getStats();
      for (const record of stats.values()) {
        if (record.type === 'inbound-rtp' && record.kind !== 'video' &&
            Number.isFinite(record.packetsLost)) {
          return [record.ssrc,record.packetsLost,record.concealedSamples].join('/');
        }
      }
    } catch {} // Missing stats cannot certify continuity.
    return null;
  }

  class Playout {
    constructor({onLevel=zeros,onAck=zeros,onProblem=zeros}={}) {
      this.onLevel=onLevel; this.onAck=onAck; this.onProblem=onProblem;
      this.epoch=0; this.history=[]; this.pending=[];
      this.active=false; this.closed=false; this.lastTurn=0; this.retired=0;
      this.invalidate=()=>{ if (this.active) this.stop(); };
      this.onMute=()=>{ if(this.active && this.pending.length) this.unknown(); };
    }

    async unlock() {
      if (this.ctx || this.closed) throw Error('播放出口已关闭或已开启');
      const Audio = window.AudioContext || window.webkitAudioContext;
      if (!Audio) throw Error('当前浏览器不支持 Web Audio');
      const ctx=this.ctx=new Audio({latencyHint:'interactive'});
      try {
        const resume=ctx.resume();
        await Promise.all([resume,ctx.audioWorklet.addModule('/meter.js')]);
        if (ctx.state!=='running' || this.closed) throw Error();
      } catch {
        await this.close();
        throw Error('扬声器未解锁，请允许播放音频后重新开始');
      }
      ctx.onstatechange=()=>{ if(ctx.state!=='running') this.invalidate(); };
      ctx.onsinkchange=this.invalidate;
      this.onVisibility=()=>{ if(document.hidden) this.invalidate(); };
      document.addEventListener?.('visibilitychange',this.onVisibility);
    }

    attach(track,receiver) {
      if (this.track || this.closed || track.kind!=='audio') throw Error('远端音轨无效或重复');
      this.track=track; this.receiver=receiver;
      track.addEventListener?.('ended',this.invalidate);
      track.addEventListener?.('mute',this.onMute);
      this.source=this.ctx.createMediaStreamSource(new MediaStream([track]));
      this.resume();
    }

    resume() {
      if (this.active || !this.source || this.closed || this.ctx.state!=='running' || document.hidden) return;
      const ctx=this.ctx, epoch=++this.epoch;
      this.active=true; this.initialSilence=0; this.end=0; this.floor=0; this.levels=[]; this.hold=0;
      this.before=counters(this.receiver);
      const meter=this.meter=new AudioWorkletNode(ctx,'walle-meter',{
        numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],channelCount:1,channelCountMode:'explicit'
      });
      meter.port.onmessage=({data})=>{ if(epoch===this.epoch) this.render(data); };
      meter.onprocessorerror=this.invalidate;
      this.source.connect(meter);
      meter.connect(ctx.destination);
    }

    segment(turn,p) {
      if (!this.active || turn<=this.retired || turn<this.lastTurn || !p?.output_id || !Number.isInteger(p.segment_id)) return;
      if (turn>this.lastTurn) {
        if (this.pending.length) this.unknown();
        this.lastTurn=turn; this.output=p.output_id; this.lastSegment=0;
      }
      if (p.output_id!==this.output || p.segment_id<=this.lastSegment) return;
      if (p.segment_id!==this.lastSegment+1 || p.alignment!=='segment' || !Number.isSafeInteger(p.samples) ||
          !Array.isArray(p.energy) || p.energy.length<16 || p.energy.length>1200 ||
          Math.ceil(p.samples/480)!==p.energy.length ||
          !p.energy.every(x=>Number.isInteger(x) && x>=0 && x<=100) || this.pending.length>=16) {
        this.unknown();
        return;
      }
      this.lastSegment=p.segment_id;
      this.pending.push({turn,p,from:this.floor,deadline:this.floor+this.history.length+4*p.energy.length+400});
      this.check();
    }

    render({end,bins}) {
      const ctx=this.ctx, rate=ctx.sampleRate;
      if (document.hidden || ctx.state!=='running' || this.track.readyState==='ended') {
        this.stop(); return;
      }
      if (this.end && Math.abs(end-this.end-rate/50)>1) this.unknown();
      this.end=end;
      if (this.track.muted || !this.track.enabled) bins=[-1,-1,-1,-1];
      this.history.push(...bins);
      if (this.history.length>MAX_BINS) {
        this.history.splice(0,4); this.floor+=4;
      }
      const level=db(Math.max(0,bins.reduce((a,b)=>a+b,0)/4));
      // ontrack can precede the first stats report. Refresh only before sound begins.
      if (level>24 || this.pending.length) this.initialSilence=null;
      if (this.initialSilence!==null && ++this.initialSilence%25===1) this.before=counters(this.receiver);
      this.levels.push({end,level});
      if (this.levels.length>100) this.levels.shift();
      // Evidence comes from the device clock plus a conservative latency margin.
      // currentTime alone can lead the physical output and never certifies a receipt.
      const stamp=ctx.getOutputTimestamp?.().contextTime;
      const delayed=ctx.currentTime-(ctx.baseLatency||0)-(ctx.outputLatency||0)-.04;
      this.delivered=Number.isFinite(stamp)?Math.min(stamp,delayed)*rate:0;
      const visual=Number.isFinite(stamp)?this.delivered:delayed*rate;
      while (this.levels.length && this.levels[0].end<=visual) {
        const {level:v}=this.levels.shift();
        this.hold=v>47?6:Math.max(0,this.hold-1);
        this.onLevel(this.hold>0,Math.max(0,(v-40)/60));
      }
      this.check();
    }

    check() {
      const head=this.pending[0];
      if (!head || this.checking || !this.active || !this.end) return;
      const {p}=head, n=p.energy.length*4, tip=this.floor+this.history.length;
      const behind=Math.ceil(Math.max(0,this.end-this.delivered)*200/this.ctx.sampleRate);
      const limit=tip-behind-n;
      head.from=Math.max(head.from,this.floor);
      // Wait for one extra window, then refine the offset. Two disjoint
      // matches in a late mapping cannot identify one particular rendition.
      for (;head.from<=limit-4;head.from++) {
        let best=head.from, error=matchError(this.history,best-this.floor,p.energy);
        if (!Number.isFinite(error)) continue;
        for (let i=head.from+1;i<=limit;i++) {
          const alt=matchError(this.history,i-this.floor,p.energy);
          if (!Number.isFinite(alt)) continue;
          if (i-head.from>4) { this.unknown(); return; }
          if (alt<error) { error=alt; best=i; }
        }
        this.verify(head,best+n);
        return;
      }
      if (tip>=head.deadline) this.unknown();
    }

    async verify(head,boundary) {
      this.checking=true;
      const epoch=this.epoch;
      const next=counters(this.receiver);
      const [a,b]=await Promise.all([this.before,next]);
      if (epoch!==this.epoch || head!==this.pending[0]) return;
      this.checking=false;
      if (!a || a!==b || this.ctx.state!=='running' || document.hidden || this.track.muted) {
        this.unknown();return;
      }
      this.before=next;
      this.history.splice(0,Math.max(0,boundary-this.floor));
      this.floor=Math.max(this.floor,boundary);
      this.pending.shift();
      const {turn,p}=head;
      this.onAck(turn,{output_id:p.output_id,segment_id:p.segment_id,played_samples_24k:p.samples,
                        alignment:'segment',complete:true});
      this.check();
    }

    unknown() {
      this.retired=this.lastTurn;
      this.pending=[]; this.history=[]; this.floor=0; this.checking=false;
      this.before=counters(this.receiver);
      this.onProblem('播放进度未确认，仅保留已确认的完整句。');
    }

    stop() {
      this.active=false; this.epoch++; this.retired=this.lastTurn;
      if(this.meter){
        this.meter.port.onmessage=null;
        this.meter.disconnect(); this.source.disconnect();
        this.meter.port.close?.(); this.meter=null;
      }
      if (this.pending.length) this.onProblem('播放进度未确认，仅保留已确认的完整句。');
      this.pending=[]; this.history=[]; this.levels=[]; this.checking=false;
      this.onLevel(false,0);
    }

    async close() {
      if (this.closed) return;
      this.closed=true; this.stop();
      this.track?.removeEventListener?.('ended',this.invalidate);
      this.track?.removeEventListener?.('mute',this.onMute);
      document.removeEventListener?.('visibilitychange',this.onVisibility);
      this.source=null; this.track=null; this.receiver=null;
      if (this.ctx) {
        this.ctx.onstatechange=null; this.ctx.onsinkchange=null;
        if(this.ctx.state!=='closed') await this.ctx.close();
      }
    }
  }
  window.Playout=Playout;
})();
