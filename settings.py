"""Переключатели обработки в settings.toml в папке программы. Файл перечитывается на лету:
сохранил в Блокноте (или щёлкнул галочку в окне трея) — через секунду изменения уже в Discord.

Формат: TOML (стандартный tomllib), https://docs.python.org/3/library/tomllib.html
"""

from __future__ import annotations

import sys
import threading
import tomllib
from collections.abc import Callable
from pathlib import Path

# папка программы: рядом с echofix.exe (сборка PyInstaller) или со скриптами — здесь настройки, журнал, записи
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
PATH = APP_DIR / "settings.toml"

# ключ: (по умолчанию, название в окне, что делает)
FIELDS: dict[str, tuple[bool, str, str]] = {
    "echo_cancel": (True, "Подавление эха", "убирать эхо колонок из микрофона"),
    "denoise": (True, "Шумоподавление", "нейросетевое шумоподавление (DeepFilterNet3)"),
    "gate": (True, "Тишина в паузах", "тишина в паузах между фразами: без щелчков клавиш и дыхания"),
    "level": (True, "Выравнивание громкости", "автоматически выравнивать громкость голоса"),
    "eq": (True, "Эквалайзер", "эквалайзер: убрать гул и «бубнение», добавить разборчивость"),
    "compressor": (True, "Компрессор", "компрессор: ровная громкость тихих и громких слогов"),
    "limiter": (True, "Лимитер", "лимитер: защита от перегруза и хрипа на громких звуках"),
}
DEFAULTS = {k: f[0] for k, f in FIELDS.items()}


def render(values: dict[str, bool]) -> str:
    width = max(map(len, FIELDS))
    lines = [
        "# Настройки echofix: true — включено, false — выключено.",
        "# Сохрани файл — изменения применятся через секунду, перезапуск не нужен.",
        "",
    ]
    lines += [f"{k:<{width}} = {str(values[k]).lower():<5}  # {doc}" for k, (_, _, doc) in FIELDS.items()]
    return "\n".join(lines) + "\n"


def describe(s: dict[str, bool]) -> str:
    return ", ".join(f"{k} {'вкл' if v else 'ВЫКЛ'}" for k, v in s.items())


class Settings:
    """Текущие переключатели в .values (словарь только заменяется целиком — читать можно из любого потока).
    poll() подхватывает правку файла, save() — галочку из окна."""

    def __init__(self, path: Path = PATH, log: Callable[[str], None] = print) -> None:
        self.path = path
        self.log = log
        self.lock = threading.Lock()
        if not path.exists():
            path.write_text(render(DEFAULTS), encoding="utf-8")
        self.mtime = 0.0
        self.values = dict(DEFAULTS)
        self.poll()

    def save(self, values: dict[str, bool]) -> None:
        with self.lock:
            self.path.write_text(render(values), encoding="utf-8")
            self.mtime = self.path.stat().st_mtime
            self.values = dict(values)

    def poll(self) -> dict[str, bool] | None:
        with self.lock:
            return self._poll()

    def _poll(self) -> dict[str, bool] | None:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            return None  # удалили — работаем с последними настройками
        if mtime == self.mtime:
            return None
        self.mtime = mtime
        try:
            raw = tomllib.loads(self.path.read_text(encoding="utf-8-sig"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as e:
            self.log(f"settings.toml не прочитан, оставляю прежние настройки: {e}")
            return None
        new = dict(DEFAULTS)
        for k, v in raw.items():
            if k not in FIELDS:
                self.log(f"settings.toml: неизвестный ключ «{k}», пропускаю. Есть: {', '.join(FIELDS)}")
            elif not isinstance(v, bool):
                self.log(f"settings.toml: {k} = {v!r} — нужно true или false, оставляю {str(self.values[k]).lower()}")
                new[k] = self.values[k]
            else:
                new[k] = v
        if new == self.values:
            return None
        self.values = new
        return new
