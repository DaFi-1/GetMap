# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

pw_datas, pw_binaries, pw_hiddenimports = collect_all("playwright")

a = Analysis(
    ["../main.py"],
    pathex=[".."],
    binaries=pw_binaries,
    datas=[
        ("../templates", "templates"),
        ("../static", "static"),
    ] + pw_datas,
    hiddenimports=pw_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "pytest_cov", "coverage"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GetMap",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="GetMap",
)
