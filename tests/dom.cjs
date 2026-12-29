// Exercise the real UI code and gateway in a local DOM with an HTTP client.
// This does not verify browser paint, responsive layout or audio hardware.
const {JSDOM,VirtualConsole}=require('../.runtime/dom/node_modules/jsdom');
const assert=require('node:assert/strict');
const origin='http://127.0.0.1:'+Number(process.argv[2]||8791);
const requests=[],errors=[];
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function check(){
  const virtualConsole=new VirtualConsole();
  virtualConsole.on('jsdomError',e=>errors.push(e.message));
  const dom=await JSDOM.fromURL(origin+'/',{
    resources:'usable',runScripts:'dangerously',virtualConsole,
    beforeParse(w){
      w.AbortController=AbortController; w.AbortSignal=AbortSignal;
      w.fetch=async (path,options={})=>{
        const url=new URL(path,origin);
        assert.equal(url.origin,origin);
        const result=await fetch(url,{...options,headers:{...options.headers,Origin:origin}});
        if(options.method==='POST')requests.push([JSON.parse(options.body),result.status]);
        return result;
      };
    }
  });
  const doc=dom.window.document;
  const get=s=>doc.querySelector(s);
  const click=s=>get(s).click();
  async function until(condition){
    for(let i=0;i<100;i++){if(condition())return;await delay(25);}
    throw Error('DOM timeout: '+condition+' '+errors.join(', '));
  }
  try {
    const ids=Array.from(doc.querySelectorAll('[id]'),n=>n.id);
    assert.equal(ids.length,new Set(ids).size);
    await until(()=>doc.querySelectorAll('#links .row').length===9);
    assert.equal(get('#state').textContent,'待机');
    assert.equal(get('#refresh time').textContent.length>0,true);
    for(const key of (await (await fetch(origin+'/api/status')).json()).missing)
      assert.ok(get('#missing').textContent.includes(key));
    assert.ok(get('#interrupt').disabled);
    click('#micBtn');click('summary');click('[data-preset=fast_qa]');
    assert.equal(get('#presetName').textContent,'快速问答');
    assert.equal(get('#micBtn').getAttribute('aria-pressed'),'true');
    assert.ok(get('details').open);
    assert.equal(typeof get('#refresh').onclick,'function');
    for(const state of ['listening','thinking','speaking','idle']){
      click('[data-motion='+state+']');
      assert.equal(get('#previewBot').src.endsWith(state==='idle'?'walle.svg':'#'+state),true);
      assert.equal(get('#state').textContent,'待机');
    }
    await until(()=>dom.window.eval('pairRequired')===true);
    // Unpaired users must stop before Web Audio or a microphone request.
    for(const key of ['pipecat','livekit']){
      click('[data-stack='+key+']');
      await until(()=>get('[data-stack='+key+']').getAttribute('aria-pressed')==='true');
      assert.ok(get('#callError').hidden);
      click('#call');
      if(key==='pipecat') {
        await until(()=>!get('#pairBox').hidden);
        assert.match(get('#pairBox').textContent,/ops\/pair.py/);
      } else {
        await until(()=>!get('#callError').hidden);
        assert.ok(get('#callError').textContent.includes('LiveKit'));
      }
      assert.equal(requests.length,0);
      assert.equal(get('#state').textContent,'待机');
      assert.equal(get('#call span').textContent,'开始通话');
      assert.equal(get('#transcript').children.length,1);
      assert.ok(get('#interrupt').disabled);
    }
    click('#callError button');click('#expand');
    assert.equal(get('#expand').getAttribute('aria-expanded'),'true');
    click('#call');click('[data-stack=pipecat]');
    await delay(150);
    assert.equal(get('#context').textContent.startsWith('Pipecat'),true);
    assert.equal(get('#callError').hidden,true);
    assert.deepEqual(errors,[]);
    console.log('PASS: real HTTP, status rows, missing names, switch in both directions, mute preference, strategy, pairing enforced and LiveKit blocked, no fake captions, panel, clear stale error on switch');
  } finally {dom.window.close();}
}
check().catch(e=>{console.error(e);process.exitCode=1});
