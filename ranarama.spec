# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs

block_cipher = None

pygame_binaries = collect_dynamic_libs("pygame")

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=pygame_binaries,
    datas=[
        ("data/spells.json", "data"),
        ("data/enemies.json", "data"),
        ("data/levels.json", "data"),
    ],
    hiddenimports=[
        "numpy",
        "pygame",
        "pygame._sdl2",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ranarama-remake",
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
