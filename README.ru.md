<p align="center">
  <img src="docs/media/logo.svg" width="120" alt="Логотип echofix">
</p>

<h1 align="center">echofix</h1>

<p align="center">
  <b>Чистый «студийный» голос для Discord — без эха колонок и без шума.</b><br>
  Небольшая программа для Windows в трее: очищает микрофон до того, как его услышит Discord.
</p>

<p align="center">
  <a href="https://github.com/frozenb079/discord-echo-fix/releases/latest"><img src="https://img.shields.io/github/v/release/frozenb079/discord-echo-fix?label=download&color=2e9d5b" alt="Последний релиз"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/python-3.14-3776AB" alt="Python 3.14">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/frozenb079/discord-echo-fix?color=blue" alt="Лицензия GPL-3.0"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Русский</b>
</p>

![Окно echofix: индикаторы громкости, переключатели обработки и журнал](docs/media/window.png)

Когда играешь без наушников, друзья слышат сами себя: звук из колонок попадает обратно в микрофон. echofix
это исправляет — берёт микрофон и то, что сейчас играет в колонках, убирает эхо и шум, выравнивает громкость
и отдаёт результат в Discord через виртуальный кабель.

## Содержание

- [Возможности](#возможности)
- [Скриншоты](#скриншоты)
- [Как это работает](#как-это-работает)
- [Быстрый старт](#быстрый-старт)
- [Как пользоваться](#как-пользоваться)
- [Если что-то не так](#если-что-то-не-так)
- [Сборка из исходников](#сборка-из-исходников)
- [Чужие материалы](#чужие-материалы)
- [Лицензия](#лицензия)

## Возможности

- **Подавление эха колонок** — WebRTC AEC3 берёт звук колонок как эталон, и собеседники не слышат себя,
  даже если ты сидишь без наушников.
- **Нейросетевое шумоподавление** — DeepFilterNet3, полный диапазон 48 кГц, в реальном времени на процессоре.
- **Студийная цепочка** — тишина между фразами (без щелчков клавиш и дыхания), выравнивание громкости,
  эквалайзер, компрессор и лимитер.
- **Каждое звено выключается на лету** — галочкой в окне или в `settings.toml`, применяется за секунду,
  без перезапуска.
- **Живёт в трее** — один экземпляр, автозапуск, сам перезапускается через 5 с после сбоя.
- **Не рвётся под нагрузкой** — высокий приоритет процесса и поток обработки в MMCSS «Pro Audio»: звук
  держится, пока ты играешь.
- **Окно в духе терминала** — живые индикаторы, журнал и большие ASCII-уши, которые иногда машут.

## Скриншоты

<p align="center">
  <img src="docs/media/switches.png" width="42%" alt="Переключатели обработки: подсказка при наведении, эквалайзер выключен">
  <img src="docs/media/help.png" width="55%" alt="Встроенная справка">
</p>
<p align="center"><sub>Каждое звено выключается на лету, с подсказкой при наведении · встроенная справка</sub></p>

<p align="center">
  <img src="docs/media/ears.gif" alt="ASCII-уши иногда машут">
</p>
<p align="center"><sub>…и да, уши машут.</sub></p>

## Как это работает

```mermaid
flowchart LR
    mic["Микрофон"] --> aec["WebRTC AEC3<br>подавление эха"]
    spk["Колонки<br>(WASAPI loopback)"] -.->|эталон эха| aec
    aec --> dfn["DeepFilterNet3<br>шумоподавление"]
    dfn --> chain["Гейт · Громкость · EQ<br>Компрессор · Лимитер"]
    chain --> cable["VB-CABLE"] --> discord["Discord"]
```

Звук обрабатывается кадрами по 10 мс на 48 кГц. echofix держит запас 80 мс, чтобы пережить микрофоны
веб-камер, которые замолкают до 56 мс, поэтому общая добавленная задержка — около 140 мс.

## Быстрый старт

**Нужно:** Windows 10 или 11, [VB-CABLE](https://vb-audio.com/Cable/) (бесплатный виртуальный кабель),
микрофон и колонки на 48 кГц.

1. **Установи VB-CABLE.** После этого Windows часто делает `CABLE Input` выводом по умолчанию — верни колонки
   в параметрах звука или запусти [`set-audio-defaults.ps1`](set-audio-defaults.ps1)
   (см. [Если что-то не так](#если-что-то-не-так)).
2. **Скачай echofix** из [Releases](https://github.com/frozenb079/discord-echo-fix/releases/latest),
   распакуй `echofix-X.Y.Z-windows-x64.zip` в любую папку и запусти `echofix\echofix.exe`.
   У exe нет цифровой подписи, поэтому Windows SmartScreen может предупредить: **Подробнее → Выполнить в любом
   случае**.
3. **Настрой Discord:** *Настройки → Голос и видео*:
   - **Устройство ввода:** `CABLE Output (VB-Audio Virtual Cable)`;
   - **выключи** в Discord **шумоподавление**, **эхоподавление** и **автоматическую регулировку усиления** —
     это уже делает echofix, двойная обработка портит голос.

Всё: значок в трее становится зелёным, и Discord получает очищенный голос.

## Как пользоваться

### Трей и окно

| Значок в трее | Что значит |
| --- | --- |
| серый | запуск |
| зелёный | работает |
| красный | сбой — перезапуск через 5 с, причина в журнале |

- **Щелчок** по значку открывает окно; **правый щелчок** → «Открыть» / «Выход».
- Крестик окна только прячет его — обработка продолжается. Повторный запуск echofix просто открывает окно.
- Кнопки внизу окна: `справка`, `файл` (открыть `settings.toml` в Блокноте), `в трей`, `выключить`.

### Переключатели обработки

Щёлкни строку в окне или поправь `settings.toml` рядом с `echofix.exe` (создаётся при первом запуске) —
изменения применятся через секунду.

| Ключ | В окне | Что делает |
| --- | --- | --- |
| `echo_cancel` | Подавление эха | убирает эхо колонок из микрофона |
| `denoise` | Шумоподавление | нейросетевое шумоподавление (DeepFilterNet3) |
| `gate` | Тишина в паузах | тишина между фразами: без щелчков клавиш и дыхания |
| `level` | Выравнивание громкости | автоматически выравнивает громкость голоса |
| `eq` | Эквалайзер | убирает гул и «бубнение», добавляет разборчивость |
| `compressor` | Компрессор | ровная громкость тихих и громких слогов |
| `limiter` | Лимитер | защита от перегруза и хрипа на громких звуках |

### Индикаторы и строка статуса

В окне — живые индикаторы; раз в 5 секунд те же цифры пишутся в `echofix.log` рядом с exe:

- `микрофон` / `колонки` / `в Discord` — громкость микрофона, колонок и обработанного голоса, дБ
  (−90 и ниже — тишина);
- `усиление голоса` — насколько выравниватель поднимает твой голос;
- `сбои A/B/C` — потери на входе / сброс запоздавшего звука / пустоты на выходе. **Норма — `0/0/0`.**

### Автозапуск

Нажми <kbd>Win</kbd>+<kbd>R</kbd>, введи `shell:startup` и создай там ярлык на `echofix.exe` с параметром
`--hidden` — echofix будет стартовать вместе с Windows сразу в трей.

### Параметры командной строки

| Параметр | Что делает |
| --- | --- |
| `--hidden` | запуск в трей, без окна |
| `--mic "ИМЯ"` | взять другой микрофон (часть названия) |
| `--speakers "ИМЯ"` | колонки, чьё эхо убирать (по умолчанию — вывод Windows) |
| `--out "ИМЯ"` | куда отдавать голос (по умолчанию `CABLE Input`) |
| `--delay-ms 50` | подсказка задержки эха, если эхо всё же пролезает |

По умолчанию echofix берёт микрофон Windows по умолчанию (виртуальные кабели пропускает) и вывод по умолчанию.

## Если что-то не так

<details>
<summary><b><code>«…» работает на 44100 Гц, нужно 48000</code></b></summary>

Панель управления → Звук → устройство → Свойства → Дополнительно → формат 48000 Гц. Это нужно для микрофона,
колонок и кабеля.
</details>

<details>
<summary><b><code>Вывод Windows по умолчанию — «CABLE Input …», а не колонки</code></b></summary>

Выводом по умолчанию стал VB-CABLE. Верни колонки в параметрах звука или запусти скрипт из репозитория:

```powershell
powershell -ExecutionPolicy Bypass -File .\set-audio-defaults.ps1
```

Он делает колонки («Динамики») выводом по умолчанию, а `CABLE Output` — вводом. Если колонки называются иначе —
добавь `-Playback "часть названия"`.
</details>

<details>
<summary><b>Эхо всё равно немного пролезает</b></summary>

Попробуй подсказку задержки, например `echofix.exe --delay-ms 80` (по умолчанию 50), и проверь, что
`--speakers` указывает на устройство, которое ты действительно слушаешь.
</details>

<details>
<summary><b>Discord ничего не слышит</b></summary>

Проверь, что значок в трее зелёный, в Discord устройство ввода — `CABLE Output (VB-Audio Virtual Cable)`,
а индикатор `в discord` двигается, когда ты говоришь. Причина сбоя — в журнале окна и в `echofix.log`.
</details>

<details>
<summary><b>Звук рвётся во время игры</b></summary>

Посмотри `сбои A/B/C` и `пауза микрофона до N мс` (самая долгая пауза микрофона) в `echofix.log` и
[создай issue](https://github.com/frozenb079/discord-echo-fix/issues) с этим куском журнала.
</details>

## Сборка из исходников

Нужен Python 3.14 под Windows.

```bat
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
start.bat
```

`start.bat` запускает программу в трее (`tray.py`) без консоли. У движка есть и консольный режим:

```bat
.venv\Scripts\python.exe echofix.py help       :: полная справка
.venv\Scripts\python.exe echofix.py --list     :: список звуковых устройств
.venv\Scripts\python.exe echofix.py --test 20  :: записать 20 с в recordings\ (raw, clean, ref) без вывода в кабель
```

Сборка `echofix.exe` (результат — папка `dist\echofix`, переносить целиком):

```bat
.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.venv\Scripts\python.exe -m PyInstaller echofix.spec --noconfirm
```

<details>
<summary><b>Устройство проекта</b></summary>

| Путь | Назначение |
| --- | --- |
| `echofix.py` | звуковой движок, выбор устройств, консольный режим |
| `voice.py` | студийная цепочка: DeepFilterNet3, гейт, громкость, EQ, компрессор, лимитер |
| `settings.py` | переключатели в `settings.toml`, перечитываются на лету |
| `tray.py` | значок в трее и окно |
| `art.py`, `art/ears.json` | ASCII-графика: заголовок и уши (генератор — `tools/make_ears.py`) |
| `models/dfn3_streaming.onnx` | модель шумоподавления |
| `echofix.spec` | сборка PyInstaller |
| `set-audio-defaults.ps1` | вернуть звуковые устройства Windows по умолчанию после установки VB-CABLE |
| `tools/` | вспомогательные скрипты: генератор ушей, подбор запаса звука, скриншоты для README |
</details>

## Чужие материалы

- `models/dfn3_streaming.onnx` — DeepFilterNet3 в ONNX из
  [kimtos-labs/denoiser-dfn3](https://huggingface.co/kimtos-labs/denoiser-dfn3), Apache-2.0
  ([`models/LICENSE`](models/LICENSE)); исходная модель — [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet).
- `art/ears.json` — из фото
  [«Closeup of a human ear»](https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg),
  общественное достояние.
- Библиотеки ([`requirements.txt`](requirements.txt)):
  [livekit](https://github.com/livekit/python-sdks) (обработка звука WebRTC, Apache-2.0),
  [pedalboard](https://github.com/spotify/pedalboard) (GPL-3.0),
  [onnxruntime](https://github.com/microsoft/onnxruntime) (MIT),
  [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) (Apache-2.0),
  [pystray](https://github.com/moses-palmer/pystray) (LGPL-3.0),
  [NumPy](https://numpy.org) (BSD-3-Clause),
  [Pillow](https://python-pillow.org) (MIT-CMU).

## Лицензия

© 2026 frozenb079. [GNU GPL v3.0](LICENSE): можно использовать, менять и раздавать, в том числе собранный exe,
при условии что исходники изменённой версии открыты под той же лицензией.
