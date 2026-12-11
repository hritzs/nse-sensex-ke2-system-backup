# Dedicated KE2 application: no portfolio or simulator runtime.
from pathlib import Path
import os
from PyInstaller.utils.hooks import collect_submodules, collect_all
root=Path(SPECPATH).parent
assets=root/"standalone/ke2_assets"
webdata,webbins,webhidden=collect_all("webview")
hidden=["standalone.launcher","standalone.profiles","standalone.worker",
        "standalone.feed_runtime","standalone.supervisor","standalone.inputs_refresh",
        "standalone.diagnostics","standalone.failover","standalone.logging_utils",
        "standalone.owned_job","ke2_feed_server","ke2_test_api",
        "sdk.examples.feed_client","tzdata"]
a=Analysis([str(root/"standalone/entries/ke2_feed.py")],pathex=[str(root)],
    binaries=webbins,datas=[(str(assets),"standalone_assets")]+webdata,
    hiddenimports=hidden+collect_submodules("uvicorn")+webhidden,
    hookspath=[],hooksconfig={},runtime_hooks=[],
    excludes=["gamma_weekly_engine","gamma_weekly_server","standalone.gamma_source",
              "numpy","pandas","scipy","openpyxl","numba","llvmlite","matplotlib",
              "IPython","pytest","tkinter"],noarchive=False)
pyz=PYZ(a.pure)
options=dict(name="KE2Feed",debug=False,bootloader_ignore_signals=False,
             strip=False,upx=False,console=False,disable_windowed_traceback=False,
             manifest=str(assets/"windows.manifest"),uac_admin=False)
layout=os.environ.get("KE2_BUILD_LAYOUT","onefile")
if layout=="onedir":
    # A release directory permits signatures on every shipped PE dependency.
    exe=EXE(pyz,a.scripts,[],exclude_binaries=True,**options)
    COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name="KE2Feed")
elif layout=="onefile":
    EXE(pyz,a.scripts,a.binaries,a.datas,[],**options)
else:
    raise ValueError("Unsupported KE2_BUILD_LAYOUT: "+layout)
