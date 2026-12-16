// Experimental, never loaded by the viewer. Assemble a fixed kernel without
// a toolchain dependency. No bytes from the JPEG enter the module definition.
// One 64 KiB page: packed YCbCr bytes, 4 bytes of load padding, RGBA bytes.
export const capacity=8192;
const offset=24576+4;
const u=n=>n<128?[n]:[(n&127)|128,...u(n>>>7)];
const bytes=a=>[...u(a.length),...a];
const section=(id,a)=>[id,...bytes(a)];
const get=i=>[32,i], set=i=>[33,i], int=n=>[65,...u(n)];
const vec=op=>[253,...u(op)];
const splat=n=>[...int(n),...vec(17)];
const add=vec(174),sub=vec(177),mul=vec(181);
const shift=(bits,op)=>[...int(bits),...vec(op)];
// Four triplets -> four i32 lanes, zeroing the three upper bytes.
const channel=k=>[...get(2),...splat(0),...vec(13),
  ...[0,3,6,9].flatMap(i=>[i+k,16,16,16])];
const product=(i,n)=>[...get(i),...splat(n),...mul];
const rgb=delta=>[...get(3),...delta,...splat(32768),...add,...shift(16,172),...add,
  ...splat(0),...vec(184),...splat(255),...vec(182)];
const or=vec(80);
export function moduleBytes(){
  // Param 0 = number of triplets in bytes (multiple of 12).
  // Local 1 = src pointer, 2 = packed input, 3..5 = Y,Cb,Cr, 6 = dst.
  const code=[3,1,127,4,123,1,127,
    ...int(offset),...set(6),
    3,64, // loop
    ...get(1),...vec(0),0,0,...set(2),
    ...channel(0),...set(3),
    ...channel(1),...splat(128),...sub,...set(4),
    ...channel(2),...splat(128),...sub,...set(5),
    ...get(6),
    ...rgb(product(5,91881)),
    ...rgb([...splat(0),...product(4,22554),...sub,...product(5,46802),...sub]),...shift(8,171),...or,
    ...rgb(product(4,116130)),...shift(16,171),...or,
    ...splat(255),...shift(24,171),...or,...vec(11),0,0,
    ...get(6),...int(16),106,...set(6),
    ...get(1),...int(12),106,34,1,...get(0),73,13,0,11,11];
  return Uint8Array.from([0,97,115,109,1,0,0,0,
    ...section(1,[1,96,1,127,0]),...section(3,[1,0]),
    ...section(5,[1,1,1,1]), // min=max=1
    ...section(7,[2,1,109,2,0,1,102,0,0]),...section(10,[1,...bytes(code)])]);
}
const clamp=x=>Math.max(0,Math.min(255,x));
export function scalar(input,out,start=0,end=input.length/3){
  for(let p=start;p<end;p++){
    const y=input[3*p],u=input[3*p+1]-128,v=input[3*p+2]-128;
    out[4*p]=clamp(y+((91881*v+32768)>>16));
    out[4*p+1]=clamp(y+((32768-22554*u-46802*v)>>16));
    out[4*p+2]=clamp(y+((116130*u+32768)>>16));
    out[4*p+3]=255;
  }
}
export function createConverter(room){
  if (!Number.isSafeInteger(room)||room<65536) throw Error("BudgetExceeded");
  const {m,f}=new WebAssembly.Instance(new WebAssembly.Module(moduleBytes())).exports;
  const mem=new Uint8Array(m.buffer);
  return (input,out,current=()=>true)=>{
    if (!(input instanceof Uint8Array && out instanceof Uint8Array) ||
        input.buffer===out.buffer || input.length%3 || out.length!==input.length/3*4)
      throw Error("InvalidImage");
    const count=input.length/3;
    for(let p=0;p<count;p+=capacity){
      if(!current())return false;
      const size=Math.min(capacity,count-p), n=size-size%4;
      if(n){
        mem.set(input.subarray(3*p,3*(p+n)));
        f(3*n);
        out.set(mem.subarray(offset,offset+4*n),4*p);
      }
      scalar(input,out,p+n,p+size);
    }
    return true;
  };
}
