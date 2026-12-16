import {readFileSync,writeFileSync} from "node:fs";
import {createConverter,scalar} from "./color.mjs";
import assert from "node:assert/strict";
const convert=createConverter(65536);
for(const name of ["gallery","uhd","lines","stripes"]){
  const input=readFileSync("target/phase53/"+name+".ycc");
  const output=new Uint8Array(input.length/3*4);
  const times={scalar:[],simd:[]};
  scalar(input,output);const ref=output.slice();
  convert(input,output);assert.deepEqual(output,ref);
  writeFileSync("target/phase53/"+name+".rgba",output);
  if(name==="lines" || name==="stripes")continue;
  for(const tag of "abbabaab"){
    const fn=tag==="a"?scalar:convert;
    const rows=tag==="a"?times.scalar:times.simd;
    for(let i=0;i<30;i++){
      const start=performance.now();
      fn(input,output);
      if(i>=5)rows.push(performance.now()-start);
    }
  }
  for(const [key,values] of Object.entries(times)){
    values.sort((a,b)=>a-b);
    console.log(name,key,values.length,values[49].toFixed(3),values[94].toFixed(3));
  }
}
