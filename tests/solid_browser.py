"""Exercise actual bar3DChart and pie3DChart XML via the built WASM app."""
from io import BytesIO
import os
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as xml
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE as Type, XL_LEGEND_POSITION
from pptx.util import Inches, Pt

out = Path(__file__).resolve().parents[1] / "target/evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)
colors = ["2954D5", "009F8A", "F29839", "8456CB"]
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def label(slide, y, text, size, color):
    frame = slide.shapes.add_textbox(*map(Inches,(.7,y,12,.7))).text_frame
    frame.margin_left = frame.margin_top = 0
    run = frame.paragraphs[0].add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = size > 13
    run.font.color.rgb = RGBColor.from_string(color)


def chart(kind, code, name, note, categories, series):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide,.35,code,14,colors[0])
    label(slide,.95,name,30,"11264C")
    label(slide,6.76,note+"      /      動作確認用の架空データ",13,"40597E")
    data = CategoryChartData()
    data.categories = categories
    for key, values in series:
        data.add_series(key,values)
    obj = slide.shapes.add_chart(kind,*map(Inches,(.8,1.92,11.8,4.56)),data).chart
    obj.has_legend = kind!=Type.PIE
    if kind==Type.PIE:
        obj.plots[0].has_data_labels=True
        obj.plots[0].data_labels.show_percentage=True
        obj.plots[0].data_labels.show_value=True
        for point,color in zip(obj.series[0].points,colors):
            point.format.fill.solid()
            point.format.fill.fore_color.rgb=RGBColor.from_string(color)
    else:
        obj.legend.position=XL_LEGEND_POSITION.BOTTOM
        for s,color in zip(obj.series,colors):
            s.format.fill.solid()
            s.format.fill.fore_color.rgb=RGBColor.from_string(color)
        if kind==Type.COLUMN_CLUSTERED:
            obj.value_axis.maximum_scale=100
            obj.value_axis.major_unit=25


chart(Type.COLUMN_CLUSTERED,"01    /    GENERATION","上半期の発電量","単位は MWh",
      [f"{i}月" for i in range(1,7)],[("太陽光",[35,46,65,82,76,94]),("風力",[52,64,43,57,50,32])])
chart(Type.PIE,"02    /    ENERGY MIX","再生可能エネルギーの構成比","年間発電量（MWh）と構成比",
      ["太陽光","風力","水力","バイオマス"],[("電源別シェア",[86,56,36,22])])
chart(Type.BAR_CLUSTERED,"03    /    REGION","地域別の発電量の増減","前年同期比の増減量",
      ["北部","東部","南部","西部"],[("増減量（MWh）",[32,-16,48,21])])
chart(Type.PIE,"04    /    SINGLE","単一の電源","境界値の確認",
      ["太陽光","風力"],[("電源別シェア",[100,0])])
raw = BytesIO()
deck.save(raw)


def fixture(fault=""):
    buf=BytesIO()
    with ZipFile(raw) as src, ZipFile(buf,"w",ZIP_DEFLATED) as dst:
        for path in src.namelist():
            data=src.read(path)
            if path.startswith("ppt/charts/chart") and path.endswith(".xml"):
                number=int(path.split("chart")[-1].split(".")[0])
                doc=xml.fromstring(data)
                plot=doc.find(".//"+C+"plotArea")
                is_pie=number in (2,4)
                node=plot.find(C+("pieChart" if is_pie else "barChart"))
                node.tag=C+("pie3DChart" if is_pie else "bar3DChart")
                view=xml.Element(C+"view3D")
                xml.SubElement(view,C+"rotX",val="36" if is_pie else "19")
                xml.SubElement(view,C+"rotY",val={1:"22",2:"32",3:"344",4:"310"}[number])
                xml.SubElement(view,C+"depthPercent",val="105")
                xml.SubElement(view,C+"rAngAx",val="1")
                plot.addprevious(view)
                if is_pie:
                    angle=node.find(C+"firstSliceAng")
                    if angle is not None:
                        node.remove(angle)
                    if number==2 and fault=="zero":
                        for v in node.findall(".//"+C+"val//"+C+"pt/"+C+"v"):
                            v.text="0"
                    if number==2 and fault in ("explode","invalid-explosion"):
                        node.find(C+"ser/"+C+"tx").addnext(xml.Element(C+"explosion",val="15" if fault=="explode" else "999"))
                else:
                    first=node.find(C+"axId")
                    first.addprevious(xml.Element(C+"shape",val="box"))
                    if number==1:
                        xml.SubElement(node,C+"axId",val="903")
                        z=xml.SubElement(plot,C+"serAx")
                        xml.SubElement(z,C+"axId",val="903")
                        xml.SubElement(z,C+"scaling")
                        xml.SubElement(z,C+"axPos",val="b")
                        xml.SubElement(z,C+"crossAx",val=node.findall(C+"axId")[1].get("val"))
                    if number==3 and fault=="badrot":
                        view.find(C+"rotX").set("val","999")
                data=xml.tostring(doc)
            dst.writestr(path,data)
    return buf.getvalue()


with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    p=browser.new_page(viewport={"width":1280,"height":880})
    p.goto("http://127.0.0.1:4173/")
    host=p.locator("#slide")
    def load(mode):
        p.locator("#file").set_input_files({"name":"renewables-3d.pptx","mimeType":"application/octet-stream","buffer":fixture(mode)})
    if os.getenv("MIRUPLEX_DEMO_PATH"):
        Path(os.environ["MIRUPLEX_DEMO_PATH"]).write_bytes(fixture())
    load("")
    if os.getenv("BASELINE45"):
        expect(p.locator("#status")).to_contain_text("UnsupportedDrawing")
        print("run10 unsupported bar3DChart")
        browser.close()
        raise SystemExit
    for index,name,expected in [(1,"13-columns",24),(2,"14-pie",None),(3,"15-bars",8),(4,None,None)]:
        if index!=1:
            p.locator("#next").click()
        expect(host).to_have_attribute("data-page",str(index))
        count=host.locator("path").count()
        if expected is not None:
            assert count==expected,(name,count)
        if index==2:
            assert count>4
            print("CT-42",host.locator("text").all_text_contents())
            for amount in ["86（43%）","56（28%）","36（18%）","22（11%）"]:
                expect(host).to_contain_text(amount)
            for value in ["43%","28%","18%","11%"]:
                expect(host).to_contain_text(value)
        if index==4:
            expect(host.locator("ellipse")).to_have_count(1)
            expect(host).to_contain_text("100%")
        assert host.evaluate("el=>[...el.querySelectorAll('path')].every(p=>p.getTotalLength()>0)")
        if name:
            p.evaluate("document.fonts.ready")
            p.screenshot(path=out/(name+".png"),full_page=True)
        print("OK slide",index,"paths",count)
    if os.getenv("MIRUPLEX_3D_TIMINGS"):
        times = p.evaluate("""async () => {
          const host = document.querySelector('#slide'), times = [[], [], [], []];
          for (let i = 0; i < 80; i++) {
            const n = i % 4;
            const sample = await new Promise((resolve, reject) => {
              const timeout = setTimeout(() => reject(Error("page timeout")), 5000);
              const observer = new MutationObserver(() => {
                if (host.dataset.page !== String(n+1)) return;
                observer.disconnect();
                const dom = performance.now() - start;
                requestAnimationFrame(() => requestAnimationFrame(() => {
                  clearTimeout(timeout);
                  resolve([dom, performance.now()-start]);
                }));
              });
              observer.observe(host, {childList:true});
              const start = performance.now();
              document.querySelector('#next').click();
            });
            times[n].push(sample.map(v=>+v.toFixed(3)));
          }
          return times;
        }""")
        Path(os.environ["MIRUPLEX_3D_TIMINGS"]).write_text(json.dumps(times))
        for idx, rows in enumerate(times):
            print("Page",idx+1,"DOM and 2rAF ms p50/p95",
                  [[sorted(col)[k] for k in [9,18]] for col in zip(*rows)])
    load("explode")
    expect(host).to_have_attribute("data-page","1")
    p.locator("#next").click()
    expect(host).to_have_attribute("data-page","2")
    expect(host).to_contain_text("86（43%）")
    assert host.locator("path").count() >= 12
    host.locator("svg").screenshot(path=out/"18-exploded.png")
    for mode in ["zero","invalid-explosion","badrot"]:
        load(mode)
        expect(host).to_have_attribute("data-page","1")
        old=host.locator("svg").element_handle()
        p.locator("#page").fill("3" if mode=="badrot" else "2")
        p.locator("#page").press("Enter")
        expect(p.locator("#status")).to_contain_text("表示失敗")
        assert old.evaluate("el=>el===document.querySelector('#slide svg')")
        print("OK retained previous SVG",mode)
    browser.close()
