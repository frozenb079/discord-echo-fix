"""Скриншоты для README: настоящее окно echofix без звукового движка → docs/media/{window,switches,help}.png, ears.gif.

Индикаторы и журнал в кадре — типичные значения из echofix.log (движок не запускается, звук не трогается,
можно при работающем echofix.exe). Карточки: окно на фоне в палитре программы, скруглённые углы, тень.
Запуск в Windows (нужен экран):  .venv\\Scripts\\python.exe tools\\readme_media.py
"""

from __future__ import annotations

import ctypes
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageGrab

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "media"
sys.path.insert(0, str(ROOT))

import art  # noqa: E402
import echofix  # noqa: E402
import tray  # noqa: E402
from settings import FIELDS, Settings  # noqa: E402

BG = (10, 13, 11)
GIF_SCALE, GIF_COLORS = 0.7, 64  # ~2 МБ: ASCII-уши плохо сжимаются


def grab(win) -> Image.Image:
    win.update()
    x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
    return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB")


def shoot() -> dict[str, Image.Image | list[Image.Image]]:
    settings = Settings(Path(tempfile.mkdtemp()) / "settings.toml")
    app = tray.App(echofix.parse_args([]), settings=settings, engine=False)
    for ear in app.ears:  # случайные взмахи по таймеру выключены: кадры ушей ставим сами
        ear.busy = lambda: True
    app.eng = SimpleNamespace(
        meter={"mic": -31.0, "ref": -42.0, "out": -19.0},
        voice=SimpleNamespace(level=SimpleNamespace(gain_db=8.6)),
        dropped_in=0, dropped_out=0, underruns=0,
    )
    app.post("state", "ok")
    app.post("info", "микрофон: Микрофон (GENERAL WEBCAM)\n"
                     "эталон:   Динамики (High Definition Audio Device) [Loopback]\n"
                     "выход:    CABLE Input (VB-Audio Virtual Cable)")
    app.post("info", "настройки: " + ", ".join(f"{k} вкл" for k in FIELDS))
    app.post("info", "Работаю.")
    shots: dict = {}

    def pose(ear, p: float) -> None:
        ear.configure(image=ear.images[int(np.argmin(abs(ear.poses - p)))])

    def run() -> None:
        r = app.root
        r.attributes("-topmost", True)
        r.lift()
        shots["window"] = grab(r)

        app.hover("sw_gate", FIELDS["gate"][2])  # подсказка при наведении и выключенный эквалайзер
        settings.save({**settings.values, "eq": False})
        app.render()
        shots["switches"] = grab(r)
        app.hover(None, "")
        settings.save({**settings.values, "eq": True})
        app.render()

        curve = art.wave(0.95, 2.8, 0.45)
        lag = 3  # правое ухо чуть позже, как в tray.flap_ears
        frames = [grab(r)]
        for pl, pr in zip(curve + [0.0] * lag, [0.0] * lag + curve):
            pose(app.ears[0], pl)
            pose(app.ears[1], pr)
            frames.append(grab(r))
        shots["ears"] = frames
        r.attributes("-topmost", False)

        settings.path = Path(r"C:\Programs\echofix\settings.toml")  # в справке — обычная папка, не временная
        app.show_help()
        help_win = r.winfo_children()[-1]
        help_win.attributes("-topmost", True)
        help_win.lift()

        def finish() -> None:
            shots["help"] = grab(help_win)
            app.quit()

        help_win.after(500, finish)

    app.root.after(1500, run)
    app.root.mainloop()
    return shots


def rounded(size: tuple[int, int], r: int) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), r, fill=255)
    return m


def card(win: Image.Image, pad: int = 56) -> Image.Image:
    w, h = win.size
    W, H = w + 2 * pad, h + 2 * pad
    grad = Image.linear_gradient("L").resize((W, H))
    bg = Image.composite(Image.new("RGB", (W, H), (8, 20, 14)), Image.new("RGB", (W, H), (18, 56, 36)), grad)
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W * 0.1, H * 0.05, W * 0.9, H * 0.95), fill=90)
    bg = Image.composite(Image.new("RGB", (W, H), tray.ICON["ok"]), bg, glow.filter(ImageFilter.GaussianBlur(min(W, H) / 5)))
    shadow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + 14, pad + w, pad + h + 14), 12, fill=170)
    canvas = Image.composite(Image.new("RGBA", (W, H), (0, 0, 0, 255)), bg.convert("RGBA"),
                             shadow.filter(ImageFilter.GaussianBlur(22)))
    canvas.paste(win, (pad, pad), rounded(win.size, 12))
    ImageDraw.Draw(canvas).rounded_rectangle((pad, pad, pad + w - 1, pad + h - 1), 12, outline=tray.C["frame"], width=1)
    canvas.putalpha(rounded((W, H), 22))  # углы прозрачные — карточка смотрится на светлой и тёмной теме GitHub
    return canvas


def trim_bottom(im: Image.Image, keep: int = 18) -> Image.Image:
    ink = ImageChops.difference(im, Image.new("RGB", im.size, BG)).convert("L").point(lambda v: 255 if v > 24 else 0)
    return im.crop((0, 0, im.width, min(im.height, ink.getbbox()[3] + keep)))


def main() -> int:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    shots = shoot()
    OUT.mkdir(parents=True, exist_ok=True)
    card(shots["window"]).save(OUT / "window.png", optimize=True)
    center = shots["switches"]  # средняя колонка: заголовок, индикаторы, переключатели, подсказка, кнопки
    card(center.crop((380, 52, 802, 506)), pad=44).save(OUT / "switches.png", optimize=True)
    card(trim_bottom(shots["help"]), pad=44).save(OUT / "help.png", optimize=True)

    frames = [f.resize((round(f.width * GIF_SCALE), round(f.height * GIF_SCALE)), Image.LANCZOS) for f in shots["ears"]]
    palette = frames[len(frames) // 2].quantize(colors=GIF_COLORS, method=Image.Quantize.MEDIANCUT)
    gif = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    gif[0].save(OUT / "ears.gif", save_all=True, append_images=gif[1:], loop=0, optimize=True, disposal=1,
                duration=[900] + [round(1000 / art.FPS)] * (len(gif) - 2) + [1600])
    for name in ("window.png", "switches.png", "help.png", "ears.gif"):
        print(f"{name}: {(OUT / name).stat().st_size // 1024} КБ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
