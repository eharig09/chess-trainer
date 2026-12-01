# PyInstaller spec for Chess Lab.exe. Build with packaging\build.ps1 (it builds the web UI first).
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "web" / "dist"), "web/dist"),                         # the built React app
    (str(ROOT / "data" / "ref" / "openings"), "data/ref/openings"),   # opening names (CC0)
    (str(ROOT / "analysis" / "tutorials.json"), "analysis"),
    (str(ROOT / "packaging" / "chess_lab.ico"), "packaging"),         # window icon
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

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Chess Lab",
    icon=str(ROOT / "packaging" / "chess_lab.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Chess Lab", upx=False)
