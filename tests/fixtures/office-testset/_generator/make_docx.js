// Word 試験資料4件を作る。内容はすべて架空。
const fs = require("fs");
const path = require("path");
const d = require("docx");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, Header, Footer, PageNumber, ImageRun, PageBreak,
  LevelFormat, PageOrientation, TableOfContents, FootnoteReferenceRun, ExternalHyperlink,
  VerticalAlign, TextDirection, TabStopType, SectionType, UnderlineType, LineRuleType,
} = d;

const OUT = process.argv[2];
const IMG = process.argv[3];
fs.mkdirSync(OUT, { recursive: true });
const img = (f) => fs.readFileSync(path.join(IMG, f));
const save = async (doc, name) => {
  fs.writeFileSync(path.join(OUT, name), await Packer.toBuffer(doc));
  console.log("wrote", name);
};
const P = (text, opt = {}) => new Paragraph({ children: [new TextRun({ text, ...(opt.run || {}) })], ...opt.para });
const cell = (text, w, o = {}) => new TableCell({
  width: { size: w, type: WidthType.DXA },
  shading: o.fill ? { type: ShadingType.CLEAR, color: "auto", fill: o.fill } : undefined,
  verticalAlign: o.v || VerticalAlign.CENTER,
  columnSpan: o.span, rowSpan: o.rowSpan,
  textDirection: o.dir,
  margins: { top: 60, bottom: 60, left: 100, right: 100 },
  borders: o.borders,
  children: (Array.isArray(text) ? text : [text]).map((t) => new Paragraph({
    alignment: o.align || AlignmentType.LEFT,
    children: [new TextRun({ text: t, bold: o.bold, color: o.color, size: o.size, font: o.font })],
  })),
});

// ---------------------------------------------------------------- 01 報告書（明朝・堅め）
async function report() {
  const W = 9026; // A4 幅 11906 − 余白 1440×2
  const cols = [2600, 1600, 1600, 1600, 1626];
  const rows = [
    ["拠点", "4月", "5月", "6月", "前年同期比"],
    ["北部センター", "1,240", "1,315", "1,402", "108.2%"],
    ["中央センター", "2,018", "1,976", "2,110", "101.5%"],
    ["南部センター", "  860", "  912", "  955", " 96.4%"],
    ["合計", "4,118", "4,203", "4,467", "102.9%"],
  ];
  const table = new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: cols,
    rows: rows.map((r, i) => new TableRow({
      tableHeader: i === 0,
      children: r.map((t, j) => cell(t, cols[j], {
        fill: i === 0 ? "1F3864" : i === rows.length - 1 ? "D9E2F3" : (i % 2 ? "FFFFFF" : "F2F2F2"),
        color: i === 0 ? "FFFFFF" : undefined, bold: i === 0 || i === rows.length - 1,
        align: j === 0 ? AlignmentType.LEFT : AlignmentType.RIGHT,
      })),
    })),
  });
  const body = [];
  const para = (t) => body.push(new Paragraph({ indent: { firstLine: 210 }, spacing: { after: 120, line: 360 }, children: [new TextRun(t)] }));
  body.push(new Paragraph({ style: "Title", children: [new TextRun("第2四半期 点検業務報告書")] }));
  body.push(new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun("2026年7月10日　設備保全部")] }));
  body.push(new TableOfContents("目次", { hyperlink: true, headingStyleRange: "1-2" }));
  body.push(new Paragraph({ children: [new PageBreak()] }));
  body.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("1. 概要")] }));
  para("本報告書は、2026年4月から6月までに実施した定期点検の件数と、点検で見つかった不具合の傾向をまとめたものです。数値はすべて試験用の架空データです。");
  para("点検件数は前年同期と比べて2.9%増えました。中央センターは6月に臨時点検が重なり、四半期で最も多い2,110件でした。");
  body.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("1.1 拠点別の点検件数")] }));
  body.push(table);
  body.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 80, after: 240 }, children: [new TextRun({ text: "表1　拠点別の点検件数（件）", size: 18, color: "595959" })] }));
  body.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("1.2 主な指摘事項")] }));
  ["弁の作動不良（12件）", "表示器の電池切れ（9件）", "配管の外面腐食（5件）"].forEach((t) =>
    body.push(new Paragraph({ numbering: { reference: "num", level: 0 }, children: [new TextRun(t)] })));
  body.push(new Paragraph({ numbering: { reference: "num", level: 1 }, children: [new TextRun("うち3件は塗装の補修で対応済み")] }));
  body.push(new Paragraph({ numbering: { reference: "num", level: 1 }, children: [new TextRun("残る2件は第3四半期に交換予定")] }));
  body.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("2. 今後の対応")] }));
  para("弁の作動不良は、特定の型番に集中しています。第3四半期は該当型番を優先して点検し、交換の要否を判断します。");
  body.push(new Paragraph({ spacing: { after: 120 }, children: [
    new TextRun("強調の確認："), new TextRun({ text: "太字", bold: true }), new TextRun("、"),
    new TextRun({ text: "斜体", italics: true }), new TextRun("、"),
    new TextRun({ text: "下線", underline: {} }), new TextRun("、"),
    new TextRun({ text: "二重下線", underline: { type: UnderlineType.DOUBLE } }), new TextRun("、"),
    new TextRun({ text: "取り消し線", strike: true }), new TextRun("、"),
    new TextRun({ text: "蛍光ペン", highlight: "yellow" }), new TextRun("、"),
    new TextRun({ text: "上付き", superScript: true }), new TextRun("と"),
    new TextRun({ text: "下付き", subScript: true }), new TextRun("、H"),
    new TextRun({ text: "2", subScript: true }), new TextRun("O、m"),
    new TextRun({ text: "3", superScript: true }), new TextRun("。"),
  ] }));
  body.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("2.1 長い本文の折り返し")] }));
  for (let i = 0; i < 6; i++) para("この段落は自動改ページと行の折り返しを確かめるための文章です。句読点が行頭に来ないか、英数字の Inspection-2026 や 1,234.5mm が途中で分かれないか、全角と半角が混ざっても行の高さがそろうかを確認してください。");
  const doc = new Document({
    creator: "miruplex test", title: "第2四半期 点検業務報告書",
    styles: {
      default: { document: { run: { font: { ascii: "Times New Roman", eastAsia: "游明朝", hAnsi: "Times New Roman" }, size: 21 } } },
      paragraphStyles: [
        { id: "Title", name: "Title", basedOn: "Normal", run: { size: 40, bold: true, font: { eastAsia: "游ゴシック", ascii: "Arial" } }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 2400, after: 240 }, keepNext: true } },
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 28, bold: true, color: "1F3864", font: { eastAsia: "游ゴシック", ascii: "Arial" } }, paragraph: { spacing: { before: 360, after: 120 }, keepNext: true, outlineLevel: 0, border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: "1F3864", space: 4 } } } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 24, bold: true, font: { eastAsia: "游ゴシック", ascii: "Arial" } }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
      ],
    },
    numbering: { config: [{ reference: "num", levels: [
      { level: 0, format: LevelFormat.DECIMAL_ENCLOSED_CIRCLE, text: "%1", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 420, hanging: 420 } } } },
      { level: 1, format: LevelFormat.BULLET, text: "・", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 840, hanging: 420 } } } },
    ] }] },
    features: { updateFields: true },
    sections: [{
      properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } }, titlePage: true },
      headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: "社外秘（試験用の架空資料）", size: 16, color: "808080" })] })] }) },
      footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT, " / ", PageNumber.TOTAL_PAGES], size: 18 })] })] }) },
      children: body,
    }],
  });
  await save(doc, "docx-01_報告書_明朝_目次表番号.docx");
}

// ---------------------------------------------------------------- 02 チラシ（2段組・色・画像）
async function flyer() {
  const accent = "C0562F";
  const doc = new Document({
    creator: "miruplex test", title: "秋のパンフェア",
    styles: { default: { document: { run: { font: { ascii: "Arial", eastAsia: "メイリオ", hAnsi: "Arial" }, size: 22, color: "3B2A20" } } } },
    background: { color: "FFF8EE" },
    sections: [
      {
        properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 720, bottom: 720, left: 900, right: 900 } } },
        children: [
          new Paragraph({ alignment: AlignmentType.CENTER, shading: { type: ShadingType.CLEAR, fill: accent, color: "auto" }, spacing: { after: 0 }, children: [new TextRun({ text: " AUTUMN BAKERY FAIR ", color: "FFFFFF", bold: true, size: 28, characterSpacing: 60 })] }),
          new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 240, after: 120 }, children: [new TextRun({ text: "秋のパンフェア", bold: true, size: 72, color: accent })] }),
          new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 240 }, children: [new TextRun({ text: "10月3日（土）〜10月12日（月・祝）　架空の店「こむぎ舎」", size: 26 })] }),
          new Paragraph({ alignment: AlignmentType.CENTER, children: [new ImageRun({ type: "png", data: img("bread.png"), transformation: { width: 300, height: 300 }, altText: { title: "パンのイラスト", description: "丸いパンとロールパンのイラスト", name: "bread" } })] }),
        ],
      },
      {
        properties: { type: SectionType.CONTINUOUS, column: { space: 600, count: 2, separate: true } },
        children: [
          new Paragraph({ spacing: { before: 240 }, children: [new TextRun({ text: "期間限定メニュー", bold: true, size: 30, color: accent })] }),
          ...[["栗とほうじ茶のデニッシュ", "¥380"], ["さつまいもの塩バターロール", "¥240"], ["かぼちゃのベーグル", "¥290"], ["りんごとくるみのカンパーニュ", "¥560"], ["洋梨のタルト（1切れ）", "¥450"]].map(([n, p]) =>
            new Paragraph({ tabStops: [{ type: TabStopType.RIGHT, position: 4600, leader: "dot" }], spacing: { after: 100 }, children: [new TextRun(n), new TextRun({ text: `\t${p}`, bold: true })] })),
          new Paragraph({ spacing: { before: 200 }, children: [new TextRun({ text: "※価格は税込みです。", size: 18, italics: true })] }),
          new Paragraph({ children: [new TextRun({ text: "", break: 0 })], pageBreakBefore: false, columnBreakBefore: true }),
          new Paragraph({ children: [new TextRun({ text: "ご来店特典", bold: true, size: 30, color: accent })] }),
          new Paragraph({ spacing: { after: 120 }, children: [new TextRun("期間中に1,000円以上お買い上げのお客さまに、次回使える100円引き券をお渡しします。")] }),
          new Paragraph({ border: { top: { style: BorderStyle.DASHED, size: 8, color: accent, space: 6 }, bottom: { style: BorderStyle.DASHED, size: 8, color: accent, space: 6 }, left: { style: BorderStyle.DASHED, size: 8, color: accent, space: 6 }, right: { style: BorderStyle.DASHED, size: 8, color: accent, space: 6 } }, alignment: AlignmentType.CENTER, shading: { type: ShadingType.CLEAR, fill: "FCE4D6", color: "auto" }, spacing: { before: 200, after: 200 }, children: [new TextRun({ text: "100円引き券", bold: true, size: 36 }), new TextRun({ text: "（点線の枠と網掛け）", size: 18, break: 1 })] }),
          new Paragraph({ children: [new TextRun({ text: "営業時間", bold: true, size: 30, color: accent })] }),
          new Paragraph({ children: [new TextRun("8:00〜18:00（火曜定休）")] }),
          new Paragraph({ spacing: { before: 120 }, children: [new TextRun({ text: "小さい文字（7pt）の確認：パンの原材料に小麦・卵・乳を含みます。", size: 14 })] }),
        ],
      },
      {
        properties: { type: SectionType.CONTINUOUS, column: { count: 1 } },
        children: [
          new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 400 }, children: [new ImageRun({ type: "png", data: img("mark_alpha.png"), transformation: { width: 64, height: 64 }, altText: { title: "マーク", description: "透過付きの円形マーク", name: "mark" } }), new TextRun({ text: "　透過PNGと文字の並び", size: 20, color: "8C6E5A" })] }),
        ],
      },
    ],
  });
  await save(doc, "docx-02_チラシ_2段組_背景色画像.docx");
}

// ---------------------------------------------------------------- 03 技術仕様（英日混在・コード・脚注・横向き）
async function spec() {
  const code = (t) => new Paragraph({ shading: { type: ShadingType.CLEAR, fill: "F3F4F6", color: "auto" }, spacing: { after: 0, line: 260, lineRule: LineRuleType.AUTO }, indent: { left: 240 }, children: [new TextRun({ text: t, font: "Courier New", size: 18 })] });
  const H = (lvl, t) => new Paragraph({ heading: lvl, children: [new TextRun(t)] });
  const T = (...runs) => new Paragraph({ spacing: { after: 120 }, children: runs.map((r) => typeof r === "string" ? new TextRun(r) : r) });
  const wide = [1500, 2200, 1300, 1300, 6638];
  const apiRows = [
    ["Method", "Path", "Auth", "Rate", "Description（説明）"],
    ["GET", "/v1/meters/{id}", "Bearer", "60/min", "メーター1件の最新値を返す。存在しない ID は 404。"],
    ["GET", "/v1/meters?since=", "Bearer", "10/min", "指定時刻以降に更新されたメーターを最大500件返す。"],
    ["POST", "/v1/readings", "HMAC", "120/min", "検針値を登録する。同じ reading_id の再送は 200 で冪等に処理する。"],
    ["DELETE", "/v1/readings/{id}", "Admin", "5/min", "誤登録の取り消し。監査ログに理由を残す。"],
  ];
  const doc = new Document({
    creator: "miruplex test", title: "Meter API Specification",
    styles: {
      default: { document: { run: { font: { ascii: "Calibri", hAnsi: "Calibri", eastAsia: "Yu Gothic" }, size: 21 } } },
      paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", run: { size: 32, bold: true, color: "0F766E" }, paragraph: { spacing: { before: 300, after: 120 }, keepNext: true, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", run: { size: 26, bold: true, color: "134E4A" }, paragraph: { spacing: { before: 240, after: 80 }, keepNext: true, outlineLevel: 1 } },
        { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", run: { size: 22, bold: true, italics: true }, paragraph: { spacing: { before: 200, after: 60 }, keepNext: true, outlineLevel: 2 } },
      ],
    },
    numbering: { config: [{ reference: "nest", levels: [
      { level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 360 } } } },
      { level: 1, format: LevelFormat.LOWER_LETTER, text: "%2)", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } },
      { level: 2, format: LevelFormat.LOWER_ROMAN, text: "%3.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1080, hanging: 360 } } } },
      { level: 3, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1440, hanging: 360 } } } },
    ] }] },
    footnotes: {
      1: { children: [new Paragraph("時刻はすべて UTC の ISO 8601 形式（例：2026-12-21T09:00:00Z）で表す。")] },
      2: { children: [new Paragraph("HMAC-SHA256 で本文全体に署名する。鍵の配布方法は本書の対象外。")] },
    },
    sections: [
      {
        properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1080, bottom: 1080, left: 1080, right: 1080 } } },
        headers: { default: new Header({ children: [new Paragraph({ tabStops: [{ type: TabStopType.RIGHT, position: 10080 }], children: [new TextRun({ text: "Meter API Spec v0.3 (draft)", size: 16 }), new TextRun({ text: "\t架空の仕様書", size: 16 })] })] }) },
        footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ children: ["Page ", PageNumber.CURRENT], size: 16 })] })] }) },
        children: [
          new Paragraph({ children: [new TextRun({ text: "Meter API Specification", bold: true, size: 48, color: "0F766E" })] }),
          new Paragraph({ spacing: { after: 240 }, children: [new TextRun({ text: "メーター検針 API 仕様書（US Letter、英日混在）", size: 24, color: "6B7280" })] }),
          H(HeadingLevel.HEADING_1, "1. Overview　概要"),
          T("この API は、検針値の登録と参照を提供する。時刻の表記は脚注を参照", new FootnoteReferenceRun(1), "。認証方式は Bearer token と HMAC", new FootnoteReferenceRun(2), " の2種類。"),
          T("参考：", new ExternalHyperlink({ link: "https://example.com/spec/meter-api", children: [new TextRun({ text: "https://example.com/spec/meter-api", style: "Hyperlink", color: "0563C1", underline: {} })] }), "（example.com の架空リンク）"),
          H(HeadingLevel.HEADING_2, "1.1 Processing steps"),
          ...[[0, "Validate the request"], [1, "Content-Type が application/json であること"], [1, "本文が 64 KiB 以下であること"], [2, "超えた場合は 413 を返す"], [3, "Retry-After は付けない"], [0, "Persist the reading"], [1, "reading_id で重複を判定する"], [0, "Return the response"]].map(([l, t]) => new Paragraph({ numbering: { reference: "nest", level: l }, children: [new TextRun(t)] })),
          H(HeadingLevel.HEADING_2, "1.2 Request example"),
          code("POST /v1/readings HTTP/1.1"),
          code("Content-Type: application/json"),
          code("X-Signature: 7f3a…c21e"),
          code(""),
          code("{"),
          code("  \"reading_id\": \"R-20261221-0001\","),
          code("  \"meter_id\": \"M-000123\","),
          code("  \"value\": 1234.567,          // m³"),
          code("  \"read_at\": \"2026-12-21T09:00:00Z\""),
          code("}"),
          H(HeadingLevel.HEADING_3, "Inline code and mixed scripts"),
          T("関数 ", new TextRun({ text: "parse_reading()", font: "Courier New", shading: { type: ShadingType.CLEAR, fill: "E5E7EB", color: "auto" } }), " は値が負のとき ", new TextRun({ text: "ValueError", font: "Courier New" }), " を送出する。Ελληνικά、Русский、한국어、العربية の混在も表示できるか確認する。"),
          T(new TextRun({ text: "非常に長い英単語の折り返し：", bold: true }), "Supercalifragilisticexpialidocious_and_an_even_longer_identifier_without_any_spaces_0123456789"),
        ],
      },
      {
        properties: { page: { size: { width: 12240, height: 15840, orientation: PageOrientation.LANDSCAPE }, margin: { top: 1080, bottom: 1080, left: 1080, right: 1080 } } },
        children: [
          H(HeadingLevel.HEADING_1, "2. Endpoints（横向きページ）"),
          new Table({ width: { size: 12938, type: WidthType.DXA }, columnWidths: wide, rows: apiRows.map((r, i) => new TableRow({ tableHeader: i === 0, children: r.map((t, j) => cell(t, wide[j], { fill: i === 0 ? "0F766E" : undefined, color: i === 0 ? "FFFFFF" : undefined, bold: i === 0, font: j < 2 && i > 0 ? "Courier New" : undefined, size: 19 })) })) }),
          new Paragraph({ spacing: { before: 200 }, children: [new TextRun("このページだけ横向き（Landscape）のセクションです。次のページで縦向きに戻ります。")] }),
        ],
      },
      {
        properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1080, bottom: 1080, left: 1080, right: 1080 } } },
        children: [
          H(HeadingLevel.HEADING_1, "3. Change log"),
          T("v0.3：DELETE を追加。v0.2：since パラメーターを追加。v0.1：初版。"),
          new Paragraph({ alignment: AlignmentType.JUSTIFIED, children: [new TextRun("両端揃え（Justified）の段落：This paragraph mixes English words and 日本語の文章 so that the renderer has to distribute spaces between words while keeping Japanese characters evenly spaced across the full width of the line.")] }),
          new Paragraph({ alignment: AlignmentType.DISTRIBUTE, children: [new TextRun("均等割り付けの段落")] }),
        ],
      },
    ],
  });
  await save(doc, "docx-03_技術仕様_英日混在_脚注横向き.docx");
}

// ---------------------------------------------------------------- 04 申込書（罫線・結合セル・縦書きセル）
async function form() {
  const W = 9638; // A4 − 余白 1134×2
  const thick = { style: BorderStyle.SINGLE, size: 12, color: "000000" };
  const thin = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
  const dotted = { style: BorderStyle.DOTTED, size: 4, color: "000000" };
  const B = (t = thin, b = thin, l = thin, r = thin) => ({ top: t, bottom: b, left: l, right: r });
  const c = [900, 1800, 2400, 1700, 2838];
  const label = (t, w, o = {}) => cell(t, w, { fill: "EDEDED", bold: true, align: AlignmentType.CENTER, borders: B(), ...o });
  const blank = (w, o = {}) => cell(o.text || "", w, { borders: B(), ...o });
  const doc = new Document({
    creator: "miruplex test", title: "施設利用申込書",
    styles: { default: { document: { run: { font: { ascii: "MS Mincho", eastAsia: "ＭＳ 明朝", hAnsi: "MS Mincho" }, size: 21 } } } },
    sections: [{
      properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
      children: [
        new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun("様式第3号")] }),
        new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 240 }, children: [new TextRun({ text: "施 設 利 用 申 込 書", size: 36, bold: true, font: { eastAsia: "ＭＳ ゴシック" } })] }),
        new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { after: 120 }, children: [new TextRun("令和　　年　　月　　日")] }),
        new Paragraph({ children: [new TextRun("（架空）みなと台地区センター所長　様")] }),
        new Paragraph({ spacing: { after: 200 }, indent: { left: 4800 }, children: [new TextRun("申込者　氏名　＿＿＿＿＿＿＿＿＿＿＿＿＿")] }),
        new Table({
          width: { size: W, type: WidthType.DXA }, columnWidths: c,
          borders: { top: thick, bottom: thick, left: thick, right: thick, insideHorizontal: thin, insideVertical: thin },
          rows: [
            new TableRow({ height: { value: 1800, rule: "atLeast" }, children: [
              cell("申込者", c[0], { fill: "D9D9D9", bold: true, align: AlignmentType.CENTER, rowSpan: 3, dir: TextDirection.TOP_TO_BOTTOM_RIGHT_TO_LEFT, borders: B(thick, thick, thick, thin) }),
              label("ふりがな", c[1], { borders: B(thick, dotted, thin, thin) }),
              blank(c[2] + c[3] + c[4], { span: 3, borders: B(thick, dotted, thin, thick) }),
            ] }),
            new TableRow({ height: { value: 700, rule: "atLeast" }, children: [label("団体名・氏名", c[1], { borders: B(dotted) }), blank(c[2] + c[3] + c[4], { span: 3, borders: B(dotted, thin, thin, thick) })] }),
            new TableRow({ height: { value: 600, rule: "atLeast" }, children: [label("電話番号", c[1]), blank(c[2]), label("人数", c[3]), blank(c[4], { text: "　　　　　　名", align: AlignmentType.RIGHT, borders: B(thin, thin, thin, thick) })] }),
            new TableRow({ height: { value: 600, rule: "atLeast" }, children: [
              cell("利用内容", c[0], { fill: "D9D9D9", bold: true, align: AlignmentType.CENTER, rowSpan: 3, dir: TextDirection.TOP_TO_BOTTOM_RIGHT_TO_LEFT, borders: B(thick, thick, thick, thin) }),
              label("利用日時", c[1], { borders: B(thick) }),
              blank(c[2] + c[3] + c[4], { span: 3, text: "　　月　　日（　　）　　時　　分 〜 　　時　　分", borders: B(thick, thin, thin, thick) }),
            ] }),
            new TableRow({ height: { value: 600, rule: "atLeast" }, children: [label("利用施設", c[1]), blank(c[2] + c[3] + c[4], { span: 3, text: "□ 会議室A　　□ 会議室B　　■ 多目的ホール　　□ 調理室", borders: B(thin, thin, thin, thick) })] }),
            new TableRow({ height: { value: 1400, rule: "atLeast" }, children: [label("目的", c[1], { borders: B(thin, thick) }), blank(c[2] + c[3] + c[4], { span: 3, v: VerticalAlign.TOP, text: ["地域の子ども向け工作教室", "（上揃えの複数行セル）"], borders: B(thin, thick, thin, thick) })] }),
          ],
        }),
        new Paragraph({ spacing: { before: 200, after: 80 }, children: [new TextRun({ text: "※ 以下は職員記入欄", size: 18 })] }),
        new Table({
          width: { size: 6000, type: WidthType.DXA }, columnWidths: [1500, 1500, 1500, 1500], alignment: AlignmentType.RIGHT,
          rows: [
            new TableRow({ children: ["受付", "確認", "許可", "備考"].map((t) => label(t, 1500)) }),
            new TableRow({ height: { value: 1100, rule: "exact" }, children: [blank(1500), blank(1500), cell("済", 1500, { align: AlignmentType.CENTER, color: "C00000", bold: true, size: 32, borders: B() }), blank(1500)] }),
          ],
        }),
        new Paragraph({ spacing: { before: 300 }, children: [new TextRun({ text: "注意事項", bold: true })] }),
        ...["利用日の1か月前から3日前までに提出してください。", "飲食は調理室と多目的ホールに限ります。", "この様式は試験用の架空のものです。"].map((t, i) => new Paragraph({ indent: { left: 420, hanging: 420 }, children: [new TextRun(`${"１２３"[i]}　${t}`)] })),
      ],
    }],
  });
  await save(doc, "docx-04_申込書_罫線結合セル縦書き.docx");
}

(async () => { await report(); await flyer(); await spec(); await form(); })().catch((e) => { console.error(e); process.exit(1); });
