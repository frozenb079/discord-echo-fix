# PyInstaller: dist\echofix\echofix.exe — фон, трей и окно (tray.py) без консоли. Папку dist\echofix переносить целиком.
# Сборка (запущенный echofix.exe закрыть — файл занят):
#   .venv\Scripts\python.exe -m PyInstaller echofix.spec --noconfirm
# settings.toml и журнал лежат рядом с exe (settings.APP_DIR) и переживают пересборку; первый раз settings.toml
# берётся из папки проекта.
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

ROOT = Path(SPECPATH)
DIST = Path(DISTPATH) / "echofix"
USER_FILES = ("settings.toml", "echofix.log", "echofix.log.1")
kept = {n: (DIST / n).read_bytes() for n in USER_FILES if (DIST / n).exists()}  # --noconfirm стирает dist\echofix

sys.path.insert(0, str(ROOT))
import tray  # noqa: E402 — иконка exe та же, что в трее

ico = Path(workpath) / "echofix.ico"
ico.parent.mkdir(parents=True, exist_ok=True)
tray.icon_image(tray.ICON["ok"], 256).save(ico, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])

a = Analysis(
    ["tray.py"],
    pathex=[str(ROOT)],
    datas=[("models/dfn3_streaming.onnx", "models"), ("models/LICENSE", "models"), ("art/ears.json", "art")],
    binaries=collect_dynamic_libs("livekit"),  # livekit_ffi.dll ищется через importlib.resources внутри пакета
    hiddenimports=["livekit.rtc.resources"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="echofix", console=False, icon=str(ico), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="echofix", upx=False)

for name in ("LICENSE", "README.md", "README.ru.md"):  # GPL-3.0: лицензия и описание рядом с программой
    shutil.copy2(ROOT / name, DIST / name)
for name, data in kept.items():
    (DIST / name).write_bytes(data)
if "settings.toml" not in kept and (ROOT / "settings.toml").exists():
    shutil.copy2(ROOT / "settings.toml", DIST / "settings.toml")
