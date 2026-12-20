const enc=require("./codec/node_modules/js-tiktoken").getEncoding('o200k_base')
const texts=JSON.parse(require("fs").readFileSync(0,"utf8"))
console.log(JSON.stringify(texts.map(s=>enc.encode(s,[],[]).length)))
