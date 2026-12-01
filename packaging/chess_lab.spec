# PyInstaller spec for Chess Lab.exe: one self-contained file that runs from anywhere (Desktop, USB stick...).
# Build with packaging\build.ps1 (it builds the web UI first).
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

# The project folder this exe was built from: where it finds my data (database, Stockfish, .env) wherever the exe
# is copied. See analysis/common.py.
HOME_TXT = ROOT / "build" / "home.txt"
HOME_TXT.parent.mkdir(exist_ok=True)
HOME_TXT.write_text(str(ROOT), encoding="utf-8")

datas = [
    (str(ROOT / "web" / "dist"), "web/dist"),                         # the built React app
    (str(ROOT / "data" / "ref" / "openings"), "data/ref/openings"),   # opening names (CC0)
    (str(ROOT / "analysis" / "tutorials.json"), "analysis"),
    (str(ROOT / "packaging" / "chess_lab.ico"), "packaging"),         # window icon
    (str(HOME_TXT), "."),
]

# Routers and helpers are partly imported inside functions; uvicorn picks its loop/protocol modules at run time.
hiddenimports = collect_submodules("analysis") + collect_submodules("server") + collect_submodules("uvicorn")

a = Analysis(
    [str(ROOT / "chess_lab.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "playwright", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

# One file: everything (Python, libraries, web UI) is inside the exe and unpacked to a temp folder at launch.
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Chess Lab",
    icon=str(ROOT / "packaging" / "chess_lab.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
    console=False,
    upx=False,
    runtime_tmpdir=None,
)
