'use strict';
async function start() {
  if(app.closing||app.session||app.request) return;
  $('#callError').hidden=true;
  $('#pairBox').hidden=true;
  const {framework,preset,muted}=app;
  const fail=text=>showFailure(stacks[framework]+' 暂时无法通话',text);
  if(!data) return fail('尚未取得网关状态，请刷新链路后再试。');
  if(framework==='livekit') return fail(data.components.livekit.reason+'。请先选用 Pipecat。');
  const problems=['pipecat','vad','pipecat_turn','asr','llm','tts'].map(k=>data.components[k])
    .filter(c=>c.status!=='已接通').map(c=>c.label+' · '+c.reason);
  if(problems.length) return fail(problems.join('。'));
  if(pairRequired) {
    $('#pairBox').hidden=false; $('#pairCode').focus(); return;
  }
  const generation=++app.generation;
  const request=app.request=new AbortController();
  const adapter=app.opening=conversation(generation);
  renderControls();
  try {
    // The audio context must be resumed in this click, before any network await.
    await adapter.playout.unlock();
    if(!csrf) await api('capabilities',undefined,AbortSignal.timeout(5000));
    if(generation!==app.generation) return;
    await adapter.connect({framework,preset,muted,signal:request.signal});
    if(generation!==app.generation) return;
    app.session=adapter;
    renderState('listening');
    const actual=adapter.mic.getSettings?.()||{};
    const setting=k=>actual[k]===undefined?'未知':actual[k]?'开':'关';
    $('#micInfo').textContent='回声消除 '+setting('echoCancellation')+' · 降噪 '+setting('noiseSuppression')+
      ' · 自动增益 '+setting('autoGainControl')+' · 输入 '+(actual.sampleRate?actual.sampleRate+' Hz':'未知');
  } catch(err) {
    if(generation!==app.generation) return;
    try { await adapter.disconnect('error'); }
    catch { fail('语音进程正在清理，请稍后再试。');return; }
    if(err.code==='PAIR_REQUIRED') {
      $('#pairBox').hidden=false;
      $('#pairCode').focus();
    } else if(err.name!=='AbortError') fail(err.message||'无法建立通话，请重试。');
    renderState('idle');
  } finally {
    if(generation===app.generation) {
      app.opening=app.request=null; renderControls();check();
    }
  }
}
async function closeSafely(reason) {
  if(app.closing) return app.closing;
  const adapter=app.session||app.opening;
  ++app.generation;
  app.request?.abort();
  app.session=app.opening=app.request=null;
  renderState('idle'); clearConversation();
  if(!adapter) {renderControls();return true;}
  const finish=adapter.disconnect(reason);
  app.closing=finish;
  renderControls();
  try {
    const result=await finish;
    return !!result.closed;
  } catch {
    showFailure('正在清理旧会话','已关闭本机音轨。未收到网关确认，租约释放前不能新建通话。');
    return false;
  } finally {
    app.closing=null; renderControls();check();
  }
}
