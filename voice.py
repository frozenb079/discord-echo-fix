"""Студийная обработка голоса после эхоподавления, кадрами по 10 мс (480 отсчётов, 48 кГц).

Цепочка как у звукорежиссёра (каждое звено выключается в settings.toml):
  DeepFilterNet3 (нейросетевое шумоподавление, полный диапазон 48 кГц)
  → гейт по распознаванию речи: тишина между фразами, без щелчков клавиш и дыхания
  → выравнивание громкости речи (медленный «фейдер», только на речи)
  → эквалайзер: срез гула, убрать «бубнение» коробки, добавить разборчивость и воздух
  → компрессор → лимитер (не даёт перегрузить Discord).

Источники:
  DeepFilterNet3, потоковый ONNX (вход 480 отсчётов + состояние модели):
    https://huggingface.co/kimtos-labs/denoiser-dfn3 (экспорт torchDF: https://github.com/grazder/DeepFilterNet)
  Pedalboard, потоковая обработка с reset=False: https://spotify.github.io/pedalboard/reference/pedalboard.html
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import onnxruntime as ort
from pedalboard import (
    Compressor,
    Gain,
    HighShelfFilter,
    HighpassFilter,
    Limiter,
    Pedalboard,
    PeakFilter,
)

RATE = 48_000
FRAME = 480
MODEL = Path(__file__).resolve().parent / "models" / "dfn3_streaming.onnx"

TARGET_DB = -20.0  # средняя громкость речи перед компрессором, дБFS
SPEECH_LSNR_DB = 5.0  # DeepFilterNet оценивает SNR кадра; выше порога — речь (щелчки клавиш — редко)
SPEECH_FLOOR_DB = -60.0  # и кадр не тише этого
LEVEL_TAU_S = 2.0  # за сколько секунд «фейдер» догоняет новую громкость голоса
GAIN_STEP_DB = 0.15  # максимум изменения усиления за кадр (15 дБ/с) — без «качания»
GAIN_RANGE_DB = (-12.0, 24.0)
GATE_HOLD = 25  # кадров (250 мс) гейт держится открытым после последнего кадра речи
GATE_FLOOR_DB = -40.0  # насколько глушить паузы
GATE_OPEN_DB, GATE_CLOSE_DB = 20.0, 4.0  # скорость за кадр: открывается сразу, закрывается за ~100 мс


def db(x: np.ndarray) -> float:
    return 10 * float(np.log10(np.mean(np.square(x, dtype=np.float64)) + 1e-12))


class Denoiser:
    """DeepFilterNet3: на вход и выход float32 [-1, 1], 480 отсчётов."""

    def __init__(self, path: Path = MODEL, atten_lim_db: float = 0.0) -> None:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1  # 3 мс на кадр, одного ядра хватает
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.states = np.zeros(self.session.get_inputs()[1].shape[0], np.float32)
        self.lim = np.array(atten_lim_db, np.float32)  # 0 — давить шум без ограничения

    def __call__(self, x: np.ndarray) -> tuple[np.ndarray, float]:
        y, self.states, lsnr = self.session.run(
            None, {"input_frame": x, "states": self.states, "atten_lim_db": self.lim}
        )
        return y, float(lsnr[0])


class Leveler:
    """Держит среднюю громкость речи около TARGET_DB: тихий голос поднимает, громкий опускает."""

    def __init__(self) -> None:
        self.level_db = TARGET_DB
        self.gain_db = 0.0
        self.alpha = FRAME / RATE / LEVEL_TAU_S

    def __call__(self, x: np.ndarray, speech: bool) -> np.ndarray:
        if speech:
            self.level_db += (db(x) - self.level_db) * self.alpha
        want = float(np.clip(TARGET_DB - self.level_db, *GAIN_RANGE_DB))
        new = self.gain_db + float(np.clip(want - self.gain_db, -GAIN_STEP_DB, GAIN_STEP_DB))
        ramp = np.linspace(10 ** (self.gain_db / 20), 10 ** (new / 20), len(x), dtype=np.float32)
        self.gain_db = new
        return x * ramp


class Gate:
    """Глушит паузы, где нейросеть не слышит речи: щелчки клавиш, дыхание, хвосты эха.
    Обычный гейт по громкости тут не работает — щелчок бывает громче тихого слова."""

    def __init__(self) -> None:
        self.hold = 0
        self.gain_db = 0.0  # стартует открытым и закрывается за ~100 мс, если речи нет

    def __call__(self, x: np.ndarray, speech: bool) -> np.ndarray:
        self.hold = GATE_HOLD if speech else max(self.hold - 1, 0)
        want = 0.0 if self.hold else GATE_FLOOR_DB
        new = float(np.clip(want, self.gain_db - GATE_CLOSE_DB, self.gain_db + GATE_OPEN_DB))
        ramp = np.linspace(10 ** (self.gain_db / 20), 10 ** (new / 20), len(x), dtype=np.float32)
        self.gain_db = new
        return x * ramp


def studio_chain() -> dict[str, Pedalboard]:
    """Звенья по ключам settings.toml, в порядке обработки."""
    return {
        "eq": Pedalboard([
            HighpassFilter(cutoff_frequency_hz=90),  # гул, топот, удары по столу, «пыхи» на п/б
            PeakFilter(cutoff_frequency_hz=300, gain_db=-3.0, q=1.0),  # «бочка»/коробка комнаты
            PeakFilter(cutoff_frequency_hz=3500, gain_db=3.0, q=0.9),  # разборчивость
            HighShelfFilter(cutoff_frequency_hz=10_000, gain_db=2.0, q=0.7),  # воздух
        ]),
        "compressor": Pedalboard([
            Compressor(threshold_db=-24, ratio=3, attack_ms=5, release_ms=100),
            Gain(gain_db=4),
        ]),
        "limiter": Pedalboard([
            Limiter(threshold_db=-1.5, release_ms=60),  # лимитер JUCE сам поднимает выход до 0 дБFS
            Gain(gain_db=-1.5),  # потолок пиков −1.5 дБFS, запас от перегруза
        ]),
    }


class Voice:
    """Обрабатывает один кадр int16 (480 отсчётов) и возвращает обработанный кадр int16."""

    def __init__(self, atten_lim_db: float = 0.0) -> None:
        self.denoise = Denoiser(atten_lim_db=atten_lim_db)
        self.gate = Gate()
        self.level = Leveler()
        self.boards = studio_chain()
        self.lsnr = 0.0
        self.was: dict[str, bool] = {}
        # первые вызовы ONNX и pedalboard медленные (~25 мс) — прогреваем до старта звука, иначе в Discord пропуск
        noise = (np.random.default_rng(0).standard_normal((3, FRAME)) * 300).astype(np.int16)
        for frame in noise:
            self(frame, dict.fromkeys(("denoise", "gate", "level", "eq", "compressor", "limiter"), True))
        self.denoise.states[:] = 0
        self.gate, self.level, self.was = Gate(), Leveler(), {}
        for board in self.boards.values():
            board.reset()

    def __call__(self, frame: np.ndarray, on: dict[str, bool]) -> np.ndarray:
        """on — переключатели из settings.toml; включённое заново звено стартует с чистого состояния."""
        started = {k for k, v in on.items() if v and not self.was.get(k, True)}
        self.was = dict(on)
        x = frame.astype(np.float32) / 32768
        clean, self.lsnr = self.denoise(x)  # нейросеть нужна всегда: по ней гейт и «фейдер» узнают речь
        y = clean if on["denoise"] else x
        speech = self.lsnr > SPEECH_LSNR_DB and db(clean) > SPEECH_FLOOR_DB
        if on["gate"]:
            if "gate" in started:
                self.gate = Gate()
            y = self.gate(y, speech)
        if on["level"]:
            if "level" in started:
                self.level.gain_db = 0.0  # плавно, 15 дБ/с, вернётся к нужному усилению
            y = self.level(y, speech)
        y = y[None, :]
        for key, board in self.boards.items():
            if on[key]:
                if key in started:
                    board.reset()
                y = board(y, RATE, reset=False)
        return np.clip(y[0] * 32768, -32768, 32767).astype(np.int16)
