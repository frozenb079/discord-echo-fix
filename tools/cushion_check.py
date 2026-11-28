"""Подбор запаса OUT_CUSHION по настоящему ритму микрофона, а не по короткому журналу.

  .venv\\Scripts\\python.exe tools\\cushion_check.py record recordings\\rhythm.npy [--secs 150]
  .venv\\Scripts\\python.exe tools\\cushion_check.py sim recordings\\rhythm.npy [--pauses 41,46,51,56] [--cushions 6,7,8,9]

record — время и размер каждого колбэка микрофона (только чтение, без вывода в кабель: можно при работающем echofix).
sim — ритм через настоящий echofix.Engine.on_out: в него раз в 7 с вставлены паузы (из журнала: «пауза микрофона
до N мс»; звук приходит пачкой после паузы), отдельно — пары пауз через 250 мс; обработка — очередь по 4 и 6 мс
на кадр; часы кабеля ±0,1 %. Брать запас, при котором пустот 0 во всех прогонах.
"""

from __future__ import annotations

import argparse
import collections
import sys
import time
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import echofix  # noqa: E402

FRAME = echofix.FRAME


def record(path: Path, secs: float) -> None:
    import pyaudiowpatch as pa

    log: list[tuple[float, int]] = []

    def cb(data, n, info, status):
        log.append((time.perf_counter(), n))
        return (None, pa.paContinue)

    with pa.PyAudio() as p:
        mic, _, _ = echofix.choose_devices(p, echofix.parse_args(["--test", "1"]))
        s = p.open(input=True, input_device_index=mic["index"], channels=mic["maxInputChannels"], format=pa.paInt16,
                   rate=echofix.RATE, frames_per_buffer=FRAME, stream_callback=cb)
        time.sleep(secs)
        s.stop_stream()
        s.close()
    a = np.array(log)
    np.save(path, a)
    gaps = np.diff(a[:, 0]) * 1000
    print(f"{mic['name']}: {len(a)} колбэков за {a[-1, 0] - a[0, 0]:.0f} с, паузы > 25 мс: {np.round(gaps[gaps > 25]).astype(int).tolist()}")


def with_pauses(t: np.ndarray, sizes: list[int], pair_ms: int | None, every: float = 7.0) -> np.ndarray:
    t, idx, j = t.copy(), 200, 0
    while idx < len(t) - 10:
        for g in [sizes[j % len(sizes)]] + ([pair_ms] if pair_ms else []):
            t[idx] = t[idx - 1] + g / 1000
            t[idx + 1:] = np.maximum(t[idx + 1:], t[idx])  # недоставленное приходит пачкой
            idx = int(np.searchsorted(t, t[idx] + 0.25))
            if idx >= len(t) - 10:
                return t
        idx, j = int(np.searchsorted(t, t[idx] + every)), j + 1
    return t


def frames_done(t_mic: np.ndarray, n_mic: np.ndarray, service_ms: float) -> np.ndarray:
    done, acc, prev = [], 0, -1.0
    for t, n in zip(t_mic, n_mic):
        acc += n
        while acc >= FRAME:  # поток обработки разбирает кадры по очереди
            acc -= FRAME
            prev = max(t, prev) + service_ms / 1000
            done.append(prev)
    return np.array(done)


def underruns(done: np.ndarray, cushion: int, drift: float, phase_ms: float) -> int:
    echofix.OUT_CUSHION, echofix.OUT_MAX_FRAMES = cushion, cushion + 6
    e = types.SimpleNamespace(out=collections.deque(), carry=np.zeros(0, np.int16), playing=False, out_ch=1,
                              fill_avg=None, qmin=10**9, qmax=0, dropped_out=0, underruns=0, slips=0)
    frame = np.zeros(FRAME, np.int16)
    period, t, i = FRAME / echofix.RATE * (1 + drift), phase_ms / 1000, 0
    while t < done[-1]:
        while i < len(done) and done[i] <= t:
            e.out.append(frame)
            i += 1
        echofix.Engine.on_out(e, None, FRAME, None, 0)
        t += period
    return e.underruns


def sim(path: Path, pauses: list[int], cushions: list[int]) -> None:
    a = np.load(path)
    t0, n = a[:, 0] - a[0, 0], a[:, 1].astype(int)
    for label, sizes, pair in ((f"паузы {pauses} мс", pauses, None), (f"пары {pauses[0]}+30 мс", pauses[:1], 30)):
        print(label)
        t = with_pauses(t0, sizes, pair)
        for service in (4.0, 6.0):
            done = frames_done(t, n, service)
            for c in cushions:
                u = [underruns(done, c, d, ph) for d in (-0.001, 0.0, 0.001) for ph in (0.0, 5.0)]
                print(f"  обработка {service:.0f} мс/кадр, запас {c * 10} мс: пустоты {u} → макс {max(u)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["record", "sim"])
    ap.add_argument("path", type=Path)
    ap.add_argument("--secs", type=float, default=150)
    ap.add_argument("--pauses", default="41,46,51,56")
    ap.add_argument("--cushions", default="6,7,8,9")
    args = ap.parse_args()
    if args.mode == "record":
        record(args.path, args.secs)
    else:
        sim(args.path, [int(x) for x in args.pauses.split(",")], [int(x) for x in args.cushions.split(",")])


if __name__ == "__main__":
    main()
