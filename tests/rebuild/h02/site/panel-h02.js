const panel=document.querySelector('#delivery'), button=panel.querySelector('button'),
      status=panel.querySelector('output'), fields=panel.querySelectorAll('dd');
export function setup(controls,busy){
let active=false;
function check(){
  if(active || busy()) return;
  active=true;
  panel.dataset.ready='no';
  controls();
  button.disabled=true;
  panel.dataset.state='waiting';
  status.textContent='配信元に確認中…';
  fields.forEach(field=>field.textContent='—');
  let worker;
  let finished=false;
  const timer=setTimeout(()=>finish(null),15000);
  function finish(result){
    if(finished) return;
    finished=true;
    active=false;
    clearTimeout(timer);
    worker?.terminate();
    panel.dataset.ready=result?'yes':'no';
    panel.dataset.state=result && !result.issue?'ok':'warn';
    controls();
    if(!result){status.textContent='取得できませんでした。再確認してください。';return;}
    status.textContent='HTTP '+result.status+' ｜ '+(result.issue || 'ヘッダー適合');
    fields.forEach((field,i)=>field.textContent=result.values[i]===null?'指定なし':result.values[i]||'（空欄）');
  }
  try {
    worker=new Worker(new URL('./probe-h02.js',import.meta.url),{type:'module'});
    worker.onmessage=e=>finish(e.data);
    worker.onerror=()=>finish(null);
  } catch {finish(null);}
}
button.onclick=check;
check();
}
