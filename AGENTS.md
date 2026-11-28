# echofix — правила проекта

Windows-программа (Python 3.14, `.venv`), разработка из WSL: запуск `./.venv/Scripts/python.exe`, для вывода
по-русски — `PYTHONIOENCODING=utf-8 WSLENV=PYTHONIOENCODING`. Задачи и статус — `ROADMAP.md`.
Публичный репозиторий github.com/frozenb079/discord-echo-fix (`main`): записи голоса, журналы и `settings.toml`
не коммитить (`.gitignore`).
Живой экземпляр — `dist\echofix\echofix.exe` (автозагрузка `--hidden`), обслуживает Discord владельца: перезапуск —
разрыв звука на несколько секунд. Рядом с exe — его `settings.toml` и `echofix.log` (`settings.APP_DIR`).
Пересборка (pyinstaller 6.22.3), exe может работать: `.venv\Scripts\python.exe -m PyInstaller echofix.spec --noconfirm
--distpath build\dist --workpath build\work` → остановить echofix.exe → заменить `echofix.exe` и `_internal` в `dist\echofix`
из `build\dist\echofix` → запустить `echofix.exe --hidden` → удалить `build\`. Разрыв звука ~8 с.
Релиз: тег `vX.Y.Z` → сборка из чистого worktree на теге (`.worktrees/`, без `settings.toml` и журналов) →
zip `echofix-X.Y.Z-windows-x64.zip` → GitHub Release. Лицензия GPL-3.0: исходники тега = исходники exe.

Файлы: `echofix.py` — движок и консоль; `voice.py` — студийная цепочка; `settings.py` — переключатели;
`tray.py` — фон, трей, окно; `art.py` + `art/ears.json` — ASCII-графика (генератор `tools/make_ears.py`);
`models/dfn3_streaming.onnx` — шумодав (sha256 в `requirements.txt`); `echofix.spec` — сборка exe;
`start.bat` — запуск из исходников; `tools/cushion_check.py` — подбор запаса звука по ритму микрофона.
README двуязычный: `README.md` (англ.) и `README.ru.md` — правка одного требует той же правки другого; логотип и скриншоты —
`docs/media/` (`logo.svg` вручную, остальное — `tools/readme_media.py`, пересоздавать после изменений окна).

## Частые ошибки

- Нельзя `ctypes.windll.kernel32.GetCurrentProcess()` без `restype` — дескриптор режется до int, Set*Priority молча
  не работает → `echofix._kernel32()` с типами → проверка: `GetPriorityClass` = 0x80, в диспетчере «Высокий».
- Нельзя перекрашивать/перерисовывать тысячи тегов Tk Text (3,7 с на перекраску ушей) и вызывать `configure()`
  у Text в цикле (пересчёт всех строк) → картинки (PIL+numpy) и `paint()` по изменённым строкам → замер `render+update`.
- Нельзя судить о сбоях звука без замеров → смотреть журнал (запас, пауза микрофона, сбои) и `diag`-замеры по ступеням;
  под нагрузкой (игры) поток обработки нужен в MMCSS «Pro Audio».
- Нельзя тестировать с живым экземпляром параллельно на тех же устройствах в режиме с выводом в кабель —
  двойной звук в Discord; `--test` (без кабеля) можно.
- Окно ищется по классу TkTopLevel и заголовку «echofix» через EnumWindows: FindWindow находит чужие окна с тем же именем.
- Нельзя закрывать правку запаса/буфера по живому замеру без худших пауз (4 мин без пауз > 36 мс «прошли», а паузы
  41–51 мс рвали звук) → `tools/cushion_check.py record` + `sim` с паузами из журнала → проверка: пустот 0 во всех
  прогонах, затем в журнале «сбои 0/0/0» при «паузе микрофона до» ≥ 41 мс.
- Нельзя считать правку `.py` применённой: живой exe несёт свою копию кода → пересобрать `echofix.spec` и
  перезапустить exe → проверка: строка «запуск фонового режима» в `dist\echofix\echofix.log` позже правки.
