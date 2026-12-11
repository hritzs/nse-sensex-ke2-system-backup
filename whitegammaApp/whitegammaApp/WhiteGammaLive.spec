# -*- mode: python ; coding: utf-8 -*-
# Build with build_desktop.bat (clean venv + this spec) -> dist\WhiteGammaLive.exe
# The app only needs the standard library + fastapi / uvicorn / websockets / pywebview.
import glob, os, sys

# Anaconda keeps the C libraries behind _ssl, _ctypes, _lzma, _bz2, _decimal and pyexpat in
# <base>\Library\bin, which a venv made from it does not search. Put that folder on PATH for the
# dependency scan and add the libraries explicitly, else the EXE fails with
# "DLL load failed while importing _ssl".
_extra = []
_lib = os.path.join(sys.base_prefix, 'Library', 'bin')
if os.path.isdir(_lib):
    os.environ['PATH'] = _lib + os.pathsep + os.environ.get('PATH', '')
    for _pat in ('libssl-*.dll', 'libcrypto-*.dll', 'ffi*.dll', 'libffi*.dll', 'liblzma*.dll',
                 'libbz2*.dll', 'libmpdec*.dll', 'libexpat*.dll', 'zlib*.dll'):
        _extra += [(p, '.') for p in glob.glob(os.path.join(_lib, _pat))]
    print('WhiteGammaLive.spec: adding from', _lib, [os.path.basename(p) for p, _ in _extra])

a = Analysis(
    ['desktop_app.py'],
    pathex=[],
    binaries=_extra,
    datas=[('static', 'static'), ('config.json', '.'), ('config.demo.json', '.')],
    hiddenimports=['span', 'box', 'black', 'synthetic', 'inputs', 'feed_client', 'engine',
                   'uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto', 'uvicorn.protocols',
                   'uvicorn.protocols.http', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets',
                   'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan', 'uvicorn.lifespan.on',
                   'webview.platforms.edgechromium', 'webview.platforms.winforms'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # keep heavy packages out if the build Python happens to have them (e.g. Anaconda)
    excludes=['numpy', 'pandas', 'scipy', 'matplotlib', 'IPython', 'ipykernel', 'jupyter_client', 'zmq',
              'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'qtpy', 'tkinter', 'lxml', 'PIL', 'tables', 'notebook'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='WhiteGammaLive',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
