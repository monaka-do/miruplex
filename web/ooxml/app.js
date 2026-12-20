const byId = id => document.getElementById(id);
const file = byId("file"), index = byId("index"), range = byId("range");
const status = byId("status"), preview = byId("preview"), clear = byId("clear");
const unit = byId("unit"), options = byId("options");
let current, job;
const wordPaused = "__WORD_MODE__" !== "active";
const generation = "__GENERATION__";

function requireValid(ok) {
  if (!ok) throw Error();
}
function fields(obj, ...keys) {
  requireValid(obj && Object.getPrototypeOf(obj) === Object.prototype &&
    Object.keys(obj).length === keys.length && keys.every(key => Object.hasOwn(obj, key)));
}
function list(value, max, min = 0) {
  requireValid(Array.isArray(value) && value.length >= min && value.length <= max);
  return value;
}
function element(tag, value) {
  const node = document.createElement(tag);
  if (arguments.length > 1) {
    requireValid(typeof value === "string");
    node.textContent = value;
  }
  return node;
}
function td(text, w, h, header = false) {
  const cell = element(header ? "th" : "td", text);
  if (header) cell.scope = "col";
  cell.colSpan = w;
  cell.rowSpan = h;
  return cell;
}

// Only fixed labels cross the boundary. Do not render names, URLs or XML from omitted parts.
const omitted = new Map([
  ["image", "画像"], ["header", "ヘッダーの一部"], ["footer", "フッターの一部"], ["format", "一部の書式"], ["field", "フィールド命令"]
]);
function omissions(entries, root) {
  const labels = new Map();
  for (const item of list(entries, 512, 1)) {
    fields(item, "block", "kind");
    const {block, kind} = item;
    requireValid(Number.isInteger(block) && block >= 0 && block <= root.children.length &&
      omitted.has(kind) && (kind === "format" || ["header","footer"].includes(kind) === (block === 0)));
    if (!labels.has(block)) labels.set(block, new Set());
    const kinds = labels.get(block);
    requireValid(!kinds.has(kind));
    kinds.add(kind);
  }
  const details = element("details");
  details.id = "omissions";
  const lines = element("ul");
  for (const [block, kinds] of labels) {
    const location = block === 0 ? "文書全体" : "本文の " + block + " 番目";
    const names = [...kinds].map(key => omitted.get(key)).join("、");
    const row = element("li", location + "　" + names);
    lines.append(row);
    if (block) {
      row.id = "omission-" + block;
      const target = root.children[block-1];
      target.setAttribute("aria-describedby", row.id);
      if (kinds.has("image")) target.classList.add("image-omitted");
    }
  }
  const kinds = new Set(entries.map(e => e.kind));
  const summary = [...kinds].map(key => omitted.get(key)).join("、");
  details.append(element("summary", "省略箇所を確認（" + labels.size + " か所）"),
    element("p", "段落と表を先頭から数えています。空の段落も含みます。"), lines);
  return {details, summary};
}

// Also track canvases in a detached fragment if rendering fails halfway.
const canvases = new Set();
function discardPreview() {
  for (const canvas of canvases) canvas.width = canvas.height = 0;
  canvases.clear();
  preview.replaceChildren();
}
function picture(spec, budget) {
  const [,id,cx,cy] = spec;
  requireValid(Number.isInteger(id) && id >= 0 && id < budget.media.length &&
    [cx,cy].every(v => Number.isSafeInteger(v) && v > 0));
  // At 96 dpi a CSS pixel is 9525 EMU. Bound every repeated canvas as
  // well as the decoded source images, even for a shared page header.
  const scale = Math.max(9525, cx / 1024, cy / 1024);
  const width = Math.max(1, Math.round(cx / scale));
  const height = Math.max(1, Math.round(cy / scale));
  budget.pixels -= width * height;
  requireValid(budget.pixels >= 0);
  const canvas = element("canvas");
  canvases.add(canvas);
  canvas.width = width;
  canvas.height = height;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "文書内の画像");
  canvas.getContext("2d").drawImage(budget.media[id], 0, 0, width, height);
  budget.used.add(id);
  return canvas;
}

function wordColor(rgb) {
  requireValid(Number.isInteger(rgb) && rgb >= 0 && rgb <= 0xffffff);
  return "#" + rgb.toString(16).padStart(6, "0");
}

// Merge ordered streams in one pass. Picture offsets are positions
// in filtered UTF-16 text and can also fall inside a styled range.
function wordText(node, item, budget) {
  const text = item.text;
  requireValid(typeof text === "string");
  budget.units -= text.length;
  requireValid(budget.units >= 0);
  const marks = Object.hasOwn(item, "marks") ? list(item.marks, budget.left, 1) : [];
  const images = Object.hasOwn(item, "pictures") ? list(item.pictures, budget.images, 1) : [];
  budget.left -= marks.length;
  const paint = Object.hasOwn(item, "paint") ? list(item.paint, budget.left, 1) : [];
  budget.left -= paint.length;
  budget.images -= images.length;
  if (!marks.length && !images.length && !paint.length) {
    node.textContent = text;
    return;
  }
  const boundary = pos => Number.isInteger(pos) && pos >= 0 && pos <= text.length &&
    !(text.charCodeAt(pos) >= 0xdc00 && text.charCodeAt(pos) <= 0xdfff);
  let previous = 0;
  for (const range of paint) {
    const [start, end, ink, size, noto] = list(range, 5, 5);
    requireValid(boundary(start) && boundary(end) && start >= previous && end > start &&
      (size === null || (Number.isInteger(size) && size >= 12 && size <= 144)) && typeof noto === "boolean");
    if (ink !== null) wordColor(ink);
    previous = end;
  }
  let cursor = 0, next = 0, index = 0;
  function appendPart(end, bits, range) {
    let part = document.createTextNode(text.slice(cursor, end));
    if (range) {
      const span = element("span");
      const [, , ink, size, noto] = range;
      if (ink !== null) span.style.color = wordColor(ink);
      if (size !== null) span.style.fontSize = size / 2 + "pt";
      if (noto) span.style.fontFamily = '"Noto Sans CJK JP", sans-serif';
      span.append(part);
      part = span;
    }
    for (const [bit, tag] of [[2, "i"], [1, "b"]]) {
      if (bits & bit) {
        const wrapper = element(tag);
        wrapper.append(part);
        part = wrapper;
      }
    }
    node.append(part);
    cursor = end;
  }
  function append(end, bits) {
    while (cursor < end) {
      const range = paint[index];
      if (!range || cursor < range[0]) {
        appendPart(range ? Math.min(end, range[0]) : end, bits);
      } else {
        appendPart(Math.min(end, range[1]), bits, range);
        if (cursor === range[1]) index++;
      }
    }
  }
  function segment(end, bits) {
    while (next < images.length) {
      const spec = list(images[next], 4, 4);
      const pos = spec[0];
      requireValid(boundary(pos) && pos >= cursor);
      if (pos > end) break;
      append(pos, bits);
      node.append(picture(spec, budget));
      next++;
    }
    append(end, bits);
  }
  for (const mark of marks) {
    const [start, end, bits] = list(mark, 3, 3);
    requireValid(boundary(start) && boundary(end) && start >= cursor && end > start &&
      Number.isInteger(bits) && bits >= 1 && bits <= 3);
    segment(start, 0);
    segment(end, bits);
  }
  segment(text.length, 0);
}

// A direct, horizontal paragraph format outside tables. Adjacent margins
// collapse to their maximum in the document flow. No CSS arrives from XML.
function paragraphFormat(node, format) {
  fields(format, "align", "before", "after", "line", "first");
  const {align, before, after, line, first} = format;
  requireValid([null,"left","right","start","end","center","justify"].includes(align));
  for (const n of [before,after,first]) {
    requireValid(n === null || (Number.isInteger(n) && n >= 0 && n <= 1440));
  }
  requireValid(line === null || (Number.isInteger(line) && line >= 240 && line <= 720));
  if (align !== null) node.style.textAlign = align;
  if (before !== null) node.style.marginTop = before / 20 + "pt";
  if (after !== null) node.style.marginBottom = after / 20 + "pt";
  if (first !== null) node.style.textIndent = first / 20 + "pt";
  if (line !== null) node.style.lineHeight = String(line / 240);
}

function wordBlocks(blocks, root, budget) {
  const extras = item => [
    ...(Object.hasOwn(item, "marks") ? ["marks"] : []),
    ...(Object.hasOwn(item, "paint") ? ["paint"] : []),
    ...(Object.hasOwn(item, "pictures") ? ["pictures"] : [])
  ];
  budget.blocks -= list(blocks, 5000).length;
  requireValid(budget.blocks >= 0);
  for (const block of blocks) {
    if (Object.hasOwn(block, "text")) {
      const outlined = Object.hasOwn(block, "outline");
      const formatted = Object.hasOwn(block, "paragraph");
      fields(block, "text", ...(outlined ? ["outline"] : []), ...(formatted ? ["paragraph"] : []), ...extras(block));
      const paragraph = element("p");
      if (outlined) {
        requireValid(Number.isInteger(block.outline) && block.outline >= 0 && block.outline <= 8);
        // Preserve the document outline independently of visual formatting.
        paragraph.setAttribute("role", "heading");
        paragraph.setAttribute("aria-level", String(block.outline + 1));
      }
      if (formatted) paragraphFormat(paragraph, block.paragraph);
      wordText(paragraph, block, budget);
      root.append(paragraph);
      continue;
    }
    const marked = Object.hasOwn(block, "headerRows");
    const painted = Object.hasOwn(block, "palette");
    fields(block, "rows", ...(marked ? ["headerRows"] : []), ...(painted ? ["palette"] : []));
    const table = element("table");
    const [ink, fill, rule, step, look] = painted ? list(block.palette, 5, 5) : [];
    if (painted) {
      requireValid(Number.isInteger(step) && step >= 0 && step <= 65535 &&
        Number.isInteger(look) && look >= 0 && look <= 0x7e0 && !(look & 31));
      for (const value of [ink, fill, rule]) if (value !== null) wordColor(value);
      table.className = "word-painted";
      if (ink !== null) table.style.color = wordColor(ink);
      if (rule !== null) table.style.borderBlock = "1pt solid " + wordColor(rule);
    }
    const rows = list(block.rows, 1000, 1);
    const count = marked ? block.headerRows : 0;
    requireValid(!marked || (Number.isInteger(count) && count > 0 && count <= rows.length));
    const head = count ? table.createTHead() : null;
    const body = count < rows.length ? table.createTBody() : null;
    // Until which row is each column occupied by a cell starting above?
    const until = new Uint16Array(100);
    let width;
    for (const [y, row] of rows.entries()) {
      let x = 0;
      const header = y < count;
      const tr = (header ? head : body).insertRow();
      if (painted) {
        const offset = look & 32 ? 1 : 0;
        if (fill !== null && !(look & 512) && step && y >= offset &&
            !(look & 64 && y === rows.length - 1) && Math.floor((y - offset) / step) % 2 === 0) {
          tr.style.backgroundColor = wordColor(fill);
        }
        if (rule !== null && offset && !y) tr.style.borderBottom = "1pt solid " + wordColor(rule);
      }
      for (const cell of list(row, 100)) {
        fields(cell, "text", "colspan", "rowspan", ...extras(cell));
        const {colspan:w, rowspan:h} = cell;
        while (until[x] > y) x++;
        requireValid(Number.isInteger(w) && w > 0 && x + w <= 100 &&
          Number.isInteger(h) && h > 0 && y + h <= (header ? count : rows.length));
        budget.cells -= w * h;
        requireValid(budget.cells >= 0);
        for (let i = 0; i < w; i++, x++) {
          requireValid(until[x] <= y);
          until[x] = y + h;
        }
        const content = td("", w, h, header);
        wordText(content, cell, budget);
        tr.append(content);
      }
      if (y === 0) width = x;
      requireValid(width && x <= width);
      while (x < width) requireValid(until[x++] > y);
    }
    root.append(table);
  }
}

// The block numbers in omission notes always refer to the original body,
// independent of empty pages, running headers, and repeated footers.
function word(data, root) {
  const partial = Object.hasOwn(data, "omissions"), paged = Object.hasOwn(data, "pages");
  fields(data, "kind", "blocks", ...(partial ? ["omissions"] : []),
    ...(paged ? ["pages", "stories", "media"] : []));
  const budget = {blocks:10000, cells:10000, left:10000, units:2*1024*1024,
    images:512, pixels:16*1024*1024, media:[], used:new Set()};
  budget.media = paged ? list(data.media, 32) : [];
  let pixels = 0;
  for (const image of budget.media) {
    requireValid(image instanceof ImageBitmap && image.width > 0 && image.height > 0 &&
      image.width <= 4096 && image.height <= 4096);
    pixels += image.width * image.height;
  }
  requireValid(pixels <= 8_000_000);
  wordBlocks(data.blocks, root, budget);
  const notes = partial ? omissions(data.omissions, root) : null;
  if (!paged) {
    if (!root.childNodes.length) root.append(element("p", "表示できる本文はありません。"));
    return notes;
  }
  const pages = list(data.pages, 128, 1);
  const stories = list(data.stories, 256);
  const referenced = new Set();
  function addStory(page, id, kind) {
    if (id === null) return;
    requireValid(Number.isInteger(id) && id >= 0 && id < stories.length);
    const story = stories[id];
    fields(story, "kind", "blocks");
    requireValid(story.kind === kind);
    referenced.add(id);
    const zone = element("div");
    zone.className = "word-" + kind;
    zone.setAttribute("role", "group");
    zone.setAttribute("aria-label", kind === "header" ? "ヘッダー" : "フッター");
    wordBlocks(story.blocks, zone, budget);
    page.append(zone);
  }
  const body = Array.from(root.children);
  requireValid(pages[0].start === 0);
  for (const [i, spec] of pages.entries()) {
    fields(spec, "start", "header", "footer");
    const end = i+1 === pages.length ? body.length : pages[i+1].start;
    requireValid(Number.isInteger(end) && end >= spec.start && end <= body.length);
    const page = element("section");
    page.className = "word-page";
    page.setAttribute("aria-label", "表示区画 " + (i+1));
    addStory(page, spec.header, "header");
    const content = element("div");
    content.className = "word-body";
    content.setAttribute("role", "group");
    content.setAttribute("aria-label", "本文");
    for (let j = spec.start; j < end; j++) content.append(body[j]);
    page.append(content);
    addStory(page, spec.footer, "footer");
    root.append(page);
  }
  requireValid(referenced.size === stories.length && budget.used.size === budget.media.length);
  return notes;
}

function bounds(value) {
  const pair = value.split(":");
  requireValid(value.length <= 32 && pair.length <= 2);
  const [a, b = a] = pair.map(key => {
    const match = /^([A-Z]{1,3})([1-9][0-9]{0,6})$/.exec(key);
    requireValid(match);
    let x = 0;
    for (const letter of match[1]) x = x * 26 + letter.charCodeAt(0) - 64;
    return [x, Number(match[2])];
  });
  const dx = b[0] - a[0], dy = b[1] - a[1];
  requireValid(b[0] <= 16384 && b[1] <= 1048576 && dx >= 0 && dy >= 0 && dx < 50 && dy < 200);
  return [a[0]-1, a[1]-1, b[0], b[1]];
}
function column(x) {
  return (x >= 26 ? column(Math.floor(x/26)-1) : "") + String.fromCharCode(65 + x%26);
}
function sheet(data, root, requested) {
  const styled = Object.hasOwn(data, "layout");
  fields(data, "kind", "bounds", "cells", ...(styled ? ["layout"] : []));
  const rect = list(data.bounds, 4, 4);
  for (let i=0; i<4; i++) requireValid(rect[i] === requested[i]);
  const [left, top, right, bottom] = requested;
  const grid = Array.from({length:bottom-top}, () => Array(right-left).fill(null));
  const cells = list(data.cells, 10000);
  const layout = data.layout;
  function bounded(n, low, high) {
    requireValid(Number.isInteger(n) && n >= low && n <= high);
    return n;
  }
  function color(n) {
    return "#" + bounded(n, 0, 0xffffff).toString(16).padStart(6, "0");
  }
  if (styled) {
    fields(layout, "widths", "heights", "grid", "rtl", "styles", "refs");
    requireValid(typeof layout.grid === "boolean" && typeof layout.rtl === "boolean");
    list(layout.widths, right-left, right-left).forEach(n => bounded(n, 8, 1024));
    list(layout.heights, bottom-top, bottom-top).forEach(n => bounded(n, 4, 550));
    for (const s of list(layout.styles, cells.length)) {
      fields(s, "fg", "bg", "size", "bold", "edges", "align", "valign", "logical", "dir", "italic", "wrap");
      requireValid(typeof s.italic === "boolean" && (s.wrap === null || typeof s.wrap === "boolean"));
      requireValid(typeof s.logical === "boolean" && [null,"ltr","rtl","auto"].includes(s.dir));
      requireValid(typeof s.bold === "boolean" && ["left","center","right"].includes(s.align) &&
        ["top","middle","bottom"].includes(s.valign));
      if (s.size !== null) bounded(s.size, 60, 720);
      for (const n of [s.fg, s.bg, ...list(s.edges, 4, 4)]) if (n !== null) color(n);
    }
    list(layout.refs, cells.length, cells.length).forEach(id => bounded(id, 0, layout.styles.length-1));
  }
  function decorate(cell, s) {
    const css = cell.style;
    css.minWidth = "0";
    css.padding = "0 2px";
    css.lineHeight = "1.2";
    if (!layout.grid || s?.bg != null) css.border = "none";
    if (!s) return;
    if (s.bg !== null) css.backgroundColor = color(s.bg);
    if (s.fg !== null) css.color = color(s.fg);
    if (s.size !== null) css.fontSize = (s.size / 10) + "pt";
    css.fontWeight = s.bold ? "700" : "400";
    if (s.italic) css.fontStyle = "italic";
    if (s.wrap === true) css.whiteSpace = "break-spaces";
    if (s.wrap === false) {
      // Retain explicit line breaks. Keep long values readable without painting
      // them over a neighbouring cell, including in fixed-width merged ranges.
      const value = element("div");
      value.style.whiteSpace = "pre";
      value.style.overflowX = "auto";
      value.append(...cell.childNodes);
      cell.append(value);
    }
    css.textAlign = s.align;
    css.verticalAlign = s.valign;
    if (s.dir) cell.dir = s.dir;
    const sides = s.logical ? ["Top","InlineEnd","Bottom","InlineStart"] : ["Top","Right","Bottom","Left"];
    sides.forEach((side, i) => {
      if (s.edges[i] !== null) css["border" + side] = "1px solid " + color(s.edges[i]);
    });
  }
  for (const [k,item] of cells.entries()) {
    fields(item, "rect", "text");
    const [x,y,u,v] = list(item.rect, 4, 4);
    requireValid([x,y,u,v].every(Number.isInteger) && x >= left && x < u &&
      u <= right && y >= top && y < v && v <= bottom);
    for (let j=y; j<v; j++) {
      for (let i=x; i<u; i++) {
        requireValid(grid[j-top][i-left] === null);
        grid[j-top][i-left] = false;
      }
    }
    const cell = td(item.text, u-x, v-y);
    if (styled) decorate(cell, layout.styles[layout.refs[k]]);
    grid[y-top][x-left] = cell;
  }
  const table = element("table");
  table.className = "sheet";
  if (styled) {
    table.dir = layout.rtl ? "rtl" : "ltr";
    table.style.tableLayout = "fixed";
    table.style.width = layout.widths.reduce((a,b) => a + b, 64) + "px";
    table.style.fontFamily = '"Noto Sans CJK JP", sans-serif';
    table.style.fontSize = "11pt";
    const group = element("colgroup");
    for (const width of [64, ...layout.widths]) {
      const col = element("col");
      col.style.width = width + "px";
      group.append(col);
    }
    table.append(group);
  }
  const head = table.createTHead().insertRow();
  head.append(element("th"));
  for (let x=left; x<right; x++) {
    const th = element("th", column(x));
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  grid.forEach((row, y) => {
    const tr = body.insertRow();
    if (styled) tr.style.height = layout.heights[y] + "px";
    const th = element("th", String(top + y + 1));
    th.scope = "row";
    if (styled) {
      th.style.padding = "0 2px";
      if (layout.rtl) {
        th.style.left = "auto";
        th.style.right = "0";
      }
    }
    tr.append(th);
    for (const cell of row) {
      if (cell === false) continue;
      const node = cell ?? element("td");
      if (!cell && styled) decorate(node, null);
      tr.append(node);
    }
  });
  root.append(table);
}

function slide(data, root) {
  const hasMedia = Object.hasOwn(data, "media");
  fields(data, "kind", "size", "items", ...(hasMedia ? ["media"] : []));
  const [cx, cy] = list(data.size, 2, 2);
  requireValid([cx,cy].every(n => Number.isInteger(n) && n >= 914400 && n <= 51206400));
  const budget = {media:hasMedia ? list(data.media,32,1) : [], used:new Set(), pixels:16_000_000};
  let pixels = 0;
  for (const bitmap of budget.media) {
    requireValid(bitmap instanceof ImageBitmap && [bitmap.width, bitmap.height].every(n => n > 0 && n <= 4096));
    pixels += bitmap.width * bitmap.height;
  }
  requireValid(pixels <= 8_000_000);
  const svg = (name, attrs = {}) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const drawing = svg("svg", {role:"group", viewBox:[0,0,cx,cy].join(" ")});
  const rgb = color => {
    requireValid(typeof color === "string" && /^[0-9a-f]{6}$/i.test(color));
    return "#" + color;
  };
  let measure;
  const titleFamilies = new Map([
    ["system","system-ui"], ["calibri","Calibri, Carlito"], ["arial","Arial"],
    ["aptos","Aptos"], ["times",'"Times New Roman"'],
    ["pgothic",'"MS PGothic"'], ["pmincho",'"MS PMincho"'], ["meiryo","Meiryo"]
  ]);
  const fallbackFamily = 'system-ui, "Noto Sans CJK JP", sans-serif';
  function fitsLabel(lines, size, available, bold, family, italic) {
    measure ??= element("canvas").getContext("2d");
    if (!measure) return false;
    measure.font = (italic ? "italic " : "") + (bold ? "700 " : "400 ") + "100px " + family;
    return lines.every(line => measure.measureText(line).width * size <= available * 100 + .01);
  }
  function caption(g, kind, value, x, y, size, anchor="middle", color="#192f40", bold=false) {
    const node = svg("text", {class:kind, x, y, fill:color, "text-anchor":anchor,
      "font-size":size, "font-weight":bold ? "700" : "400", "dominant-baseline":"central"});
    node.textContent = value;
    g.append(node);
    return node;
  }
  function columns(g, w, h, plot, series) {
    fields(plot,"min","max","categories","names","colors","labels");
    const {min,max,labels} = plot;
    const names = list(plot.names,6,1), colors = list(plot.colors,names.length,names.length).map(rgb);
    const categories = list(plot.categories,16,1);
    requireValid(min === 0 && Number.isFinite(max) && max >= 1 && max <= 1e12 && labels === true &&
      series.length === names.length && [...names,...categories].every(v=>typeof v==="string" && v.length && v.length<=96));
    g.setAttribute("class","slide-chart");
    const fs = Math.min(w/36,h/20), left = fs*2.85, top = fs, bottom = h - fs*3.6;
    const step = (w-left)/categories.length, bar = step/(names.length+1.5);
    const scale = v => bottom - (bottom-top)*v/max;
    const decade = 10 ** Math.floor(Math.log10(max/8));
    const tick = [1,2,2.5,5,10].map(v=>v*decade).find(v=>v>=max/10);
    for (let i=0;i<=10 && tick*i<=max;i++) {
      const n = Number((tick*i).toPrecision(8)), y = scale(n);
      g.append(svg("line",{x1:left,x2:w,y1:y,y2:y,stroke:"#b6c0c5","stroke-width":fs/18}));
      caption(g,"axis",String(n),left-fs*.35,y,Math.min(fs*.84,fs*3.6/String(n).length),"end");
    }
    categories.forEach((label,j) => caption(g,"category",label,left+step*(j+.5),bottom+fs,
      Math.min(fs,step*.9/label.length)));
    const widths = names.map(name => name.length + 1.65);
    const total = widths.reduce((sum,n) => sum+n,0);
    const legendSize = Math.min(fs,w/total);
    let key = (w-total*legendSize)/2;
    series.forEach((values,i) => {
      requireValid(values.length === categories.length && values.every(v=>v>=0 && v<=max));
      g.append(svg("rect",{x:key,y:h-fs*.55-legendSize*.3,width:legendSize*.6,height:legendSize*.6,fill:colors[i]}));
      caption(g,"legend",names[i],key+legendSize*.85,h-fs*.55,legendSize,"start");
      key += widths[i]*legendSize;
      values.forEach((v,j) => {
        const x = left+step*j+bar*(.75+i), y = scale(v);
        g.append(svg("rect",{class:"slide-bar",x,y,width:bar,height:bottom-y,fill:colors[i]}));
        caption(g,"value",String(v),x+bar/2,y-fs*.5,Math.min(fs*.65,bar*1.5/String(v).length));
      });
    });
  }

  let textBytes = 256 * 1024, remaining = 16384, images = 0, missing = 0, charts = 0, shapes = 0;
  for (const item of list(data.items, 2000)) {
    const pairs = list(item.points,4,4);
    for (const pair of pairs) {
      const [x,y] = list(pair,2,2);
      requireValid(Number.isFinite(x) && Number.isFinite(y) && x>=0 && x<=cx && y>=0 && y<=cy);
    }
    const [[x,y],[x1,y1],[x2,y2],[x3,y3]] = pairs;
    const dx=x1-x, dy=y1-y, ex=x3-x, ey=y3-y;
    const width = Math.hypot(dx,dy), height = Math.hypot(ex,ey);
    requireValid(width>0 && height>0 && dx*ex+dy*ey===0 &&
      Math.abs(x2-x1-ex)<.01 && Math.abs(y2-y1-ey)<.01);
    const w=width/9525, h=height/9525;
    const g=svg("g",{transform:"matrix("+[dx/w,dy/w,ex/h,ey/h,x,y].join(" ")+")"});
    const polygon = svg("polygon",{points:pairs.map(pair=>pair.join(",")).join(" ")});
    drawing.append(polygon);
    if (item.type === "rect") {
      const text = Object.hasOwn(item,"text"), styled = Object.hasOwn(item,"ink");
      fields(item,"type","points","color",...(text?["text"]:[]),...(styled?["ink"]:[]));
      requireValid(!styled || text);
      const title = styled && Object.hasOwn(item.ink, "latin");
      polygon.setAttribute("fill", title && item.color === null ? "none" : rgb(item.color));
      shapes++;
      if (!text) continue;
      requireValid(typeof item.text==="string" && item.text.length>0 && item.text.length<=65536);
      const size = new TextEncoder().encode(item.text).length;
      requireValid(size<=65536 && (textBytes-=size)>=0);
      if (!styled) {
        root.append(element("p", "図形 " + shapes + "　" + item.text));
        continue;
      }
      const explicit = Object.hasOwn(item.ink,"size");
      fields(item.ink,"align","anchor","color","bold",...(explicit ? ["size","left"] : []),
        ...(title ? ["latin","ea","italic","right","top","bottom"] : []));
      const {align,anchor,color,bold,size:points=null,left=null} = item.ink;
      requireValid(["l","ctr","r"].includes(align) && ["t","ctr","b"].includes(anchor) && typeof bold==="boolean");
      requireValid(points === null || (Number.isInteger(points) && points >= 100 && points <= 400000));
      requireValid(left === null || (Number.isInteger(left) && left >= 0 && left <= 2147483647));
      requireValid(!explicit || points !== null || left !== null);
      let family = fallbackFamily, italic = false, right = 9.6, above = 4.8, below = 4.8;
      if (title) {
        const t = item.ink;
        requireValid(explicit && points !== null && color !== null && typeof t.italic === "boolean" &&
          titleFamilies.has(t.latin) && titleFamilies.has(t.ea) &&
          [left,t.right,t.top,t.bottom].every(v=>Number.isInteger(v) && v >= 0 && v <= 2147483647));
        family = [titleFamilies.get(t.latin),titleFamilies.get(t.ea),fallbackFamily].join(", ");
        italic = t.italic;
        right = t.right/9525;
        above = t.top/9525;
        below = t.bottom/9525;
      }
      const lines = item.text.split("\n");
      requireValid(lines.length<=256);
      const ink = color === null ? null : rgb(color);
      // Insets are measured in EMU inside the shape's local coordinate space.
      const start = (left ?? 91440) / 9525, space = w - start - right;
      const xx = align==="ctr"?start+space/2:align==="l"?start:w-right;
      const units = Math.max(1,...lines.map(v=>Array.from(v).reduce((n,ch)=>n+(ch.charCodeAt(0) < 128 ? .58 : 1),0)));
      const fs = points === null ? Math.min(24,space/units,h/(lines.length*1.2)) : points/75;
      const block = fs*1.2*lines.length;
      // Do not silently scale an explicit size or lose the text beyond the box.
      if (ink === null || space <= 0 || fs < 100/75 || (explicit &&
          (block + above + below > h + .001 || !fitsLabel(lines, fs, space, bold, family, italic)))) {
        const row = element("p","図形 " + shapes + "　");
        row.append(element(bold ? "strong" : "span",item.text));
        root.append(row);
        continue;
      }
      const inset = Math.min(4.8,(h-block)/2);
      if (!title) above = below = inset;
      const top = anchor==="ctr"?(h-block+above-below)/2:anchor==="t"?above:h-block-below;
      lines.forEach((v,i)=>{
        const node = caption(g,"slide-label",v,xx,top+(i+.5)*fs*1.2,fs,
          align==="ctr"?"middle":align==="l"?"start":"end",ink,bold);
        if (title) {
          node.style.fontFamily = family;
          node.style.fontStyle = italic ? "italic" : "normal";
        }
      });
      drawing.append(g);
    } else if (item.type === "chart") {
      const plotted = Object.hasOwn(item,"plot");
      fields(item,"type","points","series",...(plotted?["plot"]:[]));
      charts++;
      for (const [i, values] of list(item.series,remaining,1).entries()) {
        list(values,remaining-1,1);
        requireValid(values.every(Number.isFinite));
        remaining -= 1+values.length;
        if (!plotted) root.append(element("p","グラフ "+charts+"　系列 "+(i+1)+"　"+values.join(", ")));
      }
      if (plotted) {
        polygon.setAttribute("fill","none");
        columns(g,w,h,item.plot,item.series);
        drawing.append(g);
        continue;
      }
      polygon.setAttribute("fill","#ffe4b7");
      polygon.setAttribute("stroke","#9d5613");
      polygon.setAttribute("vector-effect","non-scaling-stroke");
    } else {
      requireValid(item.type==="image");
      const rendered = Object.hasOwn(item,"image");
      fields(item,"type","points",...(rendered?["image"]:[]));
      if (rendered) {
        requireValid(++images<=512);
        polygon.setAttribute("fill","none");
        const box=svg("foreignObject",{width:w,height:h});
        box.append(picture([null,item.image,Math.ceil(width),Math.ceil(height)],budget));
        g.append(box);
        drawing.append(g);
      } else {
        missing++;
        polygon.setAttribute("fill","#dce7f2");
        polygon.setAttribute("stroke","#466586");
        polygon.setAttribute("vector-effect","non-scaling-stroke");
      }
    }
  }
  requireValid(budget.used.size===budget.media.length);
  if (!drawing.childNodes.length) {
    root.append(element("p", "表示できる図形はありません。"));
    return;
  }
  const summary = "図形 " + shapes + " 個 ／ 画像 " + images + " 個 ／ 画像の代替枠 " + missing + " 個 ／ グラフ " + charts + " 個";
  drawing.setAttribute("aria-label", summary);
  root.prepend(drawing, element("p", summary));
}

function report(state, message) {
  if (state !== "ready") byId("omissions")?.remove();
  status.dataset.state = state;
  status.textContent = message;
  byId("empty").hidden = state !== "idle";
  preview.hidden = state !== "ready";
}
function stop() {
  if (!job) return;
  const active = job;
  job = null;
  clearTimeout(active.timer);
  active.worker.terminate();
}
function load() {
  stop();
  discardPreview();
  const {kind, source} = current;
  const number = kind === 1 ? 1 : index.valueAsNumber;
  const area = kind === 2 ? range.value.trim().toUpperCase() : "";
  if (!Number.isInteger(number) || number < 1 || number > 2147483647) {
    report("error", unit.textContent + "は 1 以上の整数で指定してください。");
    return;
  }
  let requested;
  if (kind === 2) {
    try {
      requested = bounds(area);
    } catch {
      report("error", "表示範囲を A1 または A1:H20 の形式で指定してください。最大 50 列 × 200 行です。");
      return;
    }
  }
  report("loading", "文書を読み込んでいます…");
  const broken = "読み込めませんでした。文書の形式や指定した番号を確認してください。";
  try {
    const worker = new Worker("./worker.js");
    // Each new request owns a distinct worker, including repeated opens of the same file.
    job = {worker};
    const fail = message => {
      if (job?.worker !== worker) return;
      stop();
      report("error", message);
    };
    job.timer = setTimeout(() => fail("読み込みが 10 秒を超えたため中止しました。"), 10000);
    worker.onerror = event => {
      event.preventDefault();
      fail(broken);
    };
    worker.onmessageerror = () => fail(broken);
    worker.onmessage = ({data}) => {
      try {
        if (job?.worker !== worker) return;
        stop();
        if (Object.hasOwn(data, "error")) {
          fields(data, "error");
          const message = data.error === "limit" ? "文書の内容が表示上限を超えています。" :
            data.error === "unsupported" ? "この文書には検証版で扱えない形式や機能があります。" : broken;
          const reason = kind === 2 ? "非表示設定や未対応の書式などを確認してください。" :
            kind === 3 ? "非表示設定やスライド境界をまたぐ図形などを確認してください。" : "";
          report("error", message + (data.error === "unsupported" ? reason : ""));
          return;
        }
        requireValid(data.kind === kind);
        const fragment = document.createDocumentFragment();
        const notes = kind === 1 ? word(data, fragment) : null;
        if (kind === 2) sheet(data, fragment, requested);
        if (kind === 3) slide(data, fragment);
        const location = kind === 1 ? "本文" :
          kind === 2 ? "シート " + number + " ／ " + area : "スライド " + number;
        preview.replaceChildren(fragment);
        preview.scrollTop = preview.scrollLeft = 0;
        if (notes) status.after(notes.details);
        report("ready", kind === 1 && !notes ? "本文を表示しました。" : location + "を部分表示しています。" +
          (notes ? notes.summary + "を省略しました。" :
            kind === 2 ? "再計算していません。保存値が古い場合があります。" :
            "文字の位置と寸法は近似です。対応外の画像は代替枠、グラフは系列値のみで、軸・単位・凡例を省略する場合があります。"));
      } catch {
        discardPreview();
        report("error", broken);
      } finally {
        if (Array.isArray(data?.media)) {
          for (const image of data.media) if (image instanceof ImageBitmap) image.close();
        }
      }
    };
    worker.postMessage({generation, request:{file:source, kind, index:number-1, range:area}});
  } catch {
    stop();
    report("error", broken);
  }
}

function reset() {
  stop();
  current = null;
  file.value = "";
  discardPreview();
  byId("name").textContent = "ファイル未選択";
  options.hidden = true;
  index.value = "1";
  range.value = "A1:H20";
  clear.disabled = true;
  report("idle", "ファイルを選択してください。");
}
file.addEventListener("change", () => {
  const source = file.files[0];
  reset();
  if (!source) return;
  clear.disabled = false;
  byId("name").textContent = source.name;
  const extension = /\.(docx|xlsx|pptx)$/i.exec(source.name);
  if (!extension || !source.size || source.size > 16 * 1024 * 1024) {
    report("error", "空でない 16 MiB 以下の DOCX・XLSX・PPTX ファイルを選んでください。");
    return;
  }
  const kind = ["docx","xlsx","pptx"].indexOf(extension[1].toLowerCase()) + 1;
  if (kind === 1 && wordPaused) {
    report("error", "Word のプレビューは一時停止中です。");
    return;
  }
  current = {source, kind};
  options.hidden = kind === 1;
  unit.textContent = kind === 2 ? "シート番号" : "スライド番号";
  byId("area").hidden = byId("hint").hidden = kind !== 2;
  load();
});
clear.addEventListener("click", () => { reset(); file.focus(); });
byId("apply").addEventListener("click", () => { if (current) load(); });
options.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.isComposing && event.target instanceof HTMLInputElement && current) load();
});


// Never restore a previous document or a pending job from the history cache.
window.addEventListener("pagehide", reset);
function enableReader() {
  if (!document.querySelector('link[rel="stylesheet"]').sheet) {
    report("error", "表示用ファイルを確認できません。再読み込みしてください。");
    return;
  }
  if (wordPaused) {
    file.accept = ".xlsx,.pptx";
    byId("limits").textContent = "XLSX・PPTX ／ 最大 16 MiB";
    document.querySelector(".notice").textContent = "Word のプレビューは一時停止中です。Excel と PowerPoint は引き続き使用できます。";
  }
  file.disabled = false;
  reset();
}
if (document.readyState === "complete") enableReader();
else window.addEventListener("load", enableReader, {once:true});
