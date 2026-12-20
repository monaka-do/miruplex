import {readFileSync as read,writeFileSync as write, existsSync} from 'node:fs'
for(const [ext,kind] of [['docx',1],['xlsx',2],['pptx',3]]){
 let file='target/business/variant.'+ext;if (!existsSync(file))continue
 for(let i=0;i<kind;i++){
 let w=(await WebAssembly.instantiate(read('target/sample-tabs/site/ooxml/engine.wasm'),{})).instance.exports
 let pre=Buffer.from(kind==2?'A1:H20':'')
 let input=Buffer.concat([pre,read(file)])
 let start=w.oo_input(input.length);new Uint8Array(w.memory.buffer,start,input.length).set(input)
 let n=w.oo_read(kind,i,pre.length)
 let r=JSON.parse(Buffer.from(w.memory.buffer,w.oo_result(),n).toString())
 if(r.media)r.media=r.media.map(({width,height})=>({width,height}))
 write('target/business/variant-'+ext+i+'.json',JSON.stringify(r,null,2))
 console.log(ext,i,r.error||[r.pages?.length,r.blocks?.length,r.media,r.omissions?.length,r.cells?.length,r.items?.length].filter(v=>v!=null))
 }}
