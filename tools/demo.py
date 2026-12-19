"""Build the isolated public Pages directory. Never glob a checkout or dist/."""
import re
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt
from pptx.dml.color import RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "target/pages"
OUT.mkdir(parents=True, exist_ok=True)
for name in ("index.html", "demo.css", "demo.js", "_headers", "_redirects"):
    copyfile(ROOT / "demo" / name, OUT / name)
fonts = {name + suffix for name in ("stix-two-math", "noto-emoji") for suffix in (".woff2", "-LICENSE.txt")}
fonts.add("presets-LICENSE.txt")
for name in fonts:
    copyfile(ROOT / "dist" / name, OUT / name)
for name in ("budget.js", "engine.js", "images.js", "main.js", "probe.worker.js",
             "view.js", "typography.js", "measurement.js", "miruplex.wasm"):
    copyfile(ROOT / "dist" / name, OUT / name)
with Image.open(ROOT / "dist/miruplex-full.png") as logo:
    logo.thumbnail((480, 160), Image.Resampling.LANCZOS)
    logo.save(OUT / "miruplex-full.png", optimize=True)

# Original public fixture, every mark is a native PowerPoint shape.
deck = Presentation()
deck.slide_width, deck.slide_height = Pt(960), Pt(540)
deck.core_properties.author = "Miruplex"
deck.core_properties.title = "北アルプスの朝"
navy, blue, sea, sky, sun = "102B4A", "385D89", "299694", "E0F1FA", "FF784E"


def shape(x, y, w, h, color, kind=MSO_SHAPE.RECTANGLE):
    item = slide.shapes.add_shape(kind, *map(Pt, (x, y, w, h)))
    item.fill.solid()
    item.fill.fore_color.rgb = RGBColor.from_string(color)
    item.line.fill.background()
    item.shadow.inherit = False


def label(x, y, value, size, color=navy, bold=False):
    box = slide.shapes.add_textbox(*map(Pt, (x, y, 960-x, size*1.45)))
    frame = box.text_frame
    frame.margin_left = frame.margin_top = frame.margin_right = frame.margin_bottom = 0
    run = frame.paragraphs[0].add_run()
    run.text = value
    run.font.size, run.font.bold = Pt(size), bold
    run.font.color.rgb = RGBColor.from_string(color)


def start(bg):
    global slide
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape(0, 0, 960, 540, bg)


start(sky)
shape(631, 67, 204, 204, sun, MSO_SHAPE.OVAL)
for x, y, w, color in [(160, 235, 440, "9DBDD3"), (395, 157, 560, "799DC1"),
                        (645, 222, 480, "5178A0"), (26, 281, 555, "557FA8"),
                        (208, 240, 620, blue), (530, 310, 595, "21486F"),
                        (-190, 336, 785, "1F4366"), (116, 385, 720, navy),
                        (576, 363, 560, navy), (-250, 402, 700, navy)]:
    shape(x, y, w, 540-y, color, MSO_SHAPE.ISOSCELES_TRIANGLE)
label(58, 49, "FIELD NOTES     /     01", 16, blue, True)
label(54, 95, "北アルプスの朝", 57, navy, True)
label(59, 179, "THE NORTHERN ALPS", 19, blue)
label(58, 481, "NAGANO    /    JAPAN", 14, "FFFFFF", True)
label(821, 481, "01   /   03", 14, "FFFFFF")
start("F1F7FB")
label(58, 40, "FIELD NOTES     /     02", 16, blue, True)
label(54, 83, "稜線を歩く", 44, navy, True)
for i, (time, name, elevation) in enumerate([("05:30","登山口",1450),("07:10","森林限界",2400),("09:00","山頂",2900)]):
    x=58+i*293
    shape(x,174,258,275,"FFFFFF")
    shape(x,174,258,8,[sea,blue,sun][i])
    label(x+22,206,time,19,blue)
    label(x+22,247,name,29,navy,True)
    label(x+22,336,f"{elevation:,} m",32,sea,True)
label(58,481,"デモ用の架空の行程です",14,blue)
label(821,481,"02   /   03",14,blue)
start(navy)
label(58,40,"FIELD NOTES     /     03",16,"B1D7ED",True)
label(54,85,"朝の気温の変化",42,"FFFFFF",True)
for i, temp in enumerate([3,4,6,9,12,14]):
    x=64+i*147
    shape(x,396-temp*13,96,temp*13,sun if i==5 else "60C9C0")
    label(x+14,350-temp*13,f"{temp}°C",22,"FFFFFF",True)
    label(x+14,410,f"{i+5:02}:00",17,"B1D7ED")
label(58,481,"デモ用の架空のデータです",14,"B1D7ED")
label(821,481,"03   /   03",14,"FFFFFF")
deck.save(OUT / "alps.pptx")
expected = fonts | {"index.html","demo.css","demo.js","_headers","_redirects","budget.js",
            "engine.js","images.js","main.js","probe.worker.js","view.js","typography.js","measurement.js",
            "miruplex.wasm","miruplex-full.png","alps.pptx"}
if {f.name for f in OUT.iterdir()} != expected or any(
    f.is_symlink() or not f.is_file() for f in OUT.iterdir()
):
    raise ValueError("Unexpected public files. Build in a clean workspace.")

# CT-107: headers can change without changing the worker body or its ETag.
# Version the full module graph together so every import shares one ledger.
assets = sorted(name for name in expected if name.endswith((".js", ".wasm", ".css")))
digest = sha256()
for name in ["_headers", *assets]:
    digest.update(name.encode() + b"\0" + sha256((OUT / name).read_bytes()).digest())
version = digest.hexdigest()[:16]
reference = re.compile(r"""(["']\./)([\w.-]+\.(?:js|css|wasm))(?=["'])""")
for path in [OUT / "index.html", *OUT.glob("*.js")]:
    source = path.read_text(encoding="utf-8")
    path.write_text(reference.sub(lambda m: m[0] + "?v=" + version, source), encoding="utf-8")
