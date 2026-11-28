"""Делает art/ears.json — цветные ASCII-уши для окна echofix с позами для анимации взмаха.

Фото: «Closeup of a human ear», автор אנדר-ויק, общественное достояние:
  https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg
  (оригинал: https://upload.wikimedia.org/wikipedia/commons/9/9a/Closeup_of_a_human_ear.jpg)

  .venv\\Scripts\\python.exe tools\\make_ears.py Closeup_of_a_human_ear.jpg [--cols 124]

Как: ухо вырезается по контуру (CONTOUR) с мягким краем; яркость кусочка → символ из шкалы плотности
(светлое — «$@B%», тень — «.,:»), цвет символа — цвет кожи на фото (общая палитра на все позы — без мерцания).
Позы взмаха p ∈ [−1, 1] — честная деформация фото, а не поворот картинки:
  • ухо поворачивается вокруг линии крепления к голове (3D, с перспективой): сужается и разворачивается;
  • гнётся — кончик отклоняется сильнее основания, как хрящ;
  • свет: отвернувшееся ухо темнеет, дальний край — в тени.
Каждая поза заново переводится в символы: буквы стоят ровно, движется форма. Анимацию из поз собирает art.py.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import art  # noqa: E402

ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ+-"  # номер цвета палитры → символ
BG = (10, 13, 11)  # фон окна (tray.C["bg"])
CROP = (200, 400, 2000, 3000)  # область уха на фото 2592×3888
CONTOUR = [  # контур уха внутри CROP, пиксели
    (823, 139), (1083, 130), (1322, 217), (1517, 381), (1647, 607), (1707, 867), (1716, 1135), (1681, 1365),
    (1603, 1538), (1473, 1690), (1300, 1820), (1105, 1928), (975, 2080), (867, 2297), (771, 2470), (563, 2557),
    (303, 2535), (108, 2405), (65, 2232), (95, 2037), (195, 1863), (303, 1712), (347, 1560), (399, 1387),
    (433, 1170), (477, 910), (542, 607), (650, 347),
]
PIVOT = (0.12, 0.6)  # где ухо крепится к голове: доля ширины и высоты вырезанного уха (правое ухо, голова слева)
POSES = np.round(np.linspace(-1, 1, 21), 2)  # −1 — прижато к голове, 0 — покой, 1 — отведено
ROLL = 17.0  # градусов: отклонение кончика в плоскости при |p| = 1
YAW0, YAW = 20.0, 26.0  # в покое ухо развёрнуто на 20° от зрителя; взмах добавляет ±26°
DEPTH = 2.6  # расстояние до зрителя в «радиусах» уха — сила перспективы
WORK = 520  # рабочая ширина уха в пикселях (символов в ширину меньше — запаса хватает)
PAD = 0.35  # поле вокруг уха, чтобы отведённое не обрезалось
MESH = 6  # шаг сетки деформации, пикселей


def inverse(xo: np.ndarray, yo: np.ndarray, p: float, R: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Для точки кадра (относительно места крепления, ось x — от головы) → точка на фото и множитель света.
    Прямая модель: изгиб в плоскости уха → поворот плоскости вокруг вертикали крепления с перспективой."""
    phi0, phi = math.radians(YAW0), math.radians(YAW0 + p * YAW)
    k = math.sin(phi) - math.sin(phi0)  # насколько ближе к зрителю стал отходящий от головы край
    D = DEPTH * R
    u_ear = xo * D / (math.cos(phi) * D + xo * k)  # снимаем поворот и перспективу
    scale = D / (D - u_ear * k)
    xb, yb = u_ear * math.cos(phi0), yo / scale
    r = np.hypot(xb, yb)
    theta = math.radians(ROLL) * p * (0.3 + 0.7 * np.clip(r / R, 0, 1.4) ** 1.6)  # кончик гнётся сильнее
    c, s = np.cos(-theta), np.sin(-theta)
    xs, ys = xb * c - yb * s, xb * s + yb * c  # снимаем изгиб (поворот сохраняет расстояние до крепления)
    light = (1 - 0.16 * p) * (1 - 0.3 * max(p, 0) * np.clip(u_ear / R, 0, 1))  # отвернулось — темнее
    return xs, ys, light


def warp(img: Image.Image, pivot: tuple[float, float], p: float, R: float, side: int) -> tuple[Image.Image, Image.Image]:
    """Деформация картинки под позу p; side = 1 — голова слева (правое ухо), −1 — справа."""
    W, H = img.size
    gx, gy = np.meshgrid(np.arange(0, W + MESH, MESH, dtype=float), np.arange(0, H + MESH, MESH, dtype=float))
    xs, ys, light = inverse(side * (gx - pivot[0]), gy - pivot[1], p, R)
    sx, sy = pivot[0] + side * xs, pivot[1] + ys
    data = []
    for j in range(gx.shape[0] - 1):
        for i in range(gx.shape[1] - 1):
            box = (int(gx[j, i]), int(gy[j, i]), int(gx[j, i + 1]), int(gy[j + 1, i]))
            quad = (sx[j, i], sy[j, i], sx[j + 1, i], sy[j + 1, i], sx[j + 1, i + 1], sy[j + 1, i + 1], sx[j, i + 1], sy[j, i + 1])
            data.append((box, quad))
    out = img.transform((W, H), Image.MESH, data, Image.BILINEAR, fillcolor=(0,) * len(img.getbands()))
    shade = Image.fromarray((np.clip(light, 0, 1.5) * 170).astype(np.uint8)).resize((W, H), Image.BILINEAR)
    return out, shade


def ear_frames(photo: Image.Image, mask: Image.Image, cols: int, pivot: tuple[float, float], side: int) -> dict:
    w, h = photo.size
    pad = (round(w * PAD), round(h * PAD))
    big = Image.new("RGB", (w + 2 * pad[0], h + 2 * pad[1]), BG)
    big.paste(photo, pad)
    bigm = Image.new("L", big.size, 0)
    bigm.paste(mask, pad)
    detail = big.convert("L").filter(ImageFilter.UnsharpMask(radius=2, percent=180, threshold=2))
    rgba = Image.merge("RGBA", (*big.split(), bigm))  # маска едет вместе с картинкой
    piv = (pad[0] + pivot[0] * w, pad[1] + pivot[1] * h)
    R = h * 0.75
    gcols = round(cols * big.width / w)
    rows = round(gcols * big.height / big.width * art.CELL[0] / art.CELL[1])
    inside = np.asarray(detail)[np.asarray(bigm) > 128]
    lo, hi = np.percentile(inside, 2), np.percentile(inside, 98)  # контраст по самому уху, общий для поз

    shots = []
    for p in POSES:
        img, shade = warp(rgba, piv, p, R, side)
        lum, _ = warp(detail.convert("RGBA"), piv, p, R, side)
        k = np.asarray(shade, np.float32)[..., None] / 170
        a = np.asarray(img.getchannel("A"), np.float32)[..., None] / 255
        rgb = np.asarray(img.convert("RGB"), np.float32) * k
        faded = rgb * a + np.array(BG, np.float32) * (1 - a)  # края плавно уходят в фон окна
        small = Image.fromarray(faded.clip(0, 255).astype(np.uint8)).resize((gcols, rows), Image.LANCZOS)
        m = np.asarray(img.getchannel("A").resize((gcols, rows), Image.LANCZOS), np.float32) / 255
        L = np.asarray(lum.convert("L").resize((gcols, rows), Image.LANCZOS), np.float32)
        L *= np.asarray(shade.resize((gcols, rows), Image.BILINEAR), np.float32) / 170
        shots.append((small, m, L))

    # общая палитра: из поз покоя и крайних, чтобы цвета не прыгали между кадрами
    mosaic = Image.new("RGB", (gcols * 3, rows))
    for i, p in enumerate((0.0, -1.0, 1.0)):
        mosaic.paste(shots[int(np.argmin(abs(POSES - p)))][0], (i * gcols, 0))
    pal_img = mosaic.quantize(colors=len(ALPHABET), method=Image.Quantize.MEDIANCUT)
    ramp = np.array(list(art.RAMP))
    alpha = np.array(list(ALPHABET))
    frames = []
    for small, m, L in shots:
        v = np.clip((L - lo) / (hi - lo), 0, 1) ** 0.9 * np.minimum(1, m * 1.6)
        chars = np.where(m > 0.2, ramp[1 + np.round(v * (len(ramp) - 2)).astype(int)], " ")  # в ухе пробелов нет
        idx = np.asarray(small.quantize(palette=pal_img, dither=Image.Dither.NONE))
        frames.append((chars, alpha[idx]))

    used = np.zeros((rows, gcols), bool)
    for chars, _ in frames:
        used |= chars != " "
    ys, xs = np.where(used.any(1))[0], np.where(used.any(0))[0]
    sl = (slice(ys[0], ys[-1] + 1), slice(xs[0], xs[-1] + 1))
    rgb = pal_img.getpalette()[: 3 * len(ALPHABET)]
    return {
        "alphabet": ALPHABET,
        "palette": ["#%02x%02x%02x" % tuple(rgb[i:i + 3]) for i in range(0, len(rgb), 3)],
        "frames": [{"rows": ["".join(r) for r in c[sl]], "colors": ["".join(r) for r in k[sl]]} for c, k in frames],
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("photo")
    ap.add_argument("--cols", type=int, default=124, help="ширина уха в символах")
    args = ap.parse_args()
    photo = ImageOps.exif_transpose(Image.open(args.photo)).convert("RGB").crop(CROP)
    mask = Image.new("L", photo.size, 0)
    ImageDraw.Draw(mask).polygon(CONTOUR, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(25))
    box = mask.getbbox()
    photo, mask = photo.crop(box), mask.crop(box)
    size = (WORK, round(photo.height * WORK / photo.width))
    photo, mask = photo.resize(size, Image.LANCZOS), mask.resize(size, Image.LANCZOS)
    data = {
        "source": "https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg (public domain)",
        "poses": POSES.tolist(),
        "right": ear_frames(photo, mask, args.cols, PIVOT, 1),
        "left": ear_frames(ImageOps.mirror(photo), ImageOps.mirror(mask), args.cols, (1 - PIVOT[0], PIVOT[1]), -1),
    }
    art.EARS.parent.mkdir(exist_ok=True)
    art.EARS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    f = data["right"]["frames"][0]
    print(f"{art.EARS}: {len(POSES)} поз по {len(f['rows'][0])}×{len(f['rows'])} символов")


if __name__ == "__main__":
    main()
