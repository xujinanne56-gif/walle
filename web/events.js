'use strict';
function clearConversation() {
  $('#transcript').replaceChildren(node('p','empty','通话开始后，字幕将显示在这里'));
  $('#evidence').textContent='';
  $('#micInfo').textContent='';
  $('.stage').style.removeProperty('--level');
}
function line(role) {
  const root=$('#transcript');
  root.querySelector('.empty')?.remove();
  const row=node('p','utterance draft'), content=node('span');
  row.append(node('strong','',role),content);
  root.append(row);
  while(root.children.length>24) root.firstChild.remove();
  return content;
}
function metric(key,ms) {
  if(!Number.isFinite(ms)) return;
  const cell=$('[data-ms="'+key+'"]');
  if(cell) cell.dataset.value=Math.round(ms)+' ms';
}
function conversation(generation) {
  let user,bot,segments=[],confirmed=0,started=0,serverState='listening',audible=false;
  let adapter,playout;
  const current=()=>generation===app.generation;
  function update() {
    if(current()) renderState(audible?'speaking':serverState);
  }
  playout=new Playout({
    onLevel(speaking,level) {
      if(!current()) return;
      if(speaking && started) {
        const ms=Math.round(performance.now()-started);
        $('#latency').textContent='首声约 '+ms+' ms';
        metric('audible',ms);
        started=0;
      }
      if(audible!==speaking){audible=speaking;update();}
      if(speaking) $('.stage').style.setProperty('--level',String(.45+level*1.6));
    },
    onProblem(message) {if(current()) $('#evidence').textContent=message;},
    onAck(turn,payload) {
      if(!current()||turn!==adapter.turn||payload.output_id!==adapter.outputId) return;
      adapter.sendControl({type:'playback.ack',turn_id:turn,payload})
        .catch(()=>{if(current()) $('#evidence').textContent='播放进度未确认';});
    }
  });
  adapter=new PipecatAdapter({api,playout});
  adapter.onEvent(({type,payload:p,turn_id:turn})=>{
    if(!current()) return;
    switch(type) {
      case 'state.snapshot':
        if(p.accepted && p.output_id===adapter.outputId && turn===adapter.turn && p.segment_id===confirmed+1) {
          confirmed=p.segment_id;
          if(confirmed===segments.length) bot?.parentNode?.classList.remove('draft');
          $('#evidence').textContent='已确认播放 '+confirmed+' 段';
        } else if(p.accepted===false) $('#evidence').textContent='播放进度未确认';
        break;
      case 'speech.start':
        $('#callError').hidden=true;
        $('#latency').textContent='首声待测';
        $('#evidence').textContent='';
        for(const cell of all('[data-ms]')) delete cell.dataset.value;
        user=bot=null; segments=[]; confirmed=started=0; break;
      case 'turn.end':
        started=performance.now(); metric('turn',p.silence_ms); break;
      case 'asr.partial': case 'asr.final':
        user??=line('我'); user.textContent=p.text;
        if(type==='asr.final') user.parentNode.classList.remove('draft');
        break;
      case 'assistant.delta':
        if(!bot) {bot=line('瓦力');playout.resume();}
        segments[p.segment_id-1]=p.text;
        bot.textContent=segments.join('');
        bot.parentNode.classList.add('draft');
        $('#evidence').textContent='正在核对播放进度'; break;
      case 'playback.segment': playout.segment(turn,p);break;
      case 'playback.stop': case 'turn.interrupted':
        started=0;playout.stop();
        if(bot) {
          bot.textContent=segments.slice(0,confirmed).join('');
          if(!confirmed) bot.parentNode?.remove();
        }
        break;
      case 'state.changed':
        if(['listening','thinking'].includes(p.state)) {serverState=p.state;update();}
        break;
      case 'tool.status': $('#evidence').textContent=p.state==='searching'?'正在查阅本机资料':'本机查询结束'; break;
      case 'metrics':
        for(const k of ['asr','llm','tts','frame']) metric(k,p[k]);
        break;
      case 'error':
        showFailure('语音链路提示',p.message||'请重新连接');
        if(p.fatal) closeSafely('error');
        break;
    }
    if(['assistant.delta','asr.partial','asr.final'].includes(type)) $('#transcript').scrollTop=$('#transcript').scrollHeight;
  });
  return adapter;
}
