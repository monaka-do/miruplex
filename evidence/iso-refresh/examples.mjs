import fs from "node:fs"
for(const [i,f] of ["plan.docx","tracker.xlsx","meeting.pptx"].entries()){
 const buff = Buffer.concat([Buffer.from(i===1?"A1:F8":""),fs.readFileSync("target/iso-refresh/examples/"+f)])
 for(const v of ["target/iso-refresh/before","target/ooxml-release/site"]){
  let api=(await WebAssembly.instantiate(fs.readFileSync(v+"/engine.wasm"))).instance.exports
  let p=api.oo_input(buff.length)
  new Uint8Array(api.memory.buffer,p,buff.length).set(buff)
  let n=api.oo_read(i+1,0,i===1?5:0)
  let obj=JSON.parse(Buffer.from(api.memory.buffer,api.oo_result(),n))
  console.log(v,f, obj.error??obj.kind,obj.pages?.length,obj.items?.filter(x=>x.ink).length,obj.cells?.filter(x=>['TRUE','FALSE'].includes(x.text)).length)
 }
}
