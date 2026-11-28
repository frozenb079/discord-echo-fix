"""echofix в фоне: значок в трее у часов, по щелчку — окно в духе терминала:
состояние, индикаторы громкости, переключатели обработки, журнал.

Запуск без консоли (так делает start.bat):  .venv\\Scripts\\pythonw.exe tray.py [--hidden] [--mic …] [--speakers …]
  --hidden — не показывать окно при запуске (для автозагрузки). Остальные параметры — как у echofix.py.
Звук обрабатывает echofix.run() в отдельном потоке; сбой — перезапуск через 5 с.
Повторный запуск не создаёт вторую копию, а показывает окно уже работающей.

Значок: pystray, https://pystray.readthedocs.io/en/latest/usage.html — на Windows icon.run() работает в своём
потоке, пункт default=True срабатывает по щелчку. Окно: tkinter из стандартной библиотеки.
"""

from __future__ import annotations

import ctypes
import gc
import logging
import queue
import random
import subprocess
import sys
import threading
import textwrap
import time
import tkinter as tk
from logging.handlers import RotatingFileHandler

import pystray
from PIL import Image, ImageDraw, ImageTk

import art
import echofix
from settings import APP_DIR, FIELDS, Settings

RETRY_S = 5
LOG_KEEP = 400  # строк журнала в окне
SHOW_EVENT = "Local\\echofix-show"  # второй запуск «звонит» сюда, и первая копия показывает окно

C = {  # цвета «терминала»
    "bg": "#0a0d0b", "fg": "#c6d0c8", "dim": "#5c6a60", "green": "#3ddc84", "amber": "#e6b450",
    "red": "#ff5f56", "hover": "#17261c", "frame": "#2c7a4f", "banner": ("#7dffb0", "#5ff09a", "#45e086",
                                                                      "#33c873", "#27a85f", "#1d874c"),
}
STATE = {"start": ("ЗАПУСК…", "amber"), "ok": ("РАБОТАЕТ", "green"), "error": ("СБОЙ · ПЕРЕЗАПУСК ЧЕРЕЗ 5 С", "red")}
ICON = {"start": "#8a8a8a", "ok": "#2e9d5b", "error": "#d04545"}
W = 58  # ширина центральной панели, символов
BAR = 30  # ширина индикатора громкости

log = logging.getLogger("echofix")


def icon_image(color: str, size: int = 64) -> Image.Image:
    """Белый микрофон на цветном круге; цвет — состояние."""
    s = 256
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((4, 4, s - 4, s - 4), fill=color)
    d.rounded_rectangle((96, 40, 160, 150), radius=32, fill="white")  # капсула
    d.arc((66, 76, 190, 186), start=0, end=180, fill="white", width=18)  # дужка
    d.line((128, 184, 128, 214), fill="white", width=18)  # ножка
    d.line((90, 214, 166, 214), fill="white", width=18)  # подставка
    return im.resize((size, size), Image.LANCZOS)


def bar(db: float) -> list[tuple[str, str]]:
    """−60…0 дБFS → полоска «■» в три цвета, как индикатор на пульте."""
    n = round(max(0.0, min(1.0, (db + 60) / 60)) * BAR)
    zones = [(round(BAR * 0.8), "green"), (round(BAR * 0.95), "amber"), (BAR, "red")]  # до −12, до −3, выше
    out, start = [], 0
    for end, color in zones:
        k = max(0, min(n, end) - start)
        if k:
            out.append(("■" * k, color))
        start = end
    out.append(("·" * (BAR - n), "dim"))
    return out


def paint(t: tk.Text, parts: list[tuple[str, tuple[str, ...]]]) -> None:
    """Пишет текст с тегами в поле, заменяя только изменившиеся строки (прошлые хранятся в t.lines).
    configure() у Text не вызываем: он пересчитывает раскладку всех строк."""
    lines: list[list[tuple[str, tuple[str, ...]]]] = [[]]
    for text, tags in parts:
        for i, piece in enumerate(text.split("\n")):
            if i:
                lines.append([])
            if piece:
                lines[-1].append((piece, tags))
    old = getattr(t, "lines", [])
    if lines == old:
        return
    if len(lines) != len(old):
        t.delete("1.0", "end")
        t.insert("end", "\n" * (len(lines) - 1))
        old = [None] * len(lines)
    for n, (new, was) in enumerate(zip(lines, old), start=1):
        if new != was:
            t.delete(f"{n}.0", f"{n}.end")
            for piece, tags in reversed(new):
                t.insert(f"{n}.0", piece, tags)
    t.lines = lines


class ShowSignal:
    """Именованное событие Windows: второй запуск выставляет его, первая копия показывает окно."""

    def __init__(self) -> None:
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32.CreateEventW.restype = ctypes.c_void_p
        self.k32.OpenEventW.restype = ctypes.c_void_p
        self.handle = None

    def create(self) -> None:
        """Сразу после захвата мьютекса — чтобы второй запуск сразу находил событие."""
        self.handle = self.k32.CreateEventW(None, False, False, SHOW_EVENT)

    def listen(self, on_signal, stop: threading.Event) -> None:
        if not self.handle:
            log.warning("событие показа окна не создано: повторный запуск не откроет окно")
            return
        while not stop.is_set():
            if self.k32.WaitForSingleObject(ctypes.c_void_p(self.handle), 300) == 0:  # WAIT_OBJECT_0
                on_signal()

    def ring(self) -> bool:
        h = self.k32.OpenEventW(0x0002, False, SHOW_EVENT)  # EVENT_MODIFY_STATE
        if not h:
            return False
        self.k32.SetEvent(ctypes.c_void_p(h))
        self.k32.CloseHandle(ctypes.c_void_p(h))
        return True


class App:
    def __init__(self, args, settings: Settings | None = None, engine: bool = True, hidden: bool = False,
                 signal: ShowSignal | None = None) -> None:
        self.args = args
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()  # потоки звука и трея → окно
        self.settings = settings or Settings(log=lambda t: self.post("info", t))
        self.stop = threading.Event()
        self.state = "start"
        self.eng = None
        self.hint = ""
        self.root = tk.Tk()
        self.build()
        self.icons = {state: icon_image(color) for state, color in ICON.items()}  # рисуем раз, не на каждую смену
        self.icon = pystray.Icon("echofix", self.icons["start"], "echofix — запуск…", menu=pystray.Menu(
            pystray.MenuItem("Открыть", lambda: self.post("show"), default=True),
            pystray.MenuItem("Выход", lambda: self.post("quit")),
        ))
        self.icon_thread = threading.Thread(target=self.icon.run, daemon=True)
        self.icon_thread.start()
        if signal:
            threading.Thread(target=signal.listen, args=(lambda: self.post("show"), self.stop), daemon=True).start()
        if engine:
            self.engine = threading.Thread(target=self.engine_loop, daemon=True)
            self.engine.start()
        if hidden:
            self.root.withdraw()
        else:
            self.show()
        self.root.after(100, self.tick)
        self.root.after(3000, self.flap_ears)

    # --- поток звука ---
    def post(self, kind: str, text: str = "") -> None:
        if kind in ("info", "error", "stats"):
            log.info(text)
        self.events.put((kind, text))

    def engine_loop(self) -> None:
        while not self.stop.is_set():
            self.post("state", "start")
            try:
                echofix.run(self.args, self.settings, self.stop, self.engine_log, on_engine=self.set_engine)
            except echofix.SetupError as e:
                self.fail(f"Не запустилось: {e}")
            except Exception as e:  # noqa: BLE001 — любой сбой: в журнал и перезапуск
                log.exception("сбой обработки")
                self.fail(f"Сбой: {e}")
            self.eng = None
            if self.stop.wait(RETRY_S):
                return
            self.post("info", "Перезапускаю…")

    def set_engine(self, eng) -> None:
        self.eng = eng

    def engine_log(self, text: str, kind: str = "info") -> None:
        if kind == "ready":
            self.post("state", "ok")
        self.post("stats" if kind == "stats" else "info", text)

    def fail(self, text: str) -> None:
        self.post("state", "error")
        self.post("error", text)

    # --- окно ---
    def build(self) -> None:
        r = self.root
        r.title("echofix")
        r.configure(bg=C["bg"])
        r.protocol("WM_DELETE_WINDOW", self.hide)
        self.photo = ImageTk.PhotoImage(icon_image(ICON["ok"], 256))
        r.iconphoto(True, self.photo)
        r.option_add("*Font", ("Consolas", 10))

        body = tk.Frame(r, bg=C["bg"], padx=14, pady=10)
        body.pack(fill="both", expand=True)
        body.columnconfigure((0, 2), weight=1)
        body.rowconfigure(1, weight=1)
        self.ears = art.ears(body, bg=C["bg"]) or ()
        for col, ear in zip((0, 2), self.ears):
            ear.grid(row=0, column=col)
        # центр — три текстовых поля: заголовок (рисуется раз), живые индикаторы (10 раз в секунду),
        # переключатели и кнопки (при щелчке и наведении). Так перерисовывается только то, что изменилось.
        center = tk.Frame(body, bg=C["bg"])
        center.grid(row=0, column=1, padx=10)
        self.head, self.live, self.panel = (self.text(center, width=W, height=h) for h in (8, 7, 13))
        for t in (self.head, self.live, self.panel):
            t.configure(state="normal")  # правится только из кода; с клавиатуры — нельзя
            t.bind("<Key>", lambda e: "break")
            t.bind("<<Paste>>", lambda e: "break")
            t.pack()
        self.log_view = self.text(body, height=8, font=("Consolas", 9), fg=C["dim"])
        self.log_view.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=(10, 0))
        self.log_view.configure(state="normal")
        self.log_view.insert("end", "журнал ─────────────────────────────────────────\n", "frame")
        self.log_view.configure(state="disabled")

        for name in ("fg", "dim", "green", "amber", "red", "frame"):
            for t in (self.head, self.live, self.panel, self.log_view):
                t.tag_configure(name, foreground=C[name])
        for i, color in enumerate(C["banner"]):
            self.head.tag_configure(f"b{i}", foreground=color)
            self.head.insert("end", art.BANNER[i].center(W) + "\n", f"b{i}")
        self.head.insert("end", "чистый голос для Discord".center(W), "dim")
        self.live.tag_configure("bold", font=("Consolas", 10, "bold"))
        self.clickable: dict[str, callable] = {}
        for key in FIELDS:
            self.button(f"sw_{key}", lambda k=key: self.toggle(k), hint=FIELDS[key][2])
        self.button("help", self.show_help, hint="справка: как пользоваться, что значат цифры")
        self.button("file", self.open_file, hint="открыть settings.toml в Блокноте")
        self.button("hide", self.hide, hint="спрятать окно, работа продолжится — значок в трее")
        self.button("quit", self.quit, hint="выключить echofix совсем")
        self.render()
        r.update_idletasks()
        r.minsize(r.winfo_reqwidth(), r.winfo_reqheight())

    def text(self, parent, font=("Consolas", 10), fg=None, **kw) -> tk.Text:
        return tk.Text(parent, bg=C["bg"], fg=fg or C["fg"], font=font, relief="flat", borderwidth=0,
                       highlightthickness=0, cursor="arrow", insertwidth=0, selectbackground=C["hover"],
                       wrap="none", state="disabled", **kw)

    def button(self, tag: str, action, hint: str) -> None:
        self.clickable[tag] = action
        t = self.panel
        t.tag_bind(tag, "<Button-1>", lambda e: action())
        t.tag_bind(tag, "<Enter>", lambda e: self.hover(tag, hint))
        t.tag_bind(tag, "<Leave>", lambda e: self.hover(None, ""))

    def hover(self, tag: str | None, hint: str) -> None:
        for name in self.clickable:
            self.panel.tag_configure(name, background=C["hover"] if name == tag else "")
        self.panel.configure(cursor="hand2" if tag else "arrow")
        self.hint = hint
        self.render()

    def render(self) -> None:
        """Обновляет индикаторы и переключатели. Перерисовка в Tk дорогая (~40 мс на всю панель),
        поэтому меняются только изменившиеся строки — обычно три строки индикаторов."""
        e, on = self.eng, self.settings.values
        live: list[tuple[str, tuple[str, ...]]] = []
        panel: list[tuple[str, tuple[str, ...]]] = []

        def add(to: list, text: str, *tags: str) -> None:
            to.append((text, tags))

        label, color = STATE[self.state]
        add(live, "  состояние  ", "dim")
        add(live, "● " + label + "\n\n", color, "bold")
        meters = e.meter if (e and self.state == "ok") else {}
        for key, name in (("mic", "микрофон "), ("ref", "колонки  "), ("out", "в discord")):
            db = meters.get(key, -120.0)
            add(live, f"  {name} ", "dim")
            for chunk, c in bar(db):
                add(live, chunk, c)
            add(live, f" {db:5.0f} дБ\n" if db > -100 else "    — дБ\n", "fg")
        gain = f"{e.voice.level.gain_db:+5.1f} дБ" if (e and on["level"]) else "  выкл"
        drops = f"{e.dropped_in}/{e.dropped_out}/{e.underruns}" if e else "—"
        add(live, f"  усиление голоса {gain}", "dim")
        add(live, f"{'сбои ' + drops:>{W - 20 - len(gain)}}", "red" if e and drops != "0/0/0" else "dim")

        line = "─" * (W - 2)
        add(panel, f"┌─ обработка {line[12:]}┐\n", "frame")
        for key, (_, title, _) in FIELDS.items():
            add(panel, "│ ", "frame")
            add(panel, f"[{'■' if on[key] else ' '}] {title:<30}", f"sw_{key}", "fg" if on[key] else "dim")
            add(panel, f"{'вкл ' if on[key] else 'выкл'}", "green" if on[key] else "red")
            add(panel, " " * (W - 41) + "│\n", "frame")
        add(panel, f"└{line}┘\n", "frame")
        hint = textwrap.wrap(self.hint, W - 4)[:2] + ["", ""]
        add(panel, f"  {hint[0]}\n  {hint[1]}\n\n", "amber")
        add(panel, "  ")
        for tag, text in (("help", "[ справка ]"), ("file", "[ файл ]"), ("hide", "[ в трей ]"), ("quit", "[ выключить ]")):
            add(panel, text, tag, "red" if tag == "quit" else "green")
            add(panel, "  ")
        paint(self.live, live)
        paint(self.panel, panel)

    def append_log(self, text: str, tag: str = "dim") -> None:
        t = self.log_view
        t.configure(state="normal")
        for line in text.splitlines():
            t.insert("end", f"{time.strftime('%H:%M:%S')}  {line}\n", tag)
        if int(t.index("end-1c").split(".")[0]) > LOG_KEEP:
            t.delete("2.0", f"{int(t.index('end-1c').split('.')[0]) - LOG_KEEP}.0")
        t.see("end")
        t.configure(state="disabled")

    def tick(self) -> None:
        try:
            self._tick()
        finally:  # ошибка в одном обновлении не должна останавливать окно навсегда
            if not self.stop.is_set():
                self.root.after(100, self.tick)

    def _tick(self) -> None:
        try:
            while True:
                kind, text = self.events.get_nowait()
                if kind == "state":
                    self.state = text
                    self.icon.icon = self.icons[text]
                    self.icon.title = f"echofix — {STATE[text][0].lower()}"
                elif kind == "info":
                    self.append_log(text)
                elif kind == "error":
                    self.append_log(text, "red")
                elif kind == "show":
                    self.show()
                elif kind == "quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        if self.root.state() != "withdrawn":
            self.render()

    def flap_ears(self) -> None:
        """Иногда уши машут: оба (с лёгким разнобоем), одно или чуть дёргаются. Пока окно скрыто — не тратим силы."""
        if self.ears and self.root.state() in ("normal", "zoomed") and not any(e.busy() for e in self.ears):
            kind = random.random()
            if kind < 0.2:  # подёргивание одним ухом
                random.choice(self.ears).play(art.wave(random.uniform(0.25, 0.4), random.uniform(4, 5), 0.15))
            else:
                curve = art.wave(random.uniform(0.7, 1.0), random.uniform(2.4, 3.2), random.uniform(0.35, 0.55))
                chosen = self.ears if kind < 0.75 else (random.choice(self.ears),)
                for i, ear in enumerate(chosen):
                    ear.play(curve, delay_ms=i * random.randint(40, 110))
        if not self.stop.is_set():
            self.root.after(random.randint(4000, 12000), self.flap_ears)

    # --- действия ---
    def toggle(self, key: str) -> None:
        self.settings.save({**self.settings.values, key: not self.settings.values[key]})
        self.render()

    def open_file(self) -> None:
        subprocess.Popen(["notepad.exe", str(self.settings.path)])

    def show_help(self) -> None:
        win = tk.Toplevel(self.root, bg=C["bg"])
        win.title("echofix — справка")
        t = self.text(win, width=112, height=42)
        t.configure(wrap="word")
        t.pack(fill="both", expand=True, padx=14, pady=10)
        t.configure(state="normal")
        t.insert("end", echofix.help_text(self.settings))
        t.configure(state="disabled")

    def show(self) -> None:
        r = self.root
        r.deiconify()
        r.lift()
        r.attributes("-topmost", True)
        r.after(300, lambda: r.attributes("-topmost", False))
        r.focus_force()

    def hide(self) -> None:
        self.root.withdraw()

    def quit(self) -> None:
        log.info("выход")
        self.stop.set()
        try:
            self.icon.stop()
            self.icon_thread.join(timeout=1)  # дать значку исчезнуть из трея, а не остаться «призраком»
            if getattr(self, "engine", None):
                self.engine.join(timeout=3)  # звук закрывается в run() по stop
        finally:
            self.root.destroy()


def main() -> int:
    argv = sys.argv[1:]
    hidden = "--hidden" in argv
    args = echofix.parse_args([a for a in argv if a != "--hidden"])
    if args.test or args.list or args.help or args.command:
        ctypes.windll.user32.MessageBoxW(None, "help, --list и --test — только для консольного режима:\n"
                                         ".venv\\Scripts\\python.exe echofix.py help", "echofix", 0x40)
        return 2
    handler = RotatingFileHandler(APP_DIR / "echofix.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(message)s")
    sys.excepthook = lambda *exc: log.critical("необработанная ошибка", exc_info=exc)
    threading.excepthook = lambda a: log.critical("ошибка в потоке", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))

    signal = ShowSignal()
    gc_start = [0.0]

    def gc_watch(phase: str, info: dict) -> None:  # долгая сборка мусора = пауза звука; пишем в журнал
        if phase == "start":
            gc_start[0] = time.perf_counter()
        elif (ms := (time.perf_counter() - gc_start[0]) * 1000) > 10:
            log.info(f"сборка мусора Python: {ms:.0f} мс (поколение {info['generation']})")

    gc.callbacks.append(gc_watch)

    if not echofix.claim_single_instance():
        if not signal.ring():  # работает консольная копия — у неё нет окна
            ctypes.windll.user32.MessageBoxW(None, "echofix уже работает в консоли. Закрой её и запусти снова.",
                                             "echofix", 0x40)
        return 0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # чёткий текст на мониторах с масштабом 125–150 %
    except OSError:
        pass
    signal.create()
    echofix.boost_process()
    log.info("запуск фонового режима")
    app = App(args, hidden=hidden, signal=signal)
    app.root.report_callback_exception = lambda *exc: log.error("ошибка в окне", exc_info=exc)
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
