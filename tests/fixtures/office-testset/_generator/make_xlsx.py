"""Excel 試験資料4件を作る。数式には計算済みの値も書き込む（開いた直後のキャッシュ表示を試すため）。"""
import datetime as dt
import math
import random
import sys
from pathlib import Path

import xlsxwriter

OUT = Path(sys.argv[1])
IMG = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
random.seed(7)


# ------------------------------------------------------------ 01 売上集計（数式・条件付き書式・グラフ）
def sales():
    wb = xlsxwriter.Workbook(OUT / "xlsx-01_売上集計_数式条件付き書式グラフ.xlsx")
    wb.set_properties({"title": "店舗別売上集計", "author": "miruplex test"})
    base = {"font_name": "游ゴシック", "font_size": 11}
    f = lambda **k: wb.add_format({**base, **k})
    title = f(bold=True, font_size=16, font_color="#1F4E79")
    head = f(bold=True, bg_color="#1F4E79", font_color="#FFFFFF", align="center", valign="vcenter", border=1, text_wrap=True)
    txt = f(border=1)
    num = f(num_format="#,##0", border=1)
    tot = f(num_format="#,##0", border=1, bold=True, bg_color="#DDEBF7", top=2)
    totl = f(border=1, bold=True, bg_color="#DDEBF7", top=2)
    pct = f(num_format="0.0%", border=1)
    yen = f(num_format='"¥"#,##0;[Red]-"¥"#,##0', border=1)

    ws = wb.add_worksheet("集計")
    ws.set_tab_color("#1F4E79")
    ws.write("A1", "店舗別 月次売上（千円・架空データ）", title)
    ws.write("A2", "数式のセルには計算結果も保存済み。条件付き書式：達成率はアイコン、売上はデータバー、増減は色。", f(font_color="#595959", font_size=9))
    months = ["4月", "5月", "6月", "7月", "8月", "9月"]
    hdr = ["店舗"] + months + ["上期合計", "目標", "達成率", "前月比（9月）"]
    ws.write_row(3, 0, hdr, head)
    ws.set_row(3, 32)
    stores = ["札幌駅前", "仙台一番町", "大宮西口", "横浜みなと", "名古屋栄", "京都四条", "梅田北", "博多中洲"]
    data = []
    targets = []
    for i, s in enumerate(stores):
        r = 4 + i
        vals = [random.randint(800, 2400) for _ in months]
        data.append(vals)
        ws.write(r, 0, s, txt)
        ws.write_row(r, 1, vals, num)
        total = sum(vals)
        target = round(total * random.uniform(0.85, 1.15), -2)
        ws.write_formula(r, 7, f"=SUM(B{r+1}:G{r+1})", num, total)
        targets.append(target)
        ws.write(r, 8, target, num)
        ws.write_formula(r, 9, f"=IF(I{r+1}=0,0,H{r+1}/I{r+1})", pct, total / target)
        ws.write_formula(r, 10, f"=G{r+1}-F{r+1}", yen, vals[5] - vals[4])
    last = 4 + len(stores)
    ws.write(last, 0, "合計", totl)
    sums = [sum(d[c] for d in data) for c in range(6)] + [sum(sum(d) for d in data), sum(targets)]
    for c in range(1, 9):
        col = xlsxwriter.utility.xl_col_to_name(c)
        ws.write_formula(last, c, f"=SUM({col}5:{col}{last})", tot, sums[c - 1])
    ws.write_formula(last, 9, f"=IF(I{last+1}=0,0,H{last+1}/I{last+1})", f(num_format="0.0%", border=1, bold=True, bg_color="#DDEBF7", top=2), sums[6] / sums[7])
    ws.write_formula(last, 10, f"=G{last+1}-F{last+1}", f(num_format='"¥"#,##0;[Red]-"¥"#,##0', border=1, bold=True, bg_color="#DDEBF7", top=2), sum(d[5] - d[4] for d in data))
    ws.set_column("A:A", 14)
    ws.set_column("B:G", 9)
    ws.set_column("H:K", 12)
    ws.freeze_panes(4, 1)
    ws.conditional_format(4, 1, last - 1, 6, {"type": "data_bar", "bar_color": "#5B9BD5", "bar_solid": True})
    ws.conditional_format(4, 9, last - 1, 9, {"type": "icon_set", "icon_style": "3_traffic_lights", "icons": [{"criteria": ">=", "type": "number", "value": 1.0}, {"criteria": ">=", "type": "number", "value": 0.9}]})
    ws.conditional_format(4, 10, last - 1, 10, {"type": "cell", "criteria": "<", "value": 0, "format": wb.add_format({"bg_color": "#FCE4D6"})})
    ws.conditional_format(4, 7, last - 1, 7, {"type": "3_color_scale"})
    ws.write_comment("J4", "目標に対する上期合計の割合。100%以上は緑。", {"x_scale": 1.5})

    ch = wb.add_chart({"type": "column"})
    for i, s in enumerate(stores[:4]):
        ch.add_series({"name": ["集計", 4 + i, 0], "categories": ["集計", 3, 1, 3, 6], "values": ["集計", 4 + i, 1, 4 + i, 6]})
    line = wb.add_chart({"type": "line"})
    line.add_series({"name": "全店合計", "categories": ["集計", 3, 1, 3, 6], "values": ["集計", last, 1, last, 6], "y2_axis": True, "marker": {"type": "circle"}, "line": {"color": "#C00000", "width": 2.25}})
    ch.combine(line)
    ch.set_title({"name": "上位4店舗の月次売上と全店合計"})
    ch.set_y_axis({"name": "店舗（千円）", "num_format": "#,##0"})
    line.set_y2_axis({"name": "全店（千円）"})
    ch.set_legend({"position": "bottom"})
    ch.set_size({"width": 720, "height": 340})
    ws.insert_chart(f"A{last+3}", ch)

    pie = wb.add_chart({"type": "doughnut"})
    pie.add_series({"name": "上期構成比", "categories": ["集計", 4, 0, last - 1, 0], "values": ["集計", 4, 7, last - 1, 7], "data_labels": {"percentage": True}})
    pie.set_title({"name": "上期合計の構成比"})
    pie.set_size({"width": 420, "height": 340})
    ws.insert_chart(f"H{last+3}", pie)

    # 2枚目：別シート参照と名前定義
    ws2 = wb.add_worksheet("前提")
    ws2.write("A1", "消費税率", f(bold=True))
    ws2.write("B1", 0.10, f(num_format="0%", font_color="#0000FF"))
    wb.define_name("消費税率", "=前提!$B$1")
    ws2.write("A2", "全店合計（税込）", f(bold=True))
    total_all = sum(sum(d) for d in data)
    ws2.write_formula("B2", "=集計!H13*(1+消費税率)", f(num_format="#,##0"), total_all * 1.1)
    ws2.set_column("A:A", 18)
    ws2.set_column("B:B", 14)
    wb.close()


# ------------------------------------------------------------ 02 工程表（塗りで描くガント・結合・縦書き）
def gantt():
    wb = xlsxwriter.Workbook(OUT / "xlsx-02_工程表_ガント結合縦書き.xlsx")
    base = {"font_name": "Meiryo UI", "font_size": 9}
    f = lambda **k: wb.add_format({**base, **k})
    ws = wb.add_worksheet("工程表")
    ws.hide_gridlines(2)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(2, 4)
    start = dt.date(2027, 1, 4)
    days = 42
    ws.merge_range(0, 0, 0, 4 + days, "集会所 改修工事 工程表（架空）", f(bold=True, font_size=16, align="left", valign="vcenter"))
    ws.set_row(0, 30)
    ws.write(1, 0, "凡例：", f(bold=True))
    legend = [("設計", "#4472C4"), ("施工", "#ED7D31"), ("検査", "#70AD47"), ("遅れ", "#FF0000")]
    for i, (n, c) in enumerate(legend):
        ws.write(1, 1 + i * 2, "", f(bg_color=c, border=1))
        ws.write(1, 2 + i * 2, n)
    hdr = f(bold=True, bg_color="#404040", font_color="#FFFFFF", align="center", valign="vcenter", border=1, border_color="#808080")
    ws.merge_range(2, 0, 4, 0, "No.", hdr)
    ws.merge_range(2, 1, 4, 1, "区分", hdr)
    ws.merge_range(2, 2, 4, 2, "作業名", hdr)
    ws.merge_range(2, 3, 4, 3, "担当", hdr)
    ws.merge_range(2, 4, 4, 4, "進捗", hdr)
    wd = "月火水木金土日"
    col = 5
    month_start = col
    for i in range(days):
        d = start + dt.timedelta(days=i)
        weekend = d.weekday() >= 5
        fill = "#F2F2F2" if not weekend else ("#DDEBF7" if d.weekday() == 5 else "#FCE4D6")
        ws.write(3, col + i, d.day, f(align="center", border=1, bg_color=fill, border_color="#BFBFBF"))
        ws.write(4, col + i, wd[d.weekday()], f(align="center", border=1, bg_color=fill, border_color="#BFBFBF", font_color="#C00000" if d.weekday() == 6 else "#000000"))
        nxt = d + dt.timedelta(days=1)
        if nxt.month != d.month or i == days - 1:
            ws.merge_range(2, month_start, 2, col + i, f"{d.year}年{d.month}月", f(bold=True, align="center", bg_color="#D9D9D9", border=1)) if col + i > month_start else ws.write(2, month_start, f"{d.month}月", f(bold=True, bg_color="#D9D9D9", border=1))
            month_start = col + i + 1
    ws.set_column(0, 0, 4)
    ws.set_column(1, 1, 4)
    ws.set_column(2, 2, 26)
    ws.set_column(3, 3, 8)
    ws.set_column(4, 4, 6)
    ws.set_column(col, col + days - 1, 2.7)
    tasks = [
        ("設計", [("現地調査", "佐藤", 0, 3, 1.0), ("基本設計", "佐藤", 3, 6, 1.0), ("実施設計・見積", "高橋", 8, 7, 0.8)]),
        ("施工", [("仮設・養生", "田中", 15, 3, 0.5), ("内装解体", "田中", 17, 5, 0.2), ("床・壁の張り替え（長い作業名が折り返すか確認する行）", "伊藤", 21, 10, 0.0), ("照明・電気設備", "渡辺", 24, 8, 0.0)]),
        ("検査", [("社内検査", "高橋", 33, 2, 0.0), ("引き渡し", "佐藤", 37, 1, 0.0)]),
    ]
    colors = {"設計": "#4472C4", "施工": "#ED7D31", "検査": "#70AD47"}
    row = 5
    n = 1
    for cat, items in tasks:
        first = row
        for name, who, s, length, prog in items:
            ws.set_row(row, 22 if len(name) < 20 else 34)
            ws.write(row, 0, n, f(align="center", valign="vcenter", border=1))
            ws.write(row, 2, name, f(valign="vcenter", border=1, text_wrap=True))
            ws.write(row, 3, who, f(align="center", valign="vcenter", border=1))
            ws.write(row, 4, prog, f(num_format="0%", align="center", valign="vcenter", border=1))
            for i in range(days):
                d = start + dt.timedelta(days=i)
                on = s <= i < s + length
                late = name == "内装解体" and i in (s + length, s + length + 1)
                fmt = {"border": 1, "border_color": "#D9D9D9"}
                if on:
                    fmt["bg_color"] = colors[cat]
                    if i < s + length * prog:
                        fmt["pattern"] = 1
                    else:
                        fmt.update(pattern=6, fg_color=colors[cat], bg_color="#FFFFFF")
                elif late:
                    fmt["bg_color"] = "#FF0000"
                elif d.weekday() >= 5:
                    fmt["bg_color"] = "#F7F7F7"
                ws.write_blank(row, col + i, None, f(**fmt))
            row += 1
            n += 1
        if row - first > 1:
            ws.merge_range(first, 1, row - 1, 1, cat, f(bold=True, align="center", valign="vcenter", rotation=270, bg_color=colors[cat], font_color="#FFFFFF", border=1))
        else:
            ws.write(first, 1, cat, f(bold=True, align="center", valign="vcenter", rotation=270, bg_color=colors[cat], font_color="#FFFFFF", border=1))
    ws.write(row + 1, 2, "斜め文字（45度）", f(rotation=45, bold=True))
    ws.write(row + 1, 3, "斜線", f(diag_type=3, border=1, diag_border=1))
    ws.set_row(row + 1, 60)
    ws.freeze_panes(5, 5)
    wb.close()


# ------------------------------------------------------------ 03 在庫管理（テーブル・フィルタ・入力規則・複数シート・非表示）
def inventory():
    wb = xlsxwriter.Workbook(OUT / "xlsx-03_在庫管理_テーブル入力規則複数シート.xlsx")
    base = {"font_name": "BIZ UDPゴシック", "font_size": 10}
    f = lambda **k: wb.add_format({**base, **k})
    readme = wb.add_worksheet("使い方")
    inv = wb.add_worksheet("在庫一覧")
    master = wb.add_worksheet("品目マスタ")
    hidden = wb.add_worksheet("作業用")
    hidden.hide()
    empty = wb.add_worksheet("空のシート")
    empty.set_tab_color("#A6A6A6")

    readme.set_column("A:A", 3)
    readme.set_column("B:B", 70)
    readme.write("B2", "在庫管理表の使い方（架空の文具店）", f(bold=True, font_size=14))
    lines = [
        "黄色のセルに入力します。在庫金額と状態は数式で計算します。",
        "「区分」はドロップダウンから選びます。",
        "在庫数が発注点を下回ると、在庫数が赤字になり、状態に「要発注」と表示されます。",
        "「作業用」シートは非表示です。D列（仕入先コード）も非表示にしています。",
        "入力例は表の1行目（A4 ノート）です。",
    ]
    for i, t in enumerate(lines):
        readme.write(3 + i, 1, f"{i+1}. {t}", f(text_wrap=True))
    readme.write_url("B10", "internal:在庫一覧!A1", string="在庫一覧へ移動（シート内リンク）")
    readme.write_url("B11", "https://example.com/stationery", string="https://example.com/stationery（外部リンク・架空）")
    readme.insert_image("B13", str(IMG / "mark_alpha.png"), {"x_scale": 0.25, "y_scale": 0.25, "description": "透過PNGのマーク"})

    items = [
        ("ST-001", "A4 ノート（方眼）", "紙製品", "S01", 180, 120, 40, 60),
        ("ST-002", "B5 ルーズリーフ 100枚", "紙製品", "S01", 260, 35, 50, 80),
        ("ST-003", "ゲルインクボールペン 0.5 黒", "筆記具", "S02", 120, 300, 100, 200),
        ("ST-004", "ゲルインクボールペン 0.5 赤", "筆記具", "S02", 120, 45, 60, 120),
        ("ST-005", "シャープペンシル 0.3", "筆記具", "S03", 550, 22, 20, 30),
        ("ST-006", "消しゴム（小）", "筆記具", "S03", 80, 410, 100, 0),
        ("ST-007", "クリアファイル A4 10枚", "ファイル", "S04", 330, 18, 30, 50),
        ("ST-008", "フラットファイル 青", "ファイル", "S04", 140, 76, 40, 0),
        ("ST-009", "付箋 75×75mm 黄", "紙製品", "S01", 210, 9, 25, 40),
        ("ST-010", "はさみ（左利き用）", "事務用品", "S05", 680, 6, 5, 10),
        ("ST-011", "ホチキス針 No.10", "事務用品", "S05", 90, 140, 50, 0),
        ("ST-012", "ＵＳＢメモリー 32GB（全角英数の確認）", "電子機器", "S06", 1280, 12, 10, 20),
    ]
    rows = []
    for code, name, cat, sup, price, stock, point, order in items:
        rows.append([code, name, cat, sup, price, stock, point, order, price * stock, "要発注" if stock < point else ""])
    inv.write("A1", "在庫一覧（2027年1月末）", f(bold=True, font_size=14))
    money = f(num_format="#,##0")
    inp = f(bg_color="#FFF2CC")
    inp_money = f(bg_color="#FFF2CC", num_format="#,##0")
    n = len(rows)
    inv.add_table(2, 0, 2 + n + 1, 9, {
        "name": "在庫表", "style": "Table Style Medium 2", "total_row": True, "autofilter": True,
        "columns": [
            {"header": "品番", "total_string": "合計"},
            {"header": "品名", "format": inp},
            {"header": "区分", "format": inp},
            {"header": "仕入先"},
            {"header": "単価", "format": inp_money},
            {"header": "在庫数", "format": inp_money},
            {"header": "発注点", "format": inp_money},
            {"header": "発注数", "format": inp_money, "total_function": "sum", "total_value": sum(r[7] for r in rows)},
            {"header": "在庫金額", "formula": "=[@単価]*[@在庫数]", "format": money, "total_function": "sum", "total_value": sum(r[8] for r in rows)},
            {"header": "状態", "formula": '=IF([@在庫数]<[@発注点],"要発注","")'},
        ],
        "data": [r[:8] for r in rows],
    })
    # 数式列の計算結果を各行に書き込む（XlsxWriter はテーブル数式列の値を空で出すため上書き）
    for i, r in enumerate(rows):
        inv.write_formula(3 + i, 8, "=在庫表[[#This Row],[単価]]*在庫表[[#This Row],[在庫数]]", money, r[8])
        inv.write_formula(3 + i, 9, '=IF(在庫表[[#This Row],[在庫数]]<在庫表[[#This Row],[発注点]],"要発注","")', None, r[9])
    inv.data_validation(3, 2, 2 + n, 2, {"validate": "list", "source": ["紙製品", "筆記具", "ファイル", "事務用品", "電子機器"], "input_title": "区分", "input_message": "一覧から選んでください"})
    inv.data_validation(3, 5, 2 + n, 7, {"validate": "integer", "criteria": ">=", "value": 0, "error_title": "入力エラー", "error_message": "0以上の整数を入れてください"})
    inv.conditional_format(3, 5, 2 + n, 5, {"type": "formula", "criteria": "=$F4<$G4", "format": wb.add_format({"font_color": "#C00000", "bold": True})})
    inv.set_column("A:A", 9)
    inv.set_column("B:B", 34)
    inv.set_column("C:C", 10)
    inv.set_column("D:D", 8, None, {"hidden": True})
    inv.set_column("E:H", 9)
    inv.set_column("I:I", 11)
    inv.set_column("J:J", 9)
    inv.set_row(3, None, None, {"level": 0})
    inv.write_comment("B4", "入力例の行です。", {"author": "試験"})
    inv.activate()

    master.write_row(0, 0, ["仕入先", "名称", "締め日"], f(bold=True, bottom=2))
    for i, (c, nme, close) in enumerate([("S01", "（架空）紙工房 ひばり", "20日"), ("S02", "（架空）筆記具 みずの", "末日"), ("S03", "（架空）文具商会 あさひ", "末日"), ("S04", "（架空）ファイル工業", "15日"), ("S05", "（架空）事務機 こだま", "末日"), ("S06", "（架空）電材 ほしの", "10日")]):
        master.write_row(1 + i, 0, [c, nme, close])
    master.set_column("B:B", 24)
    # 行のグループ化（アウトライン）
    master.write("A10", "旧仕入先（折りたたみ）", f(bold=True))
    for i, nm in enumerate(["S90 廃業", "S91 取引停止"]):
        master.write(10 + i, 0, nm)
        master.set_row(10 + i, None, None, {"level": 1, "hidden": True})
    master.set_row(12, None, None, {"collapsed": True})

    hidden.write("A1", "この行が見えたら非表示シートを表示しています")
    empty.write("C5", "")
    wb.close()


# ------------------------------------------------------------ 04 計測データ（大量行・日付時刻・指数・散布図・印刷設定）
def measurement():
    wb = xlsxwriter.Workbook(OUT / "xlsx-04_計測データ_大量行日時指数散布図.xlsx")
    wb.set_size(1600, 1000)
    base = {"font_name": "Arial", "font_size": 10}
    f = lambda **k: wb.add_format({**base, **k})
    summ = wb.add_worksheet("Summary 概要")
    raw = wb.add_worksheet("Raw data")
    summ.set_tab_color("#7030A0")
    raw.set_tab_color("#00B050")

    hdr = f(bold=True, bg_color="#E2EFDA", bottom=1, align="center", text_wrap=True)
    cols = ["No.", "Timestamp", "Date", "Time", "Temp (°C)", "Humidity", "Pressure (Pa)", "Flow (m³/s)", "Status", "Note"]
    raw.write_row(0, 0, cols, hdr)
    raw.set_row(0, 30)
    fmts = [f(), f(num_format="yyyy-mm-dd hh:mm:ss"), f(num_format="yyyy年m月d日(aaa)"), f(num_format="h:mm AM/PM"), f(num_format="0.00;[Blue]-0.00"), f(num_format="0.0%"), f(num_format="0.000E+00"), f(num_format="# ?/?"), f(align="center"), f()]
    t0 = dt.datetime(2026, 12, 1, 0, 0, 0)
    N = 2000
    temps, hums = [], []
    for i in range(N):
        ts = t0 + dt.timedelta(minutes=15 * i)
        temp = 4 + 6 * math.sin(i / 96 * 2 * math.pi) + random.gauss(0, 0.8) - (i / N) * 8
        hum = min(0.99, max(0.2, 0.6 + 0.2 * math.cos(i / 96 * 2 * math.pi) + random.gauss(0, 0.05)))
        temps.append(temp)
        hums.append(hum)
        pres = 101325 + random.gauss(0, 350)
        flow = random.choice([0.5, 0.25, 0.75, 1.5, 2.333])
        st = "OK" if temp > -2 else "LOW"
        note = "" if i % 250 else "定期校正（この行のメモは長めに書いて、隣の空セルにはみ出して表示されるかを確認する）"
        raw.write_number(i + 1, 0, i + 1, fmts[0])
        raw.write_datetime(i + 1, 1, ts, fmts[1])
        raw.write_datetime(i + 1, 2, ts, fmts[2])
        raw.write_datetime(i + 1, 3, ts, fmts[3])
        raw.write_number(i + 1, 4, temp, fmts[4])
        raw.write_number(i + 1, 5, hum, fmts[5])
        raw.write_number(i + 1, 6, pres, fmts[6])
        raw.write_number(i + 1, 7, flow, fmts[7])
        raw.write_string(i + 1, 8, st, fmts[8])
        if note:
            raw.write_string(i + 1, 9, note, fmts[9])
    raw.set_column("A:A", 6)
    raw.set_column("B:B", 19)
    raw.set_column("C:C", 17)
    raw.set_column("D:D", 10)
    raw.set_column("E:H", 12)
    raw.set_column("I:I", 7)
    raw.set_column("J:J", 12)
    raw.freeze_panes(1, 0)
    raw.autofilter(0, 0, N, 9)
    raw.conditional_format(1, 8, N, 8, {"type": "cell", "criteria": "==", "value": '"LOW"', "format": wb.add_format({"bg_color": "#FFC7CE", "font_color": "#9C0006"})})
    raw.set_header("&L計測データ（架空）&R&P / &N ページ")
    raw.set_footer("&C&D &T")
    raw.print_area(0, 0, N, 9)
    raw.repeat_rows(0)
    raw.set_paper(9)
    raw.set_margins(left=0.5, right=0.5, top=0.75, bottom=0.75)

    summ.write("A1", "計測サマリー", f(bold=True, font_size=18, font_color="#7030A0"))
    summ.write("A2", "Raw data シートの 2,000 行から集計（15分間隔、架空）", f(italic=True, font_color="#7F7F7F"))
    labels = [("件数", f"=COUNT('Raw data'!E2:E{N+1})", N, "#,##0"),
              ("平均気温 (°C)", f"=AVERAGE('Raw data'!E2:E{N+1})", sum(temps) / N, "0.00"),
              ("最高気温 (°C)", f"=MAX('Raw data'!E2:E{N+1})", max(temps), "0.00"),
              ("最低気温 (°C)", f"=MIN('Raw data'!E2:E{N+1})", min(temps), "0.00"),
              ("平均湿度", f"=AVERAGE('Raw data'!F2:F{N+1})", sum(hums) / N, "0.0%"),
              ("LOW の件数", f"=COUNTIF('Raw data'!I2:I{N+1},\"LOW\")", sum(1 for t in temps if t <= -2), "#,##0"),
              ("最初の時刻", f"=MIN('Raw data'!B2:B{N+1})", None, "yyyy/m/d h:mm"),
              ("非常に大きな数", None, 1.23456789e15, "#,##0"),
              ("非常に小さな数", None, 0.000000123, "0.00E+00"),
              ("負の通貨", None, -12345.678, '"¥"#,##0.00;[Red]"▲¥"#,##0.00'),
              ("文字列としての数字", None, "000123", "@"),
              ("真偽値", None, True, "General"),
              ("エラー値", "=1/0", "#DIV/0!", "General")]
    for i, (lab, formula, val, nf) in enumerate(labels):
        r = 3 + i
        summ.write(r, 0, lab, f(bold=True, bg_color="#F2F2F2", border=1))
        fm = f(num_format=nf, border=1, align="right")
        if lab == "最初の時刻":
            summ.write_formula(r, 1, formula, fm, (t0 - dt.datetime(1899, 12, 30)).total_seconds() / 86400)
        elif formula:
            summ.write_formula(r, 1, formula, fm, val)
        elif isinstance(val, bool):
            summ.write_boolean(r, 1, val, fm)
        elif isinstance(val, str):
            summ.write_string(r, 1, val, fm)
        else:
            summ.write_number(r, 1, val, fm)
    summ.set_column("A:A", 20)
    summ.set_column("B:B", 24)

    sc = wb.add_chart({"type": "scatter"})
    sc.add_series({"name": "気温と湿度", "categories": ["Raw data", 1, 4, N, 4], "values": ["Raw data", 1, 5, N, 5], "marker": {"type": "circle", "size": 3, "fill": {"color": "#7030A0", "transparency": 60}, "border": {"none": True}}, "trendline": {"type": "linear", "display_equation": True}})
    sc.set_title({"name": "気温と湿度の関係（2,000点）"})
    sc.set_x_axis({"name": "気温 (°C)", "major_gridlines": {"visible": True, "line": {"color": "#E0E0E0"}}})
    sc.set_y_axis({"name": "湿度", "num_format": "0%", "min": 0, "max": 1})
    sc.set_legend({"none": True})
    sc.set_size({"width": 560, "height": 360})
    summ.insert_chart("D2", sc)

    ln = wb.add_chart({"type": "line"})
    ln.add_series({"name": "気温", "categories": ["Raw data", 1, 1, 672, 1], "values": ["Raw data", 1, 4, 672, 4], "line": {"width": 1, "color": "#C00000"}})
    ln.set_title({"name": "最初の7日間の気温"})
    ln.set_x_axis({"date_axis": True, "num_format": "m/d", "major_unit": 1, "major_unit_type": "days"})
    ln.set_legend({"none": True})
    ln.set_size({"width": 560, "height": 300})
    summ.insert_chart("D21", ln)
    summ.add_sparkline("B18", {"range": f"'Raw data'!E2:E200", "markers": True})
    summ.write("A18", "スパークライン", f(bold=True, bg_color="#F2F2F2", border=1))
    summ.set_row(17, 36)
    summ.activate()
    wb.close()


sales()
gantt()
inventory()
measurement()
print("xlsx ok")
