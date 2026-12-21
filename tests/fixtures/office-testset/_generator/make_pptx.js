// PowerPoint 試験資料4件を作る。内容はすべて架空。
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.PPTX_SKILL + "/scripts/apply_theme.js");

const OUT = process.argv[2];
const IMG = process.argv[3];
const img = (f) => path.join(IMG, f);
const out = (f) => path.join(OUT, f);

// ---------------------------------------------------------------- 01 提案書（テーマ・レイアウト・表・グラフ）
async function proposal() {
  const THEME = {
    name: "Miruplex Navy", headFontFace: "游ゴシック", bodyFontFace: "游ゴシック",
    colors: { dk1: "1B1F2A", lt1: "FFFFFF", dk2: "1E2761", lt2: "EEF2FA", accent1: "1E2761", accent2: "3E7CB1", accent3: "F2A541", accent4: "81A4CD", accent5: "54C6A3", accent6: "C84B31", hlink: "3E7CB1", folHlink: "6B5B95" },
  };
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.title = "業務改善のご提案";
  pres.author = "miruplex test";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = pres.SchemeColor;
  pres.defineSlideMaster({
    title: "TITLE", background: { color: C.text2 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.3, w: 11.7, h: 1.4, fontSize: 44, bold: true, color: C.background1 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.8, w: 11.7, h: 0.8, fontSize: 20, color: C.accent4 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "CONTENT", background: { color: C.background1 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.4, w: 12.1, h: 0.9, fontSize: 32, bold: true, color: C.text2, valign: "middle" }, text: "" } },
      { text: { text: "架空の提案書（試験用）", options: { x: 0.6, y: 7.0, w: 6, h: 0.3, fontSize: 10, color: "8A8FA0" } } },
    ],
    slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: "8A8FA0", align: "right" },
  });

  pres.addSection({ title: "はじめに" });
  let s = pres.addSlide({ masterName: "TITLE", sectionTitle: "はじめに" });
  s.addText("検針業務の改善のご提案", { placeholder: "title" });
  s.addText("2027年1月　架空の提案（試験用資料）", { placeholder: "body" });
  s.addImage({ path: img("mark_alpha.png"), x: 11.0, y: 0.6, w: 1.5, h: 1.5, altText: "透過マーク" });
  s.addNotes("表紙。テーマ色、レイアウト、透過PNGの確認用。");

  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "はじめに" });
  s.addText("結論：手入力をなくし、月40時間を削減します", { placeholder: "title" });
  [["40", "時間/月", "削減できる作業時間"], ["3", "か月", "導入までの期間"], ["0", "件", "転記ミスの目標"]].forEach(([n, u, l], i) => {
    const x = 0.8 + i * 4.1;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.8, w: 3.7, h: 3.2, fill: { color: C.background2 }, line: { color: C.background2 }, rectRadius: 0.15, shadow: { type: "outer", color: "000000", opacity: 0.15, blur: 6, offset: 3, angle: 90 } });
    s.addText([{ text: n, options: { fontSize: 72, bold: true, color: C.accent2 } }, { text: u, options: { fontSize: 20, color: C.text2 } }], { x, y: 2.1, w: 3.7, h: 1.6, align: "center", valign: "middle", isTextBox: true });
    s.addText(l, { x, y: 3.9, w: 3.7, h: 0.6, align: "center", fontSize: 16, color: C.text1, isTextBox: true });
  });
  s.addText("数値はすべて架空です。", { x: 0.8, y: 5.6, w: 6, h: 0.4, fontSize: 12, italic: true, color: "6B7280", isTextBox: true });

  pres.addSection({ title: "現状と効果" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "現状と効果" });
  s.addText("導入後は月の作業時間が85時間から45時間に減ります", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [
    { name: "現状", labels: ["検針", "転記", "照合", "報告"], values: [30, 25, 18, 12] },
    { name: "導入後", labels: ["検針", "転記", "照合", "報告"], values: [26, 2, 6, 11] },
  ], { x: 0.6, y: 1.5, w: 7.4, h: 5.2, barDir: "col", barGrouping: "clustered", chartColors: ["81A4CD", "1E2761"], showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 11, showLegend: true, legendPos: "b", showTitle: true, title: "業務別の月間作業時間（時間）", titleFontSize: 14, valGridLine: { color: "E5E7EB", size: 0.5 }, catGridLine: { style: "none" }, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", titleFontFace: "+mn-lt", legendFontFace: "+mn-lt" });
  s.addChart(pres.charts.DOUGHNUT, [{ name: "内訳", labels: ["検針", "転記", "照合", "報告"], values: [30, 25, 18, 12] }], { x: 8.4, y: 1.5, w: 4.4, h: 4.0, holeSize: 55, chartColors: ["1E2761", "3E7CB1", "81A4CD", "F2A541"], showPercent: true, showLegend: true, legendPos: "b", showTitle: true, title: "現状の内訳", titleFontSize: 14, dataLabelColor: "FFFFFF", titleFontFace: "+mn-lt", legendFontFace: "+mn-lt" });
  s.addText("転記と照合がほぼなくなります。", { x: 8.4, y: 5.7, w: 4.4, h: 0.8, fontSize: 16, color: C.text1, isTextBox: true });

  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "現状と効果" });
  s.addText("費用は2年目に回収できます", { placeholder: "title" });
  const H = (t) => ({ text: t, options: { bold: true, color: "FFFFFF", fill: { color: "1E2761" }, align: "center" } });
  s.addTable([
    [H("項目"), H("1年目"), H("2年目"), H("3年目")],
    ["導入費用", { text: "1,200万円", options: { align: "right" } }, { text: "—", options: { align: "center" } }, { text: "—", options: { align: "center" } }],
    ["運用費用", { text: "180万円", options: { align: "right" } }, { text: "180万円", options: { align: "right" } }, { text: "180万円", options: { align: "right" } }],
    ["削減効果", { text: "600万円", options: { align: "right" } }, { text: "960万円", options: { align: "right" } }, { text: "960万円", options: { align: "right" } }],
    [{ text: "累計収支", options: { bold: true, fill: { color: "EEF2FA" } } }, { text: "▲780万円", options: { align: "right", color: "C84B31", bold: true, fill: { color: "EEF2FA" } } }, { text: "0万円", options: { align: "right", bold: true, fill: { color: "EEF2FA" } } }, { text: "780万円", options: { align: "right", bold: true, color: "1F7A4D", fill: { color: "EEF2FA" } } }],
  ], { x: 0.8, y: 1.7, w: 11.7, colW: [3.3, 2.8, 2.8, 2.8], fontSize: 16, rowH: 0.6, border: { type: "solid", pt: 0.75, color: "C9CFDD" }, valign: "middle" });
  s.addText("※ 金額は試験用の架空の値です。", { x: 0.8, y: 5.2, w: 8, h: 0.4, fontSize: 12, color: "6B7280", isTextBox: true });

  pres.addSection({ title: "進め方" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "進め方" });
  s.addText("3か月で段階的に切り替えます", { placeholder: "title" });
  ["準備", "試行", "本番"].forEach((t, i) => {
    const x = 0.8 + i * 4.1;
    s.addShape(pres.shapes.CHEVRON, { x, y: 2.0, w: 3.9, h: 1.2, fill: { color: [C.accent4, C.accent2, C.text2][i] }, line: { type: "none" } });
    s.addText(`${i + 1}か月目：${t}`, { x: x + 0.4, y: 2.0, w: 3.1, h: 1.2, fontSize: 20, bold: true, color: "FFFFFF", valign: "middle", isTextBox: true });
  });
  s.addText([
    { text: "端末の配布と操作説明", options: { bullet: true, breakLine: true } },
    { text: "1地区で試行し、手順を見直す", options: { bullet: true, breakLine: true } },
    { text: "試行結果を見て全地区に広げる", options: { bullet: true, breakLine: true } },
    { text: "旧様式は1か月並行して残す", options: { bullet: { indent: 20 }, indentLevel: 1 } },
  ], { x: 0.8, y: 3.7, w: 11.7, h: 2.6, fontSize: 18, color: C.text1, paraSpaceAfter: 8, isTextBox: true });

  s = pres.addSlide({ masterName: "TITLE", sectionTitle: "進め方" });
  s.addText("ご検討をお願いします", { placeholder: "title" });
  s.addText("お問い合わせ：架空の窓口", { placeholder: "body" });

  const f = out("pptx-01_提案書_テーマ表グラフ.pptx");
  await pres.writeFile({ fileName: f });
  await applyTheme(f, THEME);
  console.log("wrote", path.basename(f));
}

// ---------------------------------------------------------------- 02 学習教材（ポップ・図形・矢印・4:3）
async function lesson() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_4x3";
  pres.title = "水のじゅんかん";
  const font = "BIZ UDPゴシック";
  const col = { sky: "4FC3F7", sea: "0277BD", sun: "FFB300", leaf: "66BB6A", ink: "263238", pink: "F06292" };
  const W = 10, Hh = 7.5;

  let s = pres.addSlide();
  s.background = { color: "E1F5FE" };
  s.addShape(pres.shapes.OVAL, { x: 7.2, y: -0.8, w: 3.6, h: 3.6, fill: { color: col.sun } });
  s.addShape(pres.shapes.CLOUD, { x: 0.6, y: 0.6, w: 3.0, h: 1.6, fill: { color: "FFFFFF" }, line: { color: "B3E5FC", width: 2 } });
  s.addShape(pres.shapes.WAVE, { x: -0.2, y: 5.6, w: 10.4, h: 2.2, fill: { color: col.sea } });
  s.addText("水のじゅんかん", { x: 0.5, y: 2.6, w: 9, h: 1.4, fontFace: font, fontSize: 54, bold: true, color: col.ink, align: "center", isTextBox: true });
  s.addText("小学4年 理科（架空の教材）", { x: 0.5, y: 3.9, w: 9, h: 0.6, fontFace: font, fontSize: 22, color: col.sea, align: "center", isTextBox: true });

  s = pres.addSlide();
  s.background = { color: "FFFFFF" };
  s.addText("水はすがたを変えてめぐる", { x: 0.5, y: 0.3, w: 9, h: 0.9, fontFace: font, fontSize: 32, bold: true, color: col.ink, isTextBox: true });
  const nodes = [["海・川", 1.0, 4.9, col.sea], ["水じょう気", 1.0, 1.6, col.sky], ["雲", 6.4, 1.6, "90A4AE"], ["雨・雪", 6.4, 4.9, col.leaf]];
  nodes.forEach(([t, x, y, c]) => {
    s.addShape(pres.shapes.OVAL, { x, y, w: 2.6, h: 1.4, fill: { color: c }, line: { color: "FFFFFF", width: 3 }, shadow: { type: "outer", color: "000000", opacity: 0.25, blur: 4, offset: 2, angle: 45 } });
    s.addText(t, { x, y, w: 2.6, h: 1.4, fontFace: font, fontSize: 24, bold: true, color: "FFFFFF", align: "center", valign: "middle", isTextBox: true });
  });
  const arrow = (x, y, w, h, opt = {}) => s.addShape(pres.shapes.LINE, { x, y, w, h, line: { color: col.ink, width: 3, endArrowType: "triangle", dashType: opt.dash || "solid" }, flipH: opt.flipH, flipV: opt.flipV });
  arrow(2.3, 3.1, 0, 1.7, { flipV: true });
  arrow(3.7, 2.3, 2.6, 0);
  arrow(7.7, 3.1, 0, 1.7);
  arrow(3.7, 5.6, 2.6, 0, { flipH: true, dash: "dash" });
  [["じょうはつ", 0.1, 3.6], ["上空で冷える", 3.8, 1.7], ["ふる", 7.9, 3.6], ["流れてもどる", 3.8, 5.7]].forEach(([t, x, y]) => s.addText(t, { x, y, w: 2.4, h: 0.5, fontFace: font, fontSize: 16, color: col.pink, bold: true, align: "center", isTextBox: true }));

  s = pres.addSlide();
  s.background = { color: "FFF8E1" };
  s.addText("やってみよう", { x: 0.5, y: 0.3, w: 9, h: 0.9, fontFace: font, fontSize: 32, bold: true, color: col.ink, isTextBox: true });
  const steps = ["コップに水を入れる", "ラップでふたをする", "日なたに1時間おく", "ラップの内側を見る"];
  steps.forEach((t, i) => {
    const y = 1.5 + i * 1.35;
    s.addShape(pres.shapes.OVAL, { x: 0.7, y, w: 1.0, h: 1.0, fill: { color: [col.sea, col.sky, col.sun, col.pink][i] } });
    s.addText(String(i + 1), { x: 0.7, y, w: 1.0, h: 1.0, fontFace: "Arial", fontSize: 32, bold: true, color: "FFFFFF", align: "center", valign: "middle", isTextBox: true });
    s.addText(t, { x: 2.0, y, w: 4.6, h: 1.0, fontFace: font, fontSize: 24, color: col.ink, valign: "middle", isTextBox: true });
  });
  s.addShape(pres.shapes.ROUNDED_RECTANGULAR_CALLOUT, { x: 6.6, y: 1.6, w: 3.0, h: 2.0, fill: { color: "FFFFFF" }, line: { color: col.sun, width: 2 } });
  s.addText("どうして水てきがつくのかな？", { x: 6.75, y: 1.7, w: 2.7, h: 1.6, fontFace: font, fontSize: 18, color: col.ink, valign: "middle", isTextBox: true });
  s.addShape(pres.shapes.STAR_5_POINT, { x: 7.4, y: 4.4, w: 1.6, h: 1.6, fill: { color: col.sun }, rotate: 15 });
  s.addShape(pres.shapes.HEART, { x: 8.6, y: 5.9, w: 0.9, h: 0.9, fill: { color: col.pink, transparency: 40 } });

  s = pres.addSlide();
  s.background = { color: "FFFFFF" };
  s.addText("いろいろな図形（表示の確認用）", { x: 0.5, y: 0.3, w: 9, h: 0.9, fontFace: font, fontSize: 28, bold: true, color: col.ink, isTextBox: true });
  const shapes = [pres.shapes.RECTANGLE, pres.shapes.ROUNDED_RECTANGLE, pres.shapes.ISOSCELES_TRIANGLE, pres.shapes.DIAMOND, pres.shapes.HEXAGON, pres.shapes.PENTAGON, pres.shapes.RIGHT_ARROW, pres.shapes.DONUT, pres.shapes.FLOWCHART_DECISION, pres.shapes.CUBE, pres.shapes.CAN, pres.shapes.LIGHTNING_BOLT];
  shapes.forEach((sh, i) => {
    const x = 0.6 + (i % 4) * 2.3, y = 1.5 + Math.floor(i / 4) * 1.9;
    s.addShape(sh, { x, y, w: 1.8, h: 1.4, fill: { color: [col.sea, col.sky, col.sun, col.leaf, col.pink, "9575CD"][i % 6] }, line: { color: col.ink, width: 1 } });
    s.addText(sh, { x: x - 0.2, y: y + 1.4, w: 2.2, h: 0.35, fontSize: 10, fontFace: "Arial", color: "607D8B", align: "center", isTextBox: true });
  });
  await pres.writeFile({ fileName: out("pptx-02_学習教材_図形矢印_4対3.pptx") });
  console.log("wrote pptx-02");
}

// ---------------------------------------------------------------- 03 技術発表（ダーク・背景画像・コード・透明度）
async function tech() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.title = "Rust で作る WASM プレビュー";
  const mono = "Consolas", sans = "Segoe UI", ja = "Meiryo";
  const fg = "E6E6F0", dim = "9AA0B4", acc = "7CE0C3", acc2 = "FF7AB6";

  let s = pres.addSlide();
  s.background = { path: img("bg_dark_gradient.png") };
  s.addText("Rust × WASM で\nOffice をブラウザに", { x: 0.6, y: 1.2, w: 8.8, h: 2.0, fontFace: ja, fontSize: 40, bold: true, color: "FFFFFF", isTextBox: true });
  s.addText("Tech Talk #42（架空のイベント）", { x: 0.6, y: 3.4, w: 8.8, h: 0.5, fontFace: sans, fontSize: 18, color: acc, isTextBox: true });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 4.4, w: 3.2, h: 0.45, fill: { color: "FFFFFF", transparency: 85 }, line: { color: acc, width: 1 } });
  s.addText("speaker: anonymous", { x: 0.6, y: 4.4, w: 3.2, h: 0.45, fontFace: mono, fontSize: 12, color: fg, align: "center", valign: "middle", isTextBox: true });

  s = pres.addSlide();
  s.background = { color: "12141C" };
  s.addText("パース処理の中心", { x: 0.5, y: 0.3, w: 9, h: 0.7, fontFace: ja, fontSize: 28, bold: true, color: "FFFFFF", isTextBox: true });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.5, y: 1.2, w: 5.8, h: 3.9, fill: { color: "1E2130" }, line: { color: "2E3245", width: 1 }, rectRadius: 0.08 });
  const kw = { color: "C792EA" }, ty = { color: "FFCB6B" }, st = { color: "C3E88D" }, cm = { color: "676E95", italic: true }, pl = { color: fg };
  const L = (...parts) => parts.map(([t, o], i) => ({ text: t, options: { ...o, breakLine: i === parts.length - 1 } }));
  s.addText([
    ...L(["// スライド1枚を SVG に変換する", cm]),
    ...L(["pub fn ", kw], ["render", { color: "82AAFF" }], ["(slide: &", pl], ["Slide", ty], [") -> ", pl], ["Result", ty], ["<", pl], ["String", ty], ["> {", pl]),
    ...L(["    let ", kw], ["mut ", kw], ["svg = ", pl], ["String", ty], ["::with_capacity(", pl], ["4096", { color: "F78C6C" }], [");", pl]),
    ...L(["    for ", kw], ["shape ", pl], ["in ", kw], ["slide.shapes() {", pl]),
    ...L(["        svg.push_str(&shape.to_svg()?);", pl]),
    ...L(["    }", pl]),
    ...L(["    Ok(svg)  ", pl], ["// \"完了\"", cm]),
    { text: "}", options: pl },
  ], { x: 0.7, y: 1.35, w: 5.5, h: 3.6, fontFace: mono, fontSize: 12, valign: "top", paraSpaceAfter: 2, isTextBox: true });
  s.addText([
    { text: "ポイント", options: { bold: true, color: acc, fontSize: 18, breakLine: true } },
    { text: "unsafe を使わない", options: { bullet: { code: "25B8" }, breakLine: true } },
    { text: "容量を先に確保する", options: { bullet: { code: "25B8" }, breakLine: true } },
    { text: "エラーは ? で上に返す", options: { bullet: { code: "25B8" } } },
  ], { x: 6.6, y: 1.2, w: 3.0, h: 3.0, fontFace: ja, fontSize: 15, color: fg, paraSpaceAfter: 6, isTextBox: true });

  s = pres.addSlide();
  s.background = { color: "12141C" };
  s.addText("処理時間（ms、架空の測定値）", { x: 0.5, y: 0.3, w: 9, h: 0.7, fontFace: ja, fontSize: 28, bold: true, color: "FFFFFF", isTextBox: true });
  s.addChart(pres.charts.LINE, [
    { name: "JS 版", labels: ["10枚", "50枚", "100枚", "200枚", "400枚"], values: [120, 540, 1100, 2300, 4700] },
    { name: "WASM 版", labels: ["10枚", "50枚", "100枚", "200枚", "400枚"], values: [40, 160, 310, 640, 1300] },
  ], { x: 0.5, y: 1.1, w: 6.2, h: 4.2, chartColors: [acc2, acc], lineSize: 3, lineDataSymbol: "circle", lineDataSymbolSize: 8, plotArea: { fill: { color: "12141C" } }, catAxisLabelColor: dim, valAxisLabelColor: dim, valGridLine: { color: "2E3245", size: 0.5 }, catGridLine: { style: "none" }, showLegend: true, legendPos: "t", legendColor: fg, showValue: false });
  s.addText([{ text: "3.6", options: { fontSize: 60, bold: true, color: acc, breakLine: true } }, { text: "倍速い（400枚時）", options: { fontSize: 16, color: fg } }], { x: 7.0, y: 1.6, w: 2.6, h: 2.4, fontFace: sans, align: "center", valign: "middle", isTextBox: true });
  s.addShape(pres.shapes.OVAL, { x: 7.1, y: 1.5, w: 2.4, h: 2.4, fill: { color: acc, transparency: 88 }, line: { color: acc, width: 1.5, dashType: "dash" } });

  s = pres.addSlide();
  s.background = { path: img("bg_dark_gradient.png") };
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 0, w: 10, h: 5.625, fill: { color: "000000", transparency: 50 } });
  s.addText("Thank you", { x: 0.5, y: 1.6, w: 9, h: 1.2, fontFace: sans, fontSize: 54, bold: true, color: "FFFFFF", align: "center", isTextBox: true, shadow: { type: "outer", color: acc2, opacity: 0.6, blur: 10, offset: 0, angle: 0 } });
  s.addText("https://example.com/talk（架空）", { x: 0.5, y: 3.0, w: 9, h: 0.5, fontFace: mono, fontSize: 16, color: acc, align: "center", isTextBox: true, hyperlink: { url: "https://example.com/talk" } });
  await pres.writeFile({ fileName: out("pptx-03_技術発表_ダーク背景画像コード.pptx") });
  console.log("wrote pptx-03");
}

// ---------------------------------------------------------------- 04 縦長ポスター風（縦書き・回転・写真・表結合・ノート）
async function portrait() {
  const pres = new pptxgen();
  pres.defineLayout({ name: "A4P", width: 8.27, height: 11.69 });
  pres.layout = "A4P";
  pres.title = "山の写真展";
  const mincho = "游明朝", goth = "游ゴシック";
  const ink = "2B2B2B", red = "A23B2A";

  let s = pres.addSlide();
  s.background = { color: "FFFFFF" };
  s.addImage({ path: img("landscape.jpg"), x: 0, y: 0, w: 8.27, h: 6.2, sizing: { type: "cover", w: 8.27, h: 6.2 }, altText: "山と草原の合成イラスト" });
  s.addText("山のある暮らし", { x: 6.6, y: 0.5, w: 1.2, h: 5.2, fontFace: mincho, fontSize: 40, bold: true, color: "FFFFFF", vert: "eaVert", isTextBox: true, shadow: { type: "outer", color: "000000", opacity: 0.5, blur: 4, offset: 2, angle: 45 } });
  s.addText("写　真　展", { x: 5.6, y: 1.6, w: 0.8, h: 3.6, fontFace: mincho, fontSize: 24, color: "FFFFFF", vert: "eaVert", isTextBox: true });
  s.addText("会期　2027年4月1日（木）〜4月18日（日）\n会場　架空市立 みどり台ギャラリー", { x: 0.6, y: 6.6, w: 7.1, h: 1.1, fontFace: goth, fontSize: 16, color: ink, isTextBox: true, lineSpacingMultiple: 1.3 });
  s.addTable([
    [{ text: "開館時間", options: { bold: true, fill: { color: "F2EDE4" } } }, { text: "10:00〜17:00（入館は16:30まで）", options: { colspan: 2 } }],
    [{ text: "休館日", options: { bold: true, fill: { color: "F2EDE4" }, rowspan: 2, valign: "middle" } }, "月曜日", "祝日の場合は翌日"],
    ["4月6日（火）", "展示替えのため"],
    [{ text: "観覧料", options: { bold: true, fill: { color: "F2EDE4" } } }, { text: "一般 500円 / 高校生以下 無料", options: { colspan: 2, color: red, bold: true } }],
  ], { x: 0.6, y: 7.9, w: 7.1, colW: [1.6, 2.6, 2.9], fontFace: goth, fontSize: 12, color: ink, border: { type: "solid", pt: 0.5, color: "B8AFA0" }, rowH: 0.42 });
  s.addText("主催　架空の写真愛好会（試験用の架空資料）", { x: 0.6, y: 10.6, w: 7.1, h: 0.4, fontFace: goth, fontSize: 10, color: "7A7A7A", isTextBox: true });
  s.addText("SAMPLE", { x: 4.6, y: 9.8, w: 3.4, h: 0.8, fontFace: "Arial", fontSize: 40, bold: true, color: red, transparency: 60, rotate: -20, align: "center", isTextBox: true });
  s.addNotes("縦長（A4縦）のスライド。縦書き、写真のトリミング、結合セル、回転と透明の文字を確認する。");

  s = pres.addSlide();
  s.background = { color: "F7F4EE" };
  s.addText("出展作品（一部）", { x: 0.6, y: 0.5, w: 7.1, h: 0.8, fontFace: mincho, fontSize: 28, bold: true, color: ink, isTextBox: true });
  const works = [["朝霧の尾根", "crop"], ["夕立のあと", "contain"], ["雪どけ", "rotate"], ["星の夜", "round"]];
  works.forEach(([t, mode], i) => {
    const x = 0.6 + (i % 2) * 3.65, y = 1.6 + Math.floor(i / 2) * 4.6;
    const o = { path: img("landscape.jpg"), x, y, w: 3.4, h: 3.4, altText: t };
    if (mode === "crop") o.sizing = { type: "crop", x: 0.5, y: 0.3, w: 3.4, h: 3.4 };
    if (mode === "contain") o.sizing = { type: "contain", w: 3.4, h: 3.4 };
    if (mode === "rotate") { o.rotate = 8; o.sizing = { type: "cover", w: 3.4, h: 3.4 }; }
    if (mode === "round") { o.rounding = true; o.sizing = { type: "cover", w: 3.4, h: 3.4 }; }
    s.addShape(pres.shapes.RECTANGLE, { x: x - 0.08, y: y - 0.08, w: 3.56, h: 3.56, fill: { color: "FFFFFF" }, line: { color: "D9D2C3", width: 1 } });
    s.addImage(o);
    s.addText([{ text: t, options: { bold: true, breakLine: true } }, { text: `表示方法：${mode}`, options: { fontSize: 10, color: "7A7A7A" } }], { x, y: y + 3.5, w: 3.4, h: 0.8, fontFace: goth, fontSize: 14, color: ink, isTextBox: true });
  });
  s.addNotes("同じ JPEG を、切り抜き・全体表示・回転・円形の4通りで配置している。");

  s = pres.addSlide();
  s.background = { color: "FFFFFF" };
  s.addText("ごあいさつ", { x: 6.4, y: 0.8, w: 1.1, h: 4.0, fontFace: mincho, fontSize: 28, bold: true, color: ink, vert: "eaVert", isTextBox: true });
  s.addText("山に囲まれた町で暮らす人たちが、四季の風景を撮りためてきました。見慣れた尾根や川も、季節や時間が変わると違う表情を見せます。会場でゆっくりご覧ください。（本文は架空です。縦書きの段落が右から左へ並ぶかを確認します。）", { x: 1.0, y: 0.8, w: 5.2, h: 8.0, fontFace: mincho, fontSize: 18, color: ink, vert: "eaVert", lineSpacingMultiple: 1.6, isTextBox: true });
  s.addText("令和九年三月　写真愛好会", { x: 0.3, y: 5.2, w: 0.7, h: 4.0, fontFace: mincho, fontSize: 14, color: "555555", vert: "eaVert", isTextBox: true });
  s.addText([{ text: "横書きの注記：", options: { bold: true } }, { text: "上の本文は縦書き（eaVert）。数字の 2027 や英字 ABC の向きも確認する。" }], { x: 0.6, y: 10.0, w: 7.1, h: 0.8, fontFace: goth, fontSize: 12, color: "555555", isTextBox: true });
  s.addText("90度回転した文字", { x: -0.9, y: 2.0, w: 3.0, h: 0.5, fontFace: goth, fontSize: 14, color: red, rotate: 90, isTextBox: true });
  await pres.writeFile({ fileName: out("pptx-04_ポスター_A4縦_縦書き写真.pptx") });
  console.log("wrote pptx-04");
}

(async () => { await proposal(); await lesson(); await tech(); await portrait(); })().catch((e) => { console.error(e); process.exit(1); });
