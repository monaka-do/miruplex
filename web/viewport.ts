// The embedding UI defines the CSS constraints. A format may need the
// viewport even without raster images (visible columns, document reflow).
export type Viewport={width:number,height:number,dpr:number};
type Update=(box:Viewport)=>void;

export function observeViewport(host:HTMLElement,read:()=>Viewport) {
  let update:Update|undefined;
  let timer:number|undefined;
  let disposed=false;
  function resized() {
    window.clearTimeout(timer);
    if (!update) return;
    timer=window.setTimeout(()=>{
      if (!update) return;
      const box=read();
      if (box.width>0 && box.height>0) update(box);
    },100);
  }
  const observer=new ResizeObserver(resized);
  observer.observe(host);
  window.addEventListener("resize",resized);
  return {
    // Replace the previous page's policy, including any pending check.
    // Recheck after publication in case the host changed while rendering.
    set(next?:Update) {
      if (disposed) return;
      update=next;
      resized();
    },
    dispose() {
      disposed=true;
      update=undefined;
      window.clearTimeout(timer);
      observer.disconnect();
      window.removeEventListener("resize",resized);
    }
  };
}
