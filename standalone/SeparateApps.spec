# Build on Windows using standalone/build_windows.ps1.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_all
root=Path(SPECPATH).parent
assets=root/"standalone/assets"
app=root/"whitegammaApp/whitegammaApp"
webdata,webbins,webhidden=collect_all("webview")
hidden=["standalone.launcher","standalone.profiles","standalone.gamma_source","standalone.worker","standalone.feed_runtime","standalone.supervisor",
        "standalone.inputs_refresh","standalone.diagnostics","standalone.failover","standalone.logging_utils","standalone.owned_job",
        "ke2_feed_server","ke2_test_api","gamma_weekly_server","gamma_weekly_engine",
        "sdk.examples.feed_client","server","engine","feed_client","inputs","black","synthetic","box","span",
        "numpy","numpy.polynomial.polynomial","pandas","openpyxl","tzdata"]
hidden+=collect_submodules("uvicorn")+webhidden
a=Analysis([str(root/"standalone/launcher.py")],pathex=[str(root),str(app)],
    binaries=webbins,datas=[(str(assets),"standalone_assets")]+webdata,
    hiddenimports=hidden,hookspath=[],hooksconfig={},runtime_hooks=[],
    excludes=["numba","llvmlite","matplotlib","IPython","pytest","tkinter"],noarchive=False)
# Fingerprints read these exact sources beside the frozen modules.
a.datas += [(name, str(root/name), "DATA") for name in
            ("gamma_weekly_engine.py", "gamma_weekly_server.py")]
pyz=PYZ(a.pure)
for product,entry in (("KE2Feed","ke2_feed"),("WhiteGamma","whitegamma"),("GammaSimulator","gamma_simulator")):
    scripts=list(a.scripts)
    scripts[-1]=(product,str(root/"standalone/entries"/(entry+".py")),"PYSOURCE")
    EXE(pyz,scripts,a.binaries,a.datas,[],name=product,
        debug=False,bootloader_ignore_signals=False,strip=False,upx=False,
        console=False,disable_windowed_traceback=False,
        manifest=str(assets/"windows.manifest"),uac_admin=False)
