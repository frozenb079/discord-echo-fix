<p align="center">
  <img src="docs/media/logo.svg" width="120" alt="echofix logo">
</p>

<h1 align="center">echofix</h1>

<p align="center">
  <b>Clean, studio-like voice for Discord — no speaker echo, no background noise.</b><br>
  A small Windows tray app that cleans up your microphone before Discord hears it.
</p>

<p align="center">
  <a href="https://github.com/frozenb079/discord-echo-fix/releases/latest"><img src="https://img.shields.io/github/v/release/frozenb079/discord-echo-fix?label=download&color=2e9d5b" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/python-3.14-3776AB" alt="Python 3.14">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/frozenb079/discord-echo-fix?color=blue" alt="License: GPL-3.0"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.ru.md">Русский</a>
</p>

![echofix window: live levels, processing switches and the log](docs/media/window.png)

Playing without headphones, your friends hear themselves through your microphone — the sound from your
speakers leaks back in. echofix fixes that: it takes your microphone and what your speakers are playing right
now, cancels the echo, removes noise, evens out the volume and sends the result to Discord through a virtual
cable.

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Usage](#usage)
- [Troubleshooting](#troubleshooting)
- [Building from source](#building-from-source)
- [Third-party components](#third-party-components)
- [License](#license)

## Features

- **Speaker echo cancellation** — WebRTC AEC3 uses what your speakers play as a reference, so others don't hear
  themselves even when you use speakers instead of headphones.
- **Neural noise suppression** — DeepFilterNet3, full band 48 kHz, runs on the CPU in real time.
- **Studio voice chain** — silence between phrases (no key clicks or breathing), automatic level, EQ,
  compressor and limiter.
- **Every stage can be switched on the fly** — checkboxes in the window or `settings.toml`; changes apply
  within a second, no restart.
- **Lives in the tray** — one instance, autostart, automatic restart 5 s after a failure.
- **Steady under load** — high process priority and an MMCSS "Pro Audio" thread keep the sound intact while
  you play games.
- **Terminal-style window** — live meters, a log, and big ASCII ears that flap every now and then.

> [!NOTE]
> The interface is in Russian. This README translates every label you need.

## Screenshots

<p align="center">
  <img src="docs/media/switches.png" width="42%" alt="Processing switches: a hint on hover, the equalizer switched off">
  <img src="docs/media/help.png" width="55%" alt="Built-in help">
</p>
<p align="center"><sub>Every stage switches on the fly, with a hint on hover · built-in help</sub></p>

<p align="center">
  <img src="docs/media/ears.gif" alt="The ASCII ears flap every now and then">
</p>
<p align="center"><sub>…and yes, the ears flap.</sub></p>

## How it works

```mermaid
flowchart LR
    mic["Microphone"] --> aec["WebRTC AEC3<br>echo cancellation"]
    spk["Speakers<br>(WASAPI loopback)"] -.->|echo reference| aec
    aec --> dfn["DeepFilterNet3<br>noise suppression"]
    dfn --> chain["Gate · Level · EQ<br>Compressor · Limiter"]
    chain --> cable["VB-CABLE"] --> discord["Discord"]
```

Audio is processed in 10 ms frames at 48 kHz. echofix keeps an 80 ms cushion to survive webcam microphones
that stall for up to 56 ms, so the total added latency is about 140 ms.

## Quick start

**Requirements:** Windows 10 or 11, [VB-CABLE](https://vb-audio.com/Cable/) (free virtual audio cable),
a microphone and speakers set to 48 kHz.

1. **Install VB-CABLE.** Windows often makes `CABLE Input` the default output after that — switch the
   default output back to your speakers in Sound settings, or run
   [`set-audio-defaults.ps1`](set-audio-defaults.ps1) (see [Troubleshooting](#troubleshooting)).
2. **Download echofix** from [Releases](https://github.com/frozenb079/discord-echo-fix/releases/latest),
   unzip `echofix-X.Y.Z-windows-x64.zip` anywhere and run `echofix\echofix.exe`.
   The exe is not code-signed, so Windows SmartScreen may warn you: **More info → Run anyway**.
3. **Set up Discord:** *User Settings → Voice & Video*:
   - **Input Device:** `CABLE Output (VB-Audio Virtual Cable)`;
   - turn **off** Discord's **Noise Suppression**, **Echo Cancellation** and **Automatic Gain Control** —
     echofix already does this, and double processing makes the voice worse.

That's it: the tray icon turns green and Discord receives the cleaned voice.

## Usage

### Tray and window

| Tray icon | Meaning |
| --- | --- |
| grey | starting |
| green | working |
| red | failure — restarts automatically in 5 s, the reason is in the log |

- **Left click** on the icon opens the window; **right click** → `Открыть` (Open) / `Выход` (Exit).
- Closing the window (×) only hides it — processing continues. Running echofix again just opens the window.
- Buttons at the bottom: `справка` (help), `файл` (open `settings.toml` in Notepad), `в трей` (hide to tray),
  `выключить` (quit).

### Processing switches

Click a line in the window or edit `settings.toml` next to `echofix.exe` (created on first run) — changes apply
within a second.

| Key | Label in the window | What it does |
| --- | --- | --- |
| `echo_cancel` | Подавление эха | removes speaker echo from the microphone |
| `denoise` | Шумоподавление | neural noise suppression (DeepFilterNet3) |
| `gate` | Тишина в паузах | silence between phrases: no key clicks or breathing |
| `level` | Выравнивание громкости | evens out the voice volume automatically |
| `eq` | Эквалайзер | removes hum and boxiness, adds clarity |
| `compressor` | Компрессор | keeps quiet and loud syllables at an even volume |
| `limiter` | Лимитер | protects against overload and distortion on loud sounds |

### Meters and status line

The window shows live meters; every 5 seconds the same numbers go to `echofix.log` next to the exe:

- `микрофон` / `колонки` / `в Discord` — level of the microphone, the speakers and the processed voice, dB
  (−90 and below is silence);
- `усиление голоса` — how much the leveller raises your voice;
- `сбои A/B/C` — input losses / late audio dropped / output gaps. **Normal is `0/0/0`.**

### Autostart

Press <kbd>Win</kbd>+<kbd>R</kbd>, type `shell:startup`, and create a shortcut to `echofix.exe` there with the
`--hidden` argument — echofix will start with Windows straight into the tray.

### Command-line options

| Option | Description |
| --- | --- |
| `--hidden` | start in the tray without showing the window |
| `--mic "NAME"` | use another microphone (part of its name) |
| `--speakers "NAME"` | speakers whose echo to cancel (default: Windows output) |
| `--out "NAME"` | where to send the voice (default: `CABLE Input`) |
| `--delay-ms 50` | echo delay hint, if some echo still leaks through |

By default echofix takes the Windows default microphone (skipping virtual cables) and the default output.

## Troubleshooting

<details>
<summary><b><code>«…» работает на 44100 Гц, нужно 48000</code> (device runs at 44.1 kHz)</b></summary>

Control Panel → Sound → the device → Properties → Advanced → choose a 48000 Hz format. This applies to the
microphone, the speakers and the cable.
</details>

<details>
<summary><b><code>Вывод Windows по умолчанию — «CABLE Input …», а не колонки</code> (cable is the default output)</b></summary>

VB-CABLE became the default output. Switch it back in Sound settings or run the script from the repository
(the default speaker name in it is the Russian `Динамики`; on English Windows pass `Speakers`):

```powershell
powershell -ExecutionPolicy Bypass -File .\set-audio-defaults.ps1 -Playback "Speakers"
```

It sets your speakers as the default output and `CABLE Output` as the default input.
</details>

<details>
<summary><b>Some echo still leaks through</b></summary>

Try a delay hint, e.g. `echofix.exe --delay-ms 80` (default 50), and check that `--speakers` points to the
device you actually listen on.
</details>

<details>
<summary><b>Discord hears nothing</b></summary>

Check that the tray icon is green, Discord's input device is `CABLE Output (VB-Audio Virtual Cable)`, and
the `в Discord` meter moves when you speak. The reason for a failure is in the window log and `echofix.log`.
</details>

<details>
<summary><b>Dropouts while gaming</b></summary>

Look at `сбои A/B/C` and `пауза микрофона до N мс` (longest microphone stall) in
`echofix.log`, then [open an issue](https://github.com/frozenb079/discord-echo-fix/issues) with that part of the
log.
</details>

## Building from source

Requires Python 3.14 on Windows.

```bat
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
start.bat
```

`start.bat` runs the tray app (`tray.py`) without a console. The engine also has a console mode:

```bat
.venv\Scripts\python.exe echofix.py help       :: full help (in Russian)
.venv\Scripts\python.exe echofix.py --list     :: list audio devices
.venv\Scripts\python.exe echofix.py --test 20  :: record 20 s to recordings\ (raw, clean, ref) without the cable
```

Build `echofix.exe` (the result is the `dist\echofix` folder — move it as a whole):

```bat
.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.venv\Scripts\python.exe -m PyInstaller echofix.spec --noconfirm
```

<details>
<summary><b>Project layout</b></summary>

| Path | Purpose |
| --- | --- |
| `echofix.py` | audio engine, device selection, console mode |
| `voice.py` | studio chain: DeepFilterNet3, gate, level, EQ, compressor, limiter |
| `settings.py` | switches in `settings.toml`, reloaded on the fly |
| `tray.py` | tray icon and window |
| `art.py`, `art/ears.json` | ASCII art: banner and ears (generator: `tools/make_ears.py`) |
| `models/dfn3_streaming.onnx` | noise suppression model |
| `echofix.spec` | PyInstaller build |
| `set-audio-defaults.ps1` | restore Windows default audio devices after installing VB-CABLE |
| `tools/` | helper scripts: ear generator, audio cushion check, README screenshots |
</details>

## Third-party components

- `models/dfn3_streaming.onnx` — DeepFilterNet3 in ONNX from
  [kimtos-labs/denoiser-dfn3](https://huggingface.co/kimtos-labs/denoiser-dfn3), Apache-2.0
  ([`models/LICENSE`](models/LICENSE)); original model — [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet).
- `art/ears.json` — made from the photo
  ["Closeup of a human ear"](https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg), public domain.
- Libraries ([`requirements.txt`](requirements.txt)):
  [livekit](https://github.com/livekit/python-sdks) (WebRTC audio processing, Apache-2.0),
  [pedalboard](https://github.com/spotify/pedalboard) (GPL-3.0),
  [onnxruntime](https://github.com/microsoft/onnxruntime) (MIT),
  [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) (Apache-2.0),
  [pystray](https://github.com/moses-palmer/pystray) (LGPL-3.0),
  [NumPy](https://numpy.org) (BSD-3-Clause),
  [Pillow](https://python-pillow.org) (MIT-CMU).

## License

© 2026 frozenb079. [GNU GPL v3.0](LICENSE): you may use, modify and share echofix, including the built exe,
provided the source of any modified version is published under the same license.
