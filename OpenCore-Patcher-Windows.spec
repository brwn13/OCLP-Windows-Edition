# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

a = Analysis(
    ['OpenCore-Patcher-Windows.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('payloads', 'payloads'),
        ('opencore_legacy_patcher/wx_gui/credits.html', 'opencore_legacy_patcher/wx_gui'),
    ] + collect_data_files('tzdata'),
    hiddenimports=['PIL._tkinter_finder', 'tzdata'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['objc', 'Cocoa', 'Foundation', 'AppKit', 'CoreFoundation', 'applescript', 'py_sip_xnu'],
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
    name='OCLP-Windows-Edition',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='payloads/Icon/AppIcons/OC-Patcher.ico',
    uac_admin=True,
)
