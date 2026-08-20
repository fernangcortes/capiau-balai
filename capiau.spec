# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [
    ("assets", "assets"),
    ("web/static", "web/static"),
]
binaries = []
hiddenimports = collect_submodules("uvicorn")

for pkg in ("sqlite_vec", "onnxruntime", "fastembed", "tokenizers"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["capiau.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyQt5", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CapIAuBalai",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CapIAuBalai")
