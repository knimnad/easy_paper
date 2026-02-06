# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for Easy Paper.

Build with:
    pyinstaller easy_paper.spec

The resulting .exe will be in dist/EasyPaper/
"""

import sys
from pathlib import Path

block_cipher = None
app_path = Path(SPECPATH)

a = Analysis(
    [str(app_path / 'main.py')],
    pathex=[str(app_path)],
    binaries=[],
    datas=[
        (str(app_path / 'assets'), 'assets'),
    ],
    hiddenimports=[
        'google.generativeai',
        'google.ai.generativelanguage',
        'PIL',
        'numpy',
        'docx',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib', 'scipy', 'pandas', 'tkinter',
        'pytest', 'unittest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='EasyPaper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # No console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='EasyPaper',
)
