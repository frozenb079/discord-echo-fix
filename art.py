"""ASCII-графика окна: заголовок ECHOFIX и большие уши по бокам, которые иногда машут.

Уши — фотография «Closeup of a human ear» (автор אנדר-ויק, общественное достояние,
https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg), переведённая в цветные символы
скриптом tools/make_ears.py → art/ears.json: 21 поза взмаха (деформация фото с перспективой и светом),
в каждой — символы и цвет каждого символа. Движение — затухающая «пружина» (wave), 33 кадра в секунду.
Символы рисуются шрифтом Consolas в картинку (маски букв + numpy): смена кадра — миллисекунда,
а тысячи цветных кусков текста в Tk перерисовывались бы секунды.
"""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageTk

EARS = Path(__file__).resolve().parent / "art" / "ears.json"
RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tjfrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"  # от пустого к плотному
CELL = (3, 6)  # клетка символа в пикселях при масштабе экрана 100 %
INK, PAPER = 1.3, 0.62  # символ ярче цвета кожи на фото, клетка под ним — темнее: проступает объём
FPS = 33  # кадров в секунду во время взмаха

_LETTERS = {  # шрифт «ANSI Shadow» (FIGlet)
    "E": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"],
    "C": [" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"],
    "H": ["██╗  ██╗", "██║  ██║", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "F": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "██║     ", "╚═╝     "],
    "I": ["██╗", "██║", "██║", "██║", "██║", "╚═╝"],
    "X": ["██╗  ██╗", "╚██╗██╔╝", " ╚███╔╝ ", " ██╔██╗ ", "██╔╝ ██╗", "╚═╝  ╚═╝"],
}
BANNER = ["".join(_LETTERS[c][i] for c in "ECHOFIX") for i in range(6)]


def _font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("consolab.ttf", "consola.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def glyphs(cw: int, ch: int, ss: int = 4) -> np.ndarray:
    """Маски всех символов RAMP размером с клетку: рисуем вчетверо крупнее и уменьшаем — сглаженно."""
    W, H = cw * ss, ch * ss
    font = _font(round(W / 0.55))  # у Consolas ширина знака — 0,55 кегля
    ascent, descent = font.getmetrics() if hasattr(font, "getmetrics") else (H, 0)
    base = (H - ascent - descent) / 2 + ascent
    masks = []
    for c in RAMP:
        im = Image.new("L", (W, H), 0)
        ImageDraw.Draw(im).text(((W - font.getlength(c)) / 2, base), c, fill=255, font=font, anchor="ls")
        masks.append(np.asarray(im.resize((cw, ch), Image.LANCZOS), dtype=np.float32) / 255)
    return np.stack(masks)


def render(rows: list[str], colors: list[str], ear: dict, atlas: np.ndarray, bg: tuple[int, int, int]) -> Image.Image:
    """Поза уха → картинка: в каждой клетке символ цветом «чернил» на цветной «бумаге»."""
    R, C = len(rows), len(rows[0])
    _, ch, cw = atlas.shape
    glyph_of = np.zeros(128, np.int32)
    glyph_of[[ord(c) for c in RAMP]] = np.arange(len(RAMP))
    color_of = np.zeros(128, np.int32)
    color_of[[ord(c) for c in ear["alphabet"]]] = np.arange(len(ear["alphabet"]))
    chars = np.frombuffer("".join(rows).encode("ascii"), np.uint8).reshape(R, C)
    cols = np.frombuffer("".join(colors).encode("ascii"), np.uint8).reshape(R, C)
    pal = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in ear["palette"]], np.float32)
    rgb = pal[color_of[cols]]  # R×C×3
    empty = (chars == ord(" "))[..., None]
    ink = np.where(empty, bg, np.clip(rgb * INK, 0, 255))
    paper = np.where(empty, bg, np.clip(rgb * PAPER, 0, 255))
    m = atlas[glyph_of[chars]][..., None]  # R×C×ch×cw×1
    px = paper[:, :, None, None, :] * (1 - m) + ink[:, :, None, None, :] * m
    px = px.transpose(0, 2, 1, 3, 4).reshape(R * ch, C * cw, 3)
    return Image.fromarray(px.astype(np.uint8))


def wave(amp: float, freq: float, decay: float) -> list[float]:
    """Взмах живого уха: короткий замах к голове, рывок и затухающие колебания, как у пружины.
    Возвращает позу на каждый кадр (−1 — прижато, 1 — отведено)."""
    t = np.arange(0, 3.2 * decay + 0.2, 1 / FPS)
    p = amp * np.sin(2 * np.pi * freq * t) * np.exp(-t / decay)
    n = max(3, round(FPS * 0.12))
    windup = -0.25 * amp * np.sin(np.linspace(0, np.pi, n + 2)[1:-1])  # без нулей на концах: ухо не замирает перед рывком
    return [*windup.tolist(), *np.clip(p, -1, 1).tolist(), 0.0]


class Ear(tk.Label):
    """Ухо из ASCII-символов; play(позы) проигрывает анимацию по кадру на позу."""

    def __init__(self, parent: tk.Misc, ear: dict, poses: list[float], atlas: np.ndarray, bg: str) -> None:
        rgb = tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5))
        self.images = [ImageTk.PhotoImage(render(f["rows"], f["colors"], ear, atlas, rgb)) for f in ear["frames"]]
        self.poses = np.array(poses)
        self.rest = int(np.argmin(abs(self.poses)))
        super().__init__(parent, image=self.images[self.rest], bg=bg, borderwidth=0, highlightthickness=0)
        self.curve: list[float] = []

    def busy(self) -> bool:
        return bool(self.curve)

    def play(self, curve: list[float], delay_ms: int = 0) -> None:
        if not self.curve:
            self.curve = list(curve)
            self.after(delay_ms, self._next)

    def _next(self) -> None:
        if not self.curve:
            self.configure(image=self.images[self.rest])
            return
        p = self.curve.pop(0)
        self.configure(image=self.images[int(np.argmin(abs(self.poses - p)))])
        self.after(round(1000 / FPS), self._next)


def ears(parent: tk.Misc, bg: str) -> tuple[Ear, Ear] | None:
    """Левое и правое ухо; None, если art/ears.json нет. Размер клетки — по масштабу экрана."""
    if not EARS.exists():
        return None
    data = json.loads(EARS.read_text(encoding="utf-8"))
    scale = parent.winfo_fpixels("1i") / 96
    atlas = glyphs(max(2, round(CELL[0] * scale)), max(4, round(CELL[1] * scale)))
    return (Ear(parent, data["left"], data["poses"], atlas, bg), Ear(parent, data["right"], data["poses"], atlas, bg))
