from pathlib import Path
from importlib.metadata import PackageNotFoundError, distribution
import json
import sys
import subprocess

root = Path(SPECPATH)
languages = json.loads((root / "translations/languages.json").read_text("utf-8"))
catalogues = [root / f"build/translations/deskpet_{code}.qm" for code in languages if code != "en"]
inputs = [root / "tools/translations.py", root / "app_metadata.py", root / "localization.py",
          root / "translations/languages.json", *(root / "translations").glob("*.tsv")]
outputs = catalogues + [root / "build/Kantan Deskpet.version", root / "build/deskpet.version",
                        root / "build/version.iss", root / "build/translations/languages.json"]
rebuild = not all(path.exists() for path in outputs) or (
    max(path.stat().st_mtime_ns for path in inputs) > min(path.stat().st_mtime_ns for path in outputs))
subprocess.run([sys.executable, str(root / "tools/translations.py"), *(["--build"] if rebuild else [])], check=True)
notices = []
for package in ("Pillow", "PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6",
                "comtypes", "PyInstaller", "numpy"):
    try:
        wheel = distribution(package)
    except PackageNotFoundError:
        continue
    for entry in wheel.files or ():
        prefix, separator, relative = entry.as_posix().partition(".dist-info/licenses/")
        if separator:
            notices.append((str(wheel.locate_file(entry)),
                            str(Path("notices") / package / Path(relative).parent)))
python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    notices.append((str(python_license), "notices/Python"))

analysis = Analysis(
    [str(root / "deskpet.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "dialogue.json"), "."),
        (str(root / "icons" / "Deskpet.ico"), "icons"),
        (str(root / "paint" / "painter-core.js"), "paint"),
        (str(root / "icons" / "lucide"), "icons/lucide"),
        (str(root / "icons" / "controls"), "icons/controls"),
        (str(root / "icons" / "states"), "icons/states"),
        *((str(path), "translations") for path in catalogues),
        (str(root / "translations/languages.json"), "translations"),
    ] + notices,
    hiddenimports=["comtypes.client"],
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [],
    exclude_binaries=True,
    name="Kantan Deskpet",
    console=False,
    version=str(root / "build/Kantan Deskpet.version"),
    icon=str(root / "icons" / "Deskpet.ico"),
    upx=False,
)
console = EXE(
    pyz, analysis.scripts, [],
    exclude_binaries=True,
    name="deskpet",
    console=True,
    version=str(root / "build/deskpet.version"),
    icon=str(root / "icons" / "Deskpet.ico"),
    upx=False,
)
app = COLLECT(
    exe, console, analysis.binaries, analysis.datas,
    name="Kantan Deskpet",
    upx=False,
)
