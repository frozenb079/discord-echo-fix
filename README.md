# echofix — чистый голос для Discord

Программа для Windows: убирает из микрофона эхо колонок и шум и отдаёт в Discord «студийный» голос.

Микрофон веб-камеры + звук колонок (эталон) → WebRTC AEC3 (подавление эха) → DeepFilterNet3 (шумодав) →
тишина в паузах, выравнивание громкости, эквалайзер, компрессор, лимитер → виртуальный кабель VB-CABLE →
в Discord выбрать микрофоном «CABLE Output». Работает в фоне со значком в трее; окно — ASCII-интерфейс
с ушами, которые иногда машут.

## Что нужно

- Windows 10/11, [VB-CABLE](https://vb-audio.com/Cable/); микрофон и колонки на 48 кГц.
- `set-audio-defaults.ps1` — вернуть колонки выводом по умолчанию после установки VB-CABLE.

## Запуск

Из исходников (Python 3.14):

```bat
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
start.bat
```

Сборка `echofix.exe` (папка `dist\echofix`, переносить целиком):

```bat
.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.venv\Scripts\python.exe -m PyInstaller echofix.spec --noconfirm
```

Автозапуск — ярлык на `echofix.exe --hidden` в папке «Автозагрузка» (`shell:startup`). Переключатели обработки —
галочки в окне или `settings.toml` рядом с программой (создаётся сам). Журнал — `echofix.log` там же.
Консоль и справка: `.venv\Scripts\python.exe echofix.py help`.

## Чужие материалы

- `models/dfn3_streaming.onnx` — DeepFilterNet3 в ONNX, [kimtos-labs/denoiser-dfn3](https://huggingface.co/kimtos-labs/denoiser-dfn3),
  лицензия Apache-2.0 (`models/LICENSE`); исходная модель — [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet).
- `art/ears.json` — из фото [«Closeup of a human ear»](https://commons.wikimedia.org/wiki/File:Closeup_of_a_human_ear.jpg),
  общественное достояние (генератор `tools/make_ears.py`).
- Библиотеки — `requirements.txt`; среди них pedalboard (GPL-3.0) — учитывать при раздаче собранного exe.
