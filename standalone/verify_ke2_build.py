"""Verify the dedicated KE2 archive includes feed services and no models."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader
import pefile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=Path,default=ROOT/"dist/ke2-only/KE2Feed.exe")
    parser.add_argument("--output",type=Path,default=ROOT/"dist/ke2-only/ARCHIVE_VERIFICATION.json")
    args=parser.parse_args()
    archive=CArchiveReader(str(args.exe))
    names={name.replace(chr(92),"/"):name for name in archive.toc}
    pyz=archive.open_embedded_archive(next(name for name in archive.toc if name.endswith(".pyz")))
    required={"standalone.launcher","standalone.browser_window","standalone.window_lifetime","standalone.worker","standalone.feed_runtime",
              "standalone.supervisor","standalone.inputs_refresh","standalone.discovery","standalone.status_file","standalone.final_ltp","ke2_feed_server",
              "ke2_test_api","uvicorn","webview"}
    if required-set(pyz.toc):raise ValueError("Missing feed modules: "+str(required-set(pyz.toc)))
    excluded={"gamma_weekly_engine","gamma_weekly_server","standalone.gamma_source",
              "numpy","pandas","scipy","openpyxl","numba","llvmlite"}
    found={name for name in pyz.toc if any(name==prefix or name.startswith(prefix+".") for prefix in excluded)}
    if found:raise ValueError("Unexpected model dependencies: "+str(found))
    if any(any(fragment in name.lower() for fragment in
           ("gammashort_backtest","/gamma_inputs/","/live_lut/","/whitegamma/","numpy.libs","pandas.libs"))
           for name in names):
        raise ValueError("Unexpected model or portfolio resources")
    def resource(name):
        key="standalone_assets/"+name
        if key in names:return archive.extract(names[key])
        external=args.exe.parent/"_internal"/"standalone_assets"/name
        if external.is_file():return external.read_bytes()
        raise ValueError("Missing resource "+name)
    for name in ("ke2_feed.dll","indicative_close.exe"):
        if resource("native/"+name)!=(ROOT/"standalone/ke2_assets/native"/name).read_bytes():
            raise ValueError("Incorrect native resource "+name)
    dashboard=resource("ke2_control.html").decode("utf-8")
    if "Simulation" in dashboard or "view('gamma')" in dashboard:
        raise ValueError("Simulation is present in KE2 dashboard")
    resource_root=args.exe.parent/"_internal"/"standalone_assets"
    if resource_root.is_dir():
        for path in resource_root.rglob("*"):
            relative=path.relative_to(resource_root).as_posix().lower()
            if any(fragment in relative for fragment in (
                    "gammashort_backtest","gamma_inputs/","live_lut/","whitegamma/")):
                raise ValueError("Unexpected model or portfolio resource: "+relative)
    window_script=resource("app_window.js").decode("utf-8")
    if "/api/window" not in window_script or "pagehide" not in window_script:
        raise ValueError("Missing app-window shutdown hook")
    if '<script src="/app-window.js"></script>' not in dashboard:
        raise ValueError("Dashboard is missing its window ownership hook")
    defaults=json.loads(resource("settings.default.json"))
    if defaults.get("ports",{}).get("compat")!=9002:
        raise ValueError("Missing normal KE2 LAN compatibility port")
    if defaults.get("auto_discover") is not True or defaults.get("discovery_port")!=19006:
        raise ValueError("Automatic LAN backup discovery is not enabled")
    from standalone.inputs_refresh import FEED_INPUTS
    if set(defaults.get("input_sources",{}))!=FEED_INPUTS or not defaults.get("bod_sources_initialized"):
        raise ValueError("Daily BOD input sources are not configured for all five feed files")
    manifest=json.loads(resource("seed_manifest.json"))
    for item in manifest["files"]:
        actual=hashlib.sha256(resource("seed/"+item["path"])).hexdigest()
        if actual!=item["sha256"]:raise ValueError("Incorrect reference resource "+item["path"])
    if pefile.PE(str(args.exe),fast_load=True).FILE_HEADER.Machine!=0x8664:
        raise ValueError("Not Windows x64")
    receipt={"archive_verified":True,"profile":"feed","owned_services":["feed","tester","indicative"],
             "simulation_modules_absent":True,"numerical_dependencies_absent":True,
             "reference_files_verified":len(manifest["files"]),
             "exe_sha256":hashlib.sha256(args.exe.read_bytes()).hexdigest(),
             "exe_bytes":args.exe.stat().st_size,"windows_runtime_verified":False}
    args.output.write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt,indent=2))

if __name__=="__main__":main()
