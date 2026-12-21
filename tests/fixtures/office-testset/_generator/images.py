"""試験資料に埋め込む合成画像を作る（実在の写真やロゴは使わない）。"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
random.seed(42)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# 1) ダーク系の斜めグラデーション背景（16:9）
w, h = 1920, 1080
img = Image.new("RGB", (w, h))
px = img.load()
c1, c2 = (12, 18, 40), (58, 20, 92)
for y in range(h):
    for x in range(0, w):
        t = (x / w * 0.6 + y / h * 0.4)
        px[x, y] = lerp(c1, c2, t)
d = ImageDraw.Draw(img, "RGBA")
for _ in range(40):
    r = random.randint(2, 6)
    x, y = random.randint(0, w), random.randint(0, h)
    d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, random.randint(40, 120)))
img.save(out / "bg_dark_gradient.png")

# 2) 風景イラスト（JPEG、4:3）
w, h = 1600, 1200
img = Image.new("RGB", (w, h))
d = ImageDraw.Draw(img)
for y in range(h):
    d.line([(0, y), (w, y)], fill=lerp((120, 180, 235), (250, 220, 180), y / h))
d.ellipse([1150, 180, 1350, 380], fill=(255, 236, 160))
d.polygon([(0, 800), (350, 420), (700, 800)], fill=(90, 120, 150))
d.polygon([(400, 850), (900, 360), (1400, 850)], fill=(70, 100, 130))
d.polygon([(400, 850), (900, 360), (980, 440), (830, 470)], fill=(240, 245, 250))
d.rectangle([0, 820, w, h], fill=(80, 140, 80))
for _ in range(60):
    x = random.randint(0, w)
    y = random.randint(840, h)
    d.polygon([(x, y), (x - 18, y + 50), (x + 18, y + 50)], fill=(40, 95, 55))
img = img.filter(ImageFilter.GaussianBlur(1))
img.save(out / "landscape.jpg", quality=88)

# 3) 透過付きロゴ風マーク（RGBA）
s = 600
img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.ellipse([20, 20, s - 20, s - 20], fill=(231, 111, 81, 255))
d.ellipse([140, 140, s - 140, s - 140], fill=(0, 0, 0, 0))
for i in range(6):
    a = math.radians(i * 60)
    cx, cy = s / 2 + math.cos(a) * 200, s / 2 + math.sin(a) * 200
    d.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], fill=(244, 162, 97, 220))
img.save(out / "mark_alpha.png")

# 4) パン屋のイラスト（チラシ用、正方形）
s = 800
img = Image.new("RGB", (s, s), (255, 248, 238))
d = ImageDraw.Draw(img)
d.ellipse([120, 260, 680, 600], fill=(196, 132, 72), outline=(120, 70, 30), width=8)
for i in range(4):
    x = 220 + i * 110
    d.arc([x - 40, 300, x + 40, 560], 300, 60, fill=(240, 200, 140), width=10)
d.ellipse([500, 120, 700, 320], fill=(240, 220, 170), outline=(150, 100, 50), width=6)
d.rectangle([60, 640, 740, 700], fill=(140, 90, 60))
img.save(out / "bread.png")

# 5) 細かい模様（縮小時のにじみ確認用、PNG）
s = 512
img = Image.new("RGB", (s, s), "white")
d = ImageDraw.Draw(img)
for i in range(0, s, 8):
    d.line([(i, 0), (i, s)], fill=(0, 0, 0), width=1)
    d.line([(0, i), (s, i)], fill=(200, 0, 0), width=1)
d.ellipse([96, 96, 416, 416], outline=(0, 90, 200), width=12)
img.save(out / "moire_grid.png")
print("images ok")
