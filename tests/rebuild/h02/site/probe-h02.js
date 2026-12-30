import {getWasm,gate,validPin} from './delivery-h02.js';
try {
  if(!validPin()) throw Error();
  const response=await getWasm();
  const values=['Content-Encoding','Content-Length','Content-Type','Cache-Control']
    .map(key=>response.headers.get(key)?.slice(0,128)??null);
  const code=gate(response);
  await response.body?.cancel();
  self.postMessage({status:response.status,values,issue:code?'D'+code+' · 配信条件外':''});
} catch {self.postMessage(null);}
