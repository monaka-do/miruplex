// Type-only contract between the document slot and its Worker. Each format
// adds its own display target and matching result, with no shared page count.
type SlideTarget = {kind:"slide", index:number};
export type RenderTarget = SlideTarget;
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
export type DocumentInfo = {
  kind:"presentation", expanded:number, count:number, width:number, height:number
};
type Slide = {
  svg:string, warning:boolean, reasons?:Reasons, diagnostics?:Diagnostic[], path:string,
  elements:number, relationships:number, media:number, layout?:string, master?:string,
  theme?:string, expanded:number
};
type Failure = {error:string};
export type RenderReply = SlideTarget & {
  requestId:number, images:ArrayBuffer[], work:number, capacity:number,
  expanded:number, slide:Slide|Failure
};
export type WorkerReply =
  | {kind:"ready", result:number, capacity:number}
  | {kind:"open", info:DocumentInfo|Failure, capacity:number}
  | RenderReply
  | {kind:"stopped"}
  | {kind:"error", error:string};
