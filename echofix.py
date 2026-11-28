"""echofix — убирает эхо колонок из микрофона и делает голос студийным перед Discord.

Схема: микрофон + то, что сейчас играет в колонках (WASAPI loopback, эталон эха)
→ WebRTC AEC3 (livekit.rtc.AudioProcessingModule)
→ студийная обработка voice.py (DeepFilterNet3, гейт, громкость, эквалайзер, компрессор, лимитер)
→ виртуальный кабель VB-CABLE.
В Discord микрофоном выбирается «CABLE Output (VB-Audio Virtual Cable)».
Каждую функцию можно выключить в settings.toml — на лету, без перезапуска (см. settings.py).

Обычно работает в фоне со значком в трее (tray.py, запускает start.bat). Этот файл — движок и консольный режим:
  python echofix.py help          справка (в консольном режиме — набрать help и Enter)
  python echofix.py --list        показать устройства
  python echofix.py               работать в консоли: микрофон и колонки Windows по умолчанию → CABLE Input
  python echofix.py --test 20     20 с записать raw.wav / clean.wav / ref.wav без вывода в кабель

Источники API:
  WebRTC APM в LiveKit: https://github.com/livekit/python-sdks/blob/main/livekit-rtc/livekit/rtc/apm.py
    (кадры строго по 10 мс; process_reverse_stream — звук колонок, process_stream — микрофон)
  WASAPI loopback: https://github.com/s0d3s/PyAudioWPatch/blob/master/examples/pawp_record_wasapi_loopback.py
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import gc
import queue
import sys
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pyaudiowpatch as pa
from livekit import rtc

from settings import APP_DIR, FIELDS, Settings, describe
from voice import Voice

RATE = 48_000
FRAME = RATE // 100  # WebRTC APM принимает только кадры по 10 мс
# Запас 80 мс перед выдачей: веб-камера замолкает на 40–56 мс (и пачку после паузы обработка разбирает по ~4 мс
# на кадр). Прогон её записанного ритма через on_out: 60 мс — до 5 пустот на 23 паузы, 70 — 1, 80 — 0.
OUT_CUSHION = 8
OUT_MAX_FRAMES = OUT_CUSHION + 6  # больше — сбрасываем старое, чтобы не росла задержка (60 мс сверх запаса на заминки)
# Часы микрофона и кабеля чуть расходятся (доли процента): без подстройки запас тает или растёт,
# и раз в минуту — дыра. Подстраиваем: 479 или 481 отсчёт плавно растягиваем/сжимаем в 480 (±0,2 %, не слышно).
STATS_EVERY = 5.0
VIRTUAL = "VB-Audio"  # виртуальные кабели не бывают ни микрофоном, ни колонками
MUTEX = "Local\\echofix"


def boost_process() -> None:
    """Высокий приоритет всему процессу: потоки окна и движка держат общую блокировку Python (GIL),
    и если игра вытеснит такой поток, звуковой поток ждёт его — инверсия приоритетов."""
    k32 = _kernel32()
    if not k32.SetPriorityClass(k32.GetCurrentProcess(), 0x80):  # HIGH_PRIORITY_CLASS
        raise OSError(ctypes.get_last_error(), "SetPriorityClass")


def _kernel32() -> ctypes.WinDLL:
    """kernel32 с верными типами: дескрипторы 64-битные, а ctypes по умолчанию режет их до int."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = k32.GetCurrentThread.restype = ctypes.c_void_p
    k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.GetPriorityClass.argtypes = [ctypes.c_void_p]
    k32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return k32


def boost_audio_thread() -> None:
    """MMCSS «Pro Audio»: Windows планирует поток как звуковой, и игра не отнимает у него процессор.
    Без этого под нагрузкой (Roblox) кадр шумодава изредка ждал 25–100 мс — дыры в звуке Discord.
    https://learn.microsoft.com/windows/win32/procthread/multimedia-class-scheduler-service"""
    try:
        avrt = ctypes.WinDLL("avrt")
        avrt.AvSetMmThreadCharacteristicsW.restype = ctypes.c_void_p
        h = avrt.AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(ctypes.c_ulong(0)))
        if h:
            avrt.AvSetMmThreadPriority(ctypes.c_void_p(h), 1)  # AVRT_PRIORITY_HIGH
            return
    except OSError:
        pass
    k32 = _kernel32()
    k32.SetThreadPriority(k32.GetCurrentThread(), 2)  # запасной путь: THREAD_PRIORITY_HIGHEST


class SetupError(Exception):
    """Не найдено или не подходит звуковое устройство — сообщение для человека."""


def claim_single_instance() -> bool:
    """Один echofix на пользователя: две копии сразу дали бы двойной звук в Discord.
    Именованный мьютекс Windows живёт, пока жив процесс (CreateMutexW, ERROR_ALREADY_EXISTS = 183)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    globals()["_mutex"] = k32.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183


def to_mono(data: bytes, channels: int) -> np.ndarray:
    x = np.frombuffer(data, dtype=np.int16)
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    return x.astype(np.int16)


def dbfs(power: float) -> str:
    return f"{10 * np.log10(max(power, 1e-12) / 32768**2):6.1f}"


def power(x: np.ndarray) -> float:
    return float(np.mean(x.astype(np.float64) ** 2)) if x.size else 0.0


def wasapi(p: pa.PyAudio) -> tuple[dict, list[dict]]:
    api = p.get_host_api_info_by_type(pa.paWASAPI)
    devs = [p.get_device_info_by_index(i) for i in range(p.get_device_count())]
    return api, [d for d in devs if d["hostApi"] == api["index"]]


def kind_of(d: dict) -> str:
    if d.get("isLoopbackDevice"):
        return "loop"
    return "mic" if d["maxInputChannels"] > 0 else "out"


def pick(devs: list[dict], kind: str, name: str) -> dict:
    found = [d for d in devs if kind_of(d) == kind and name.lower() in d["name"].lower()]
    if not found:
        raise SetupError(f"Не найдено устройство ({kind}) с «{name}» в названии. Список: echofix.py --list")
    return found[0]


def make_apm(echo: bool) -> rtc.AudioProcessingModule:
    # шум и громкость ведёт voice.py, от WebRTC — только эхо и срез гула ниже 80 Гц
    return rtc.AudioProcessingModule(
        echo_cancellation=echo, noise_suppression=False, high_pass_filter=True, auto_gain_control=False
    )


class Engine:
    def __init__(self, args: argparse.Namespace, on: dict[str, bool], mic_ch: int, ref_ch: int, out_ch: int) -> None:
        self.on = dict(on)  # переключатели; главный поток подменяет словарь целиком, рабочий только читает
        self.voice = Voice()
        self.apm_echo = on["echo_cancel"]
        self.apm = make_apm(self.apm_echo)
        self.delay_ms = args.delay_ms
        self.mic_ch, self.ref_ch, self.out_ch = mic_ch, ref_ch, out_ch
        self.events: queue.Queue = queue.Queue(maxsize=2000)
        self.out: collections.deque = collections.deque()
        self.carry = np.zeros(0, np.int16)
        self.stop = threading.Event()
        self.error: BaseException | None = None
        self.wavs: dict[str, wave.Wave_write] = {}
        self.reset_stats()
        self.dropped_in = self.dropped_out = self.underruns = 0
        self.playing = False
        self.slips = 0  # сколько раз подстраивали скорость
        self.fill_avg = None  # сглаженный запас: подстраиваемся под дрейф часов, а не под рывки
        self.mic_last, self.mic_gap = 0.0, 0.0  # самая длинная пауза между кадрами микрофона за период
        self.qmin, self.qmax = 10**9, 0  # запас в отсчётах за период статистики
        self.meter = {"mic": -120.0, "ref": -120.0, "out": -120.0}  # индикаторы для окна, дБFS

    def reset_stats(self) -> None:
        self.acc = {"mic": [0.0, 0], "ref": [0.0, 0], "out": [0.0, 0]}

    def record_to(self, folder: Path) -> None:
        for name in ("raw", "clean", "ref"):
            w = wave.open(str(folder / f"{name}.wav"), "wb")
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            self.wavs[name] = w

    # --- PortAudio callbacks (отдельные потоки): только кладём данные в очередь ---
    def _push(self, kind: str, data: bytes, ch: int) -> None:
        try:
            self.events.put_nowait((kind, to_mono(data, ch)))
        except queue.Full:
            self.dropped_in += 1

    def on_mic(self, data, n, info, status):
        now = time.perf_counter()
        if self.mic_last:
            self.mic_gap = max(self.mic_gap, now - self.mic_last)
        self.mic_last = now
        self._push("cap", data, self.mic_ch)
        return (None, pa.paContinue)

    def on_ref(self, data, n, info, status):
        self._push("ref", data, self.ref_ch)
        return (None, pa.paContinue)

    def on_out(self, data, n, info, status):
        while len(self.out) > OUT_MAX_FRAMES:
            self.out.popleft()
            self.dropped_out += 1
        if not self.playing:  # копим запас: на старте и после пустоты
            if len(self.out) < OUT_CUSHION:
                return (bytes(n * self.out_ch * 2), pa.paContinue)
            self.playing = True
        fill = len(self.carry) + len(self.out) * FRAME
        self.qmin, self.qmax = min(self.qmin, fill), max(self.qmax, fill)
        self.fill_avg = fill if self.fill_avg is None else self.fill_avg + (fill - self.fill_avg) * 0.02  # ~0,5 с
        target = OUT_CUSHION * FRAME
        take = n - 1 if self.fill_avg < target - FRAME // 2 else n + 1 if self.fill_avg > target + FRAME // 2 else n
        buf = self.carry
        while len(buf) < take and self.out:
            buf = np.concatenate([buf, self.out.popleft()])
        if len(buf) < take:
            self.underruns += 1
            self.playing = False
            self.fill_avg = None
            buf = np.concatenate([buf, np.zeros(take - len(buf), np.int16)])
        chunk, self.carry = buf[:take], buf[take:]
        if take != n:
            self.slips += 1
            chunk = np.interp(np.linspace(0, take - 1, n), np.arange(take), chunk).astype(np.int16)
        return (np.repeat(chunk[:, None], self.out_ch, axis=1).tobytes(), pa.paContinue)

    # --- обработка в одном потоке, в порядке поступления ---
    def run(self) -> None:
        pending = {"ref": np.zeros(0, np.int16), "cap": np.zeros(0, np.int16)}
        boost_audio_thread()
        try:
            while not self.stop.is_set():
                try:
                    kind, x = self.events.get(timeout=0.2)
                except queue.Empty:
                    continue
                buf = np.concatenate([pending[kind], x])
                while len(buf) >= FRAME:
                    self._process(kind, buf[:FRAME])
                    buf = buf[FRAME:]
                pending[kind] = buf
        except BaseException as e:  # noqa: BLE001 — сообщаем в главный поток
            self.error = e
            self.stop.set()

    def _process(self, kind: str, chunk: np.ndarray) -> None:
        frame = rtc.AudioFrame(bytearray(chunk.tobytes()), RATE, 1, FRAME)
        if kind == "ref":
            self.apm.process_reverse_stream(frame)
            self._acc("ref", chunk)
            self._wav("ref", chunk)
            return
        on = self.on
        if on["echo_cancel"] != self.apm_echo:  # конфиг WebRTC задаётся при создании — пересоздаём
            self.apm_echo = on["echo_cancel"]
            self.apm = make_apm(self.apm_echo)
        self.apm.set_stream_delay_ms(self.delay_ms)
        self.apm.process_stream(frame)
        clean = self.voice(np.frombuffer(frame.data, dtype=np.int16), on)
        self._acc("mic", chunk)
        self._acc("out", clean)
        self._wav("raw", chunk)
        self._wav("clean", clean)
        self.out.append(clean)

    def _acc(self, key: str, x: np.ndarray) -> None:
        pw = power(x)
        a = self.acc[key]
        a[0] += pw * len(x)
        a[1] += len(x)
        # как стрелка пульта: сразу вверх, вниз плавно — 30 дБ/с
        self.meter[key] = max(10 * np.log10(max(pw, 1e-12) / 32768**2), self.meter[key] - 0.3)

    def _wav(self, key: str, x: np.ndarray) -> None:
        if key in self.wavs:
            self.wavs[key].writeframes(x.tobytes())

    def stats_line(self) -> str:
        lv = {k: (s / n if n else 0.0) for k, (s, n) in self.acc.items()}
        self.reset_stats()
        gain = f" | усиление голоса {self.voice.level.gain_db:+5.1f} дБ" if self.on["level"] else ""
        if self.qmax:
            gain += f" | запас {self.qmin / FRAME * 10:.0f}–{self.qmax / FRAME * 10:.0f} мс, подстроек {self.slips}"
        gain += f" | пауза микрофона до {self.mic_gap * 1000:.0f} мс"
        self.qmin, self.qmax, self.mic_gap = 10**9, 0, 0.0
        return (
            f"микрофон {dbfs(lv['mic'])} дБ | колонки {dbfs(lv['ref'])} дБ | "
            f"в Discord {dbfs(lv['out'])} дБ{gain} | сбои {self.dropped_in}/{self.dropped_out}/{self.underruns}"
        )

    def close(self) -> None:
        for w in self.wavs.values():
            w.close()


HELP = """\
echofix — чистый голос для Discord: убирает эхо колонок и шум, выравнивает громкость.

Как пользоваться
  1. Запусти start.bat (или ярлык «Эхоподавление Discord» в автозагрузке). Программа работает в фоне:
     значок echofix — в трее у часов (если его не видно — стрелка «^» рядом с часами).
     Щелчок по значку — окно: статус, переключатели, журнал. Крестик окна прячет его обратно в трей.
     Выключить — правый щелчок по значку → «Выход» (или кнопка «Выключить» в окне).
  2. Discord → Настройки → Голос и видео:
     устройство ввода — CABLE Output (VB-Audio Virtual Cable);
     шумоподавление, эхоподавление и автоматическую регулировку усиления — выключить
     (это уже делает echofix, двойная обработка портит звук).

Переключатели — галочки в окне программы или файл {path}
  (поменяй true на false или обратно и сохрани). Применяются через секунду, без перезапуска. Сейчас:
{switches}

Строка статуса раз в 5 секунд
  микрофон / колонки / в Discord — средняя громкость, дБ (−90 и ниже — тишина)
  усиление голоса — насколько выравниватель поднимает твой голос
  сбои A/B/C — потери на входе / сброс запоздавшего звука / пустоты на выходе; норма 0/0/0
  Журнал всего этого — echofix.log в папке программы.

Консольный режим (в папке программы: .venv\\Scripts\\python.exe echofix.py …)
  без параметров            работать в консоли (пока работает фоновая — откажется, чтобы звук не двоился)
  help, -h, --help          эта справка; в работающей консоли — набрать help и Enter
  --list                    список звуковых устройств
  --test 20                 записать 20 с в recordings\\: raw.wav — как было, clean.wav — что слышит Discord
  --mic "GENERAL WEBCAM"    взять другой микрофон (часть названия из --list)
  --speakers "Динамики"     колонки, чьё эхо убирать (по умолчанию — вывод Windows)
  --out "CABLE Input"       куда отдавать звук (по умолчанию CABLE Input)
  --delay-ms 50             подсказка задержки эха, если эхо всё же пролезает
  Те же --mic/--speakers/--out/--delay-ms можно дописать в start.bat — их получит фоновый режим.
"""

Log = Callable[[str, str], None]  # (текст, вид: info | ready | stats)


def console_log(text: str, kind: str = "info") -> None:
    print(text, flush=True)


def help_text(settings: Settings) -> str:
    switches = "\n".join(
        f"    {k:<12} {'вкл ' if settings.values[k] else 'ВЫКЛ'}  {doc}" for k, (_, _, doc) in FIELDS.items()
    )
    return HELP.format(path=settings.path, switches=switches)


def read_commands(settings: Settings) -> None:
    """Команды, набранные в консоли работающей программы (отдельный поток, ждёт ввода)."""
    for line in sys.stdin:
        cmd = line.strip().lower()
        if cmd in ("help", "помощь", "?"):
            print(help_text(settings), flush=True)
        elif cmd:
            print(f"Не знаю команду «{cmd}». Справка — help", flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(add_help=False, usage="echofix.py [help] [--list] [--test SEC] [--mic ИМЯ] "
                                 "[--speakers ИМЯ] [--out ИМЯ] [--delay-ms МС]")  # справка — HELP
    ap.add_argument("command", nargs="?", choices=["help"])
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--mic")
    ap.add_argument("--speakers")
    ap.add_argument("--out", default="CABLE Input")
    ap.add_argument("--test", type=float)
    ap.add_argument("--delay-ms", type=int, default=50)
    return ap.parse_args(argv)


def list_devices() -> None:
    with pa.PyAudio() as p:
        for d in wasapi(p)[1]:
            print(f"{d['index']:3} {kind_of(d):4} {int(d['defaultSampleRate'])} Гц  {d['name']}")


def choose_devices(p: pa.PyAudio, args: argparse.Namespace) -> tuple[dict, dict, dict | None]:
    api, devs = wasapi(p)
    # CABLE Output — это наш же выход (и обычно ввод Windows по умолчанию), его слушать нельзя
    mic = p.get_device_info_by_index(api["defaultInputDevice"])
    if args.mic:
        mic = pick(devs, "mic", args.mic)
    elif VIRTUAL in mic["name"]:
        mic = next((d for d in devs if kind_of(d) == "mic" and VIRTUAL not in d["name"]), None)
        if not mic:
            raise SetupError("Нет настоящего микрофона, только виртуальные кабели")
    spk = args.speakers or p.get_device_info_by_index(api["defaultOutputDevice"])["name"]
    if VIRTUAL in spk:
        raise SetupError(f"Вывод Windows по умолчанию — «{spk}», а не колонки. Запусти set-audio-defaults.ps1")
    ref = pick(devs, "loop", spk)
    out = None if args.test else pick(devs, "out", args.out)
    for d in filter(None, (mic, ref, out)):
        if int(d["defaultSampleRate"]) != RATE:
            raise SetupError(f"«{d['name']}» работает на {int(d['defaultSampleRate'])} Гц, нужно 48000: "
                             "Панель управления → Звук → устройство → Свойства → Дополнительно.")
    return mic, ref, out


def run(args: argparse.Namespace, settings: Settings, stop: threading.Event, log: Log = console_log,
        on_engine: Callable[[Engine], None] | None = None) -> None:
    """Обрабатывает звук, пока не выставят stop (или не кончится --test).
    Не нашлось устройство — SetupError, сбой обработки — RuntimeError. on_engine получает движок (для индикаторов)."""
    with pa.PyAudio() as p:
        mic, ref, out = choose_devices(p, args)
        out_ch = min(2, out["maxOutputChannels"]) if out else 1
        eng = Engine(args, settings.values, mic["maxInputChannels"], ref["maxInputChannels"], out_ch)
        # Всё загруженное (модель, библиотеки, окно) — в «вечное» поколение: полная сборка мусора Python
        # иначе перебирает сотни тысяч объектов по 30–50 мс, держит GIL, и кадры микрофона опаздывают.
        gc.collect()
        gc.freeze()
        rec_dir = APP_DIR / "recordings"
        if args.test:
            rec_dir.mkdir(exist_ok=True)
            eng.record_to(rec_dir)

        log(f"микрофон: {mic['name']}\nэталон:   {ref['name']}\nвыход:    {out['name'] if out else '(тест, только запись)'}",
            "info")
        log(f"настройки: {describe(settings.values)}", "info")
        worker = threading.Thread(target=eng.run, daemon=True)
        worker.start()
        common = dict(format=pa.paInt16, rate=RATE, frames_per_buffer=FRAME)
        streams = []
        try:
            streams.append(p.open(input=True, input_device_index=ref["index"], channels=ref["maxInputChannels"],
                                  stream_callback=eng.on_ref, **common))
            streams.append(p.open(input=True, input_device_index=mic["index"], channels=mic["maxInputChannels"],
                                  stream_callback=eng.on_mic, **common))
            if out:
                streams.append(p.open(output=True, output_device_index=out["index"], channels=out_ch,
                                      stream_callback=eng.on_out, **common))
            if on_engine:
                on_engine(eng)
            log("Работаю.", "ready")
            t0 = last = time.monotonic()
            while not eng.stop.is_set() and not stop.wait(0.2):
                settings.poll()
                if settings.values != eng.on:  # правка файла или галочка в окне
                    eng.on = dict(settings.values)
                    log(f"настройки изменены: {describe(eng.on)}", "info")
                now = time.monotonic()
                if now - last >= STATS_EVERY:
                    log(eng.stats_line(), "stats")
                    last = now
                if args.test and now - t0 >= args.test:
                    break
        finally:
            eng.stop.set()  # первым: рабочий поток должен закончиться, даже если закрытие устройств упадёт
            for s in streams:
                try:  # выдернутая гарнитура может бросить здесь — остальные всё равно закрываем
                    s.stop_stream()
                    s.close()
                except OSError as e:
                    log(f"не закрылся звуковой поток: {e}", "info")
            worker.join(timeout=2)
            eng.close()
            gc.unfreeze()  # иначе этот движок (циклы через ошибку) останется в «вечном» поколении после перезапуска
        if eng.error:
            raise RuntimeError(f"Ошибка обработки: {eng.error!r}") from eng.error
        if args.test:
            log(f"Записи: {rec_dir}", "info")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    if args.command == "help" or args.help:
        print(help_text(Settings()))
        return 0
    if args.list:
        list_devices()
        return 0
    if not args.test and not claim_single_instance():
        print("echofix уже работает (значок в трее у часов). Выйди из него, чтобы запустить в консоли.",
              file=sys.stderr)
        return 3

    def log(text: str, kind: str = "info") -> None:
        print(text + (" Справка — набери help и нажми Enter. Остановить — Ctrl+C." if kind == "ready" else ""),
              flush=True)

    if not args.test:
        boost_process()
    settings = Settings()
    threading.Thread(target=read_commands, args=(settings,), daemon=True).start()
    try:
        run(args, settings, threading.Event(), log)
    except KeyboardInterrupt:
        pass
    except SetupError as e:
        print(e, file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
