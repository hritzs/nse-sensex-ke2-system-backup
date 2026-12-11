"""Prepare the minimal public resources for KE2Feed.exe."""
from datetime import datetime, timezone
import hashlib
import json
import os
import sys
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
ASSETS=ROOT/"standalone/ke2_assets"

def main():
    ASSETS.mkdir(parents=True,exist_ok=True)
    common=ROOT/"standalone/assets"
    for name in ("ke2_control.html","app_window.js","windows.manifest"):
        shutil.copy2(common/name,ASSETS/name)
    settings=json.loads((common/"settings.default.json").read_text())
    settings["ports"]["control"]=18301
    settings["ports"]["compat"]=9002
    from standalone.inputs_refresh import default_feed_sources
    settings["input_sources"]=default_feed_sources()
    settings["bod_sources_initialized"]=True
    (ASSETS/"settings.default.json").write_text(json.dumps(settings,indent=2))
    seed=ASSETS/"seed"
    active=ROOT/"data/bod/active.json"
    snapshot=None
    if active.exists():
        snapshot=ROOT/"data/bod/snapshots"/Path(json.loads(active.read_text())["snapshot"]).name
    rows=[]
    for name in ("shared/GreekTokens.csv","shared/BSEIndexTokens.csv",
                 "shared/cm_bhavcopy/current.csv","shared/bod_bhavcopy/nse-fo/current.csv",
                 "shared/bod_bhavcopy/bse-fo/current.csv"):
        source=ROOT/name
        if snapshot and (snapshot/name).is_file():source=snapshot/name
        override=os.environ.get("KE2_SEED_ROOT")
        if override and (Path(override)/name).is_file():source=Path(override)/name
        if not source.is_file():raise FileNotFoundError(source)
        target=seed/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
        rows.append({"path":name,"bytes":source.stat().st_size,
                     "sha256":hashlib.sha256(source.read_bytes()).hexdigest()})
    native=ASSETS/"native";native.mkdir(exist_ok=True)
    for name in ("ke2_feed.dll","indicative_close.exe"):
        shutil.copy2(common/"native"/name,native/name)
    manifest={"built_at":datetime.now(timezone.utc).isoformat(),"files":rows,
              "profile":"feed","excluded":"No models, LUTs, calendars, portfolios or history databases."}
    (ASSETS/"seed_manifest.json").write_text(json.dumps(manifest,indent=2))
    print(json.dumps({"seed_files":len(rows),"resources":str(ASSETS)}))

if __name__=="__main__":main()
