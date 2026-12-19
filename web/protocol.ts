// Type-only contract between the document slot and its Worker. Each format
// adds its own display target and matching result, with no shared page count.
// Keep the document discriminant, addressing mode and result paired. Only
// formats backed by an active reader belong here. Targets use flat scalars.
type Formats = {
  presentation: {
    info: {count:number, width:number, height:number},
    target: {kind:"slide", index:number},
    payload: {slide:Slide|Failure}
  }
};
type Format = keyof Formats;
export type DocumentInfo = {
  [K in Format]: {kind:K, expanded:number} & Formats[K]["info"]
}[Format];
export type RenderTarget = Formats[Format]["target"];
export type Command =
  | {kind:"stop"}
  | {kind:"open", file:File, grant:number, prior?:number}
  | (RenderTarget & {requestId:number, grant:number, imageFree:number});

type Part = "slide" | "layout" | "master" | "other";
export type Diagnostic = {
  part:Part, kind:"shape"|"picture"|"connector"|"group"|"chart"|"table"|"diagram"|"frame"|"other",
  id:number|null, group:boolean, origin:[number,number]|null
} | null;
export type Reasons = Record<string,[Part,number|null][]>;
type Slide = {
  svg:string, warning:boolean, reasons?:Reasons, diagnostics?:Diagnostic[], path:string,
  elements:number, relationships:number, media:number, layout?:string, master?:string,
  theme?:string, expanded:number
};
type Failure = {error:string};
export type RenderReply = {
  [K in Format]: Formats[K]["target"] & Formats[K]["payload"]
}[Format] & {
  requestId:number, images:ArrayBuffer[], work:number, capacity:number,
  expanded:number
};
export type WorkerReply =
  | {kind:"ready", result:number, capacity:number}
  | {kind:"open", info:DocumentInfo|Failure, capacity:number}
  | RenderReply
  | {kind:"stopped"}
  | {kind:"error", error:string};
