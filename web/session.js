'use strict';
let csrf='', pairRequired=false;
async function restorePairing() {
  try { await api('capabilities',undefined,AbortSignal.timeout(5000)); }
  catch(err) { pairRequired=err.code==='PAIR_REQUIRED'; }
}
async function api(path,body,signal) {
  const headers={};
  if(body) {
    headers['Content-Type']='application/json';
    if(path!=='pair') headers['X-CSRF-Token']=csrf;
  }
  const res=await fetch('/api/v1/'+path,{method:body?'POST':'GET',headers,credentials:'same-origin',
    body:body?JSON.stringify(body):undefined,signal,cache:'no-store',keepalive:path.endsWith('/close')});
  const result=await res.json();
  if(res.status===401) {csrf='';pairRequired=true;}
  if(!res.ok) {
    const details=Object.values(result.blockers||{}).join('。');
    throw Object.assign(Error(details||result.message||'请刷新页面后再试'),{code:result.code});
  }
  if(result.csrf_token) {csrf=result.csrf_token;pairRequired=false;}
  return result;
}
async function pair() {
  if($('#pairBtn').disabled) return;
  $('#pairBtn').disabled=true;
  const code=$('#pairCode').value.trim();
  $('#pairCode').value='';
  try {
    if(!/^\d{8}$/.test(code)) throw Error('请输入 8 位数字。');
    await api('pair',{code},AbortSignal.timeout(5000));
    $('#pairBox').hidden=true;
    $('#callError').hidden=true;
    $('#context').textContent='本机配对成功 · 点击开始通话';
    $('#call').focus();
  } catch(err) {
    showFailure('配对未完成',err.code==='PAIR_REQUIRED'?'配对码不正确或已过期，请重新取码。':err.message);
  } finally {$('#pairBtn').disabled=false;}
}
