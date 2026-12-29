/* One adapter instance owns one lease, one microphone and one remote audio track. */
(() => {
  'use strict';
  const id = () => crypto.randomUUID();
  const uint = n => Number.isSafeInteger(n) && n >= 0;
  const controls = new Set(['mic.set','policy.set','interrupt.request','state.sync',
                            'history.clear','playback.ack','playback.blocked']);
  const events = new Set(('session.ready session.closed control.ack error state.snapshot ' +
    'speech.start speech.hold turn.end state.changed asr.partial asr.final assistant.delta ' +
    'assistant.done playback.segment playback.stop turn.interrupted motion tool.status metrics').split(' '));
  const bytes = value => new TextEncoder().encode(value).byteLength;
  const wait = ms => new Promise(resolve => setTimeout(resolve,ms));
  const cancelled = () => new DOMException('连接已取消','AbortError');

  class PipecatAdapter {
    constructor({api,playout}) {
      this.api = api;
      this.playout = playout;
      this.listeners = new Set();
      this.requests = new Map();
      this.sent = this.seq = this.lastMs = this.turn = 0;
      this.outputId = '';
      this.rejected = new Set();
      this.controller = new AbortController();
    }

    onEvent(handler) {
      this.listeners.add(handler);
      return () => this.listeners.delete(handler);
    }

    emit(event) {
      for (const handler of this.listeners) handler(event);
    }

    fail(message) {
      if (this.closed) return;
      const error = new Error(message);
      this.controller.abort(error);
      this.emit({type:'error',payload:{message,fatal:true}});
      this.disconnect('error').catch(()=>{}); // UI may also await this same close.
    }

    async connect(options) {
      if (this.closed || this.started !== undefined) throw Error('请重新建立连接');
      this.started = performance.now();
      const {signal} = options;
      const internal = this.controller.signal;
      const abort = () => this.controller.abort(cancelled());
      const timeout = setTimeout(()=>this.controller.abort(Error('语音连接超时，请检查权限和本机服务')),45000);
      const interrupted = new Promise((_, reject) => {
        internal.addEventListener('abort',()=>reject(internal.reason || cancelled()),{once:true});
      });
      try {
        if (signal?.aborted) throw cancelled();
        signal?.addEventListener('abort',abort,{once:true});
        await Promise.race([this.establish(options),interrupted]);
        this.assertOpen();
        if (this.playout.active===false) throw Error('播放出口未就绪，请允许浏览器播放音频后重试');
        this.ready = true;
        this.mic.enabled = !options.muted;
        return this;
      } catch (error) {
        await this.disconnect('error');
        throw error;
      } finally {
        clearTimeout(timeout);
        signal?.removeEventListener('abort',abort);
      }
    }

    assertOpen() {
      if (this.closed || this.controller.signal.aborted) throw cancelled();
    }

    async establish({framework,preset,muted,handoff_id}) {
      if (framework!=='pipecat') throw Error('当前适配器仅支持 Pipecat');
      const body = {framework,preset,muted,request_id:id()};
      if (handoff_id) body.handoff_id=handoff_id;
      // Finish reservation even if the UI cancels, so that close can release its exact sid.
      this.reservation = this.api('sessions',body,AbortSignal.timeout(10000)).then(result => {
        this.sid = result.session_id;
        return result;
      });
      const lease = await this.reservation;
      this.assertOpen();
      if (!this.sid || lease.protocol_version!==1 || lease.transport!==framework)
        throw Error('语音协议不匹配，请刷新页面');
      this.beat = setInterval(()=>this.heartbeat(),5000);
      if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection)
        throw Error('浏览器无法访问麦克风或 WebRTC，请使用本机地址和支持语音的浏览器');
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1},
          video:false,
        });
      } catch (error) {
        if (error.name==='NotAllowedError')
          throw Error('麦克风权限被拒绝，请在浏览器网站设置和系统隐私设置中允许麦克风后重试');
        throw Error('无法打开麦克风，请检查输入设备是否可用');
      }
      if (this.closed || this.controller.signal.aborted) {
        stream.getTracks().forEach(t=>t.stop());
        throw cancelled();
      }
      this.stream = stream;
      this.mic = stream.getAudioTracks()[0];
      if (!this.mic) throw Error('没有可用的麦克风音轨');
      this.mic.enabled = false;
      this.mic.onended = ()=>this.fail('麦克风连接已断开');
      const pc = this.pc = new RTCPeerConnection({iceServers:[]});
      pc.addTrack(this.mic,stream);
      const dc = this.dc = pc.createDataChannel('walle',{ordered:true});
      const ready = new Promise(resolve=>{ this.signalReady = resolve; });
      const attached = new Promise(resolve=>{
        pc.ontrack = event => {
          if (this.closed || this.remote || event.track.kind!=='audio') {
            event.track.stop();
            return;
          }
          this.remote = event.track;
          this.remote.onended = ()=>this.fail('远端语音轨已断开');
          Promise.resolve().then(()=>{
            this.assertOpen();
            return this.playout.attach(event.track,event.receiver);
          }).then(resolve,()=>this.fail('浏览器未允许播放，请重新点击开始通话'));
        };
      });
      pc.onconnectionstatechange = ()=>{
        if (['failed','disconnected','closed'].includes(pc.connectionState))
          this.fail('WebRTC 连接已断开，请重新开始');
      };
      dc.onclose = dc.onerror = ()=>this.fail('语音控制通道已断开');
      dc.onmessage = ({data}) => {
        try { this.receive(data); }
        catch { this.fail('语音事件无法对齐，已停止播放，请重新开始'); }
      };
      const opened = new Promise(resolve=>{
        dc.onopen = () => {
          if (this.closed) return;
          // Native SmallWebRTC liveness pings are separate from numbered application messages.
          this.ping = setInterval(()=>{
            try { dc.send('ping:'+Math.round(performance.now())); }
            catch { this.fail('语音控制通道已断开'); }
          },1500);
          this.sendControl({type:'state.sync',turn_id:0,payload:{
            last_event_seq:this.seq,history_revision:lease.history_revision || 0,
          }}).catch(()=>this.fail('无法同步语音状态'));
          resolve();
        };
      });
      const offer = await pc.createOffer();
      this.assertOpen();
      await pc.setLocalDescription(offer);
      this.assertOpen();
      if (pc.iceGatheringState!=='complete') {
        await new Promise(resolve=>{
          pc.onicegatheringstatechange = ()=>{
            if (pc.iceGatheringState==='complete') resolve();
          };
        });
      }
      this.assertOpen();
      const {type,sdp} = pc.localDescription;
      const answer = await this.api(this.path('offer'),{type,sdp},this.controller.signal);
      this.assertOpen();
      await pc.setRemoteDescription({type:answer.type,sdp:answer.sdp});
      await Promise.all([opened,attached,ready]);
    }

    path(action) { return 'sessions/'+this.sid+'/'+action; }

    async heartbeat() {
      if (this.closed || this.renewing) return;
      this.renewing=true;
      try {
        await this.api(this.path('heartbeat'),{request_id:id(),last_event_seq:this.seq},
                       AbortSignal.timeout(4500));
      } catch { this.fail('无法续约，已停止通话，请检查本机网关'); }
      finally { this.renewing=false; }
    }

    receive(data) {
      if (this.closed) return;
      if (typeof data!=='string' || bytes(data)>16384) throw Error();
      const msg=JSON.parse(data);
      if (msg.type==='signalling' || msg.session_id!==this.sid) return;
      const {type,payload,seq,turn_id:turn,ts_ms:stamp}=msg;
      if (msg.v!==1 || !events.has(type) || !uint(seq) || !uint(turn) || !uint(stamp)
          || !payload || typeof payload!=='object' || Array.isArray(payload)
          || Object.keys(msg).length!==7) throw Error();
      if (seq<=this.seq) return;
      if (seq!==this.seq+1 || stamp<this.lastMs) throw Error();
      this.seq=seq; this.lastMs=stamp;
      if (type==='session.closed') return this.fail('通话已由本机服务结束');
      if (type==='session.ready') {
        if (payload.framework!=='pipecat') throw Error();
        this.signalReady();
      }
      if (type==='control.ack' || type==='error') {
        const pending=this.requests.get(payload.request_id);
        if (pending) {
          this.requests.delete(payload.request_id);
          clearTimeout(pending.timer);
          if (type==='error' || payload.ok===false) pending.reject(Error(payload.message || '控制请求失败'));
          else pending.resolve(payload);
        }
      } else if (turn>0) {
        if (turn<this.turn) return;
        if (turn>this.turn) {
          this.turn=turn; this.outputId=''; this.lastAck=null; this.rejected.clear();
        }
        const output=payload.output_id;
        if (type==='playback.stop' || type==='turn.interrupted') {
          if (output) this.rejected.add(output);
          if (!output || output===this.outputId) this.outputId='';
        } else if (output) {
          if (this.rejected.has(output)) return;
          if (['assistant.delta','assistant.done','playback.segment'].includes(type)) this.outputId=output;
        }
      }
      this.emit(msg);
    }

    async sendControl({type,turn_id=this.turn,payload={}}) {
      if (this.closed || this.dc?.readyState!=='open') throw Error('语音控制通道未打开');
      if (!controls.has(type) || !uint(turn_id)) throw Error('无效的控制请求');
      const ack=type==='playback.ack';
      payload={...payload};
      if (type==='interrupt.request') {
        payload.output_id ??= this.outputId;
        if (this.lastAck?.turn_id===turn_id && this.lastAck.payload.output_id===payload.output_id)
          payload.last_playback_ack ??= this.lastAck.payload;
        if (payload.output_id) this.rejected.add(payload.output_id);
      }
      if (!ack) payload.request_id ??= id();
      const packet={v:1,type,session_id:this.sid,turn_id,seq:this.sent+1,
                    ts_ms:Math.floor(performance.now()-this.started),payload};
      const raw=JSON.stringify(packet);
      if (bytes(raw)>16384 || this.dc.bufferedAmount>65536 || this.requests.size>=32)
        throw Error('控制消息积压，请重新连接');
      this.dc.send(raw);
      this.sent++;
      if (ack) {
        this.lastAck={turn_id,payload};
        return;
      }
      if (type==='state.sync') return; // Followed by state.snapshot, not necessarily control.ack.
      return new Promise((resolve,reject)=>{
        const key=payload.request_id;
        const timer=setTimeout(()=>{
          this.requests.delete(key);
          reject(Error('未收到语音控制确认'));
        },4000);
        this.requests.set(key,{timer,resolve,reject});
      });
    }

    async setMuted(muted) {
      if (!this.ready || this.closed || this.muting || typeof muted!=='boolean')
        throw Error('当前无法切换麦克风');
      this.muting=true;
      this.mic.enabled=false;
      try {
        const result=await this.sendControl({type:'mic.set',turn_id:0,payload:{muted}});
        this.assertOpen();
        if (result.muted!==undefined && result.muted!==muted) throw Error('静音状态未确认');
        this.mic.enabled=!muted;
        return result;
      } finally { this.muting=false; }
    }

    stopTracks() {
      try { this.playout.stop(); } catch { /* Always proceed to physical track release. */ }
      if (this.mic) this.mic.onended=null;
      if (this.remote) { this.remote.onended=null; this.remote.stop(); }
      this.stream?.getTracks().forEach(t=>t.stop());
    }

    disconnect(reason='end') {
      if (!this.closing) {
        this.closed=true;
        this.ready=false;
        this.closing=this.close(reason);
      }
      return this.closing;
    }

    async close(reason) {
      clearInterval(this.beat); clearInterval(this.ping);
      this.controller.abort(cancelled());
      this.stopTracks();
      let closingAudio;
      try { closingAudio = Promise.resolve(this.playout.close()).catch(()=>{}); }
      catch { /* A torn-down context cannot prevent lease release. */ }
      // Dispatch close before the channel disappears. On pagehide the browser
      // may freeze this task as soon as it yields to the first await.
      const confirmation=this.release(reason);
      for (const {timer,reject} of this.requests.values()) {
        clearTimeout(timer); reject(cancelled());
      }
      this.requests.clear();
      this.listeners.clear();
      if (this.dc) {
        this.dc.onmessage=this.dc.onopen=this.dc.onclose=this.dc.onerror=null;
        this.dc.close();
      }
      if (this.pc) {
        this.pc.ontrack=this.pc.onconnectionstatechange=this.pc.onicegatheringstatechange=null;
        this.pc.close();
      }
      let timer;
      const boundedAudio = Promise.race([
        closingAudio, new Promise(resolve=>{timer=setTimeout(resolve,350);}),
      ]).finally(()=>clearTimeout(timer));
      const [result]=await Promise.all([confirmation,boundedAudio]);
      return result;
    }

    async release(reason) {
      if (!this.sid) await this.reservation?.catch(()=>{});
      if (!this.sid) return {closed:true};
      const body={reason,request_id:id(),last_playback_ack:this.lastAck || null};
      let result;
      try { result=await this.api(this.path('close'),body,AbortSignal.timeout(3500)); }
      catch { /* Missing response: only the lease owner can confirm the result. */ }
      for (let n=0; !result?.closed && n<6; n++) {
        await wait(350);
        try { result=await this.api(this.path('status'),undefined,AbortSignal.timeout(1500)); }
        catch { /* Remain closed locally while the gateway reaps the worker. */ }
      }
      if (!result?.closed) throw Error('本机服务仍在清理通话，请稍后再试');
      return result;
    }
  }

  window.PipecatAdapter=PipecatAdapter;
})();
