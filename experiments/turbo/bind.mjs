// Only copied to the temporary synthetic benchmark server, never to dist.
import {installTurboTrial} from "./images.js";
import createCodec from "./codec.mjs";

export async function enable(denominator) {
  if (![1,2].includes(denominator)) throw Error("InvalidImage");
  await installTurboTrial(async()=>{
    const api=await createCodec();
    if(api.HEAPU8.byteLength!==8388608) throw Error("BudgetExceeded");
    return (data,w,h)=>{
      const len=data.byteLength,bytes=w*h*4;
      if(!len || len>2097152 || !((w===256&&h===144)||(w===1024&&h===576)))
        throw Error("OutsideTrial");
      const src=api._malloc(len);
      if(!src)throw Error("BudgetExceeded");
      let dst=0;
      try {
        dst=api._malloc(bytes);
        if(!dst)throw Error("BudgetExceeded");
        api.HEAPU8.set(new Uint8Array(data),src);
        if(!api._mp_decode(src,len,dst,w,h,denominator)) throw Error("InvalidImage");
        const pixels=new Uint8ClampedArray(bytes);
        pixels.set(api.HEAPU8.subarray(dst,dst+bytes));
        return pixels;
      } finally {
        if(dst)api._free(dst);
        api._free(src);
      }
    };
  });
}
