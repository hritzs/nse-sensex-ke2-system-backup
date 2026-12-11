"""Validated daily BOD snapshots with retained fallback inputs."""
from datetime import datetime, timezone, timedelta
import hashlib
import csv
import ntpath
import os
import re
import json
from pathlib import Path
import shutil
import sqlite3
import uuid
from ke2_feed_server import Master

IST=timezone(timedelta(hours=5,minutes=30))
ALLOWED={"shared/GreekTokens.csv","shared/BSEIndexTokens.csv","shared/cm_bhavcopy/current.csv",
 "shared/bod_bhavcopy/nse-fo/current.csv","shared/bod_bhavcopy/bse-fo/current.csv",
 "data/gamma_inputs/GammaShortDailydata.csv","data/gamma_inputs/EventDates.xlsx"}
ALLOWED.update("live_lut/final_r46V2/"+n for n in
 ("LUT_0916.csv","LUT_0917.csv","LUT_0918.csv","LUT_0919.csv","LUT_0920_Onwards.csv"))

FEED_INPUTS={name for name in ALLOWED if name.startswith("shared/")}

BHAV_INPUTS={
 "shared/bod_bhavcopy/nse-fo/current.csv":("NSEfobhav","NSEfo"),
 "shared/bod_bhavcopy/bse-fo/current.csv":("BSEfobhav","BSEfo"),
 "shared/cm_bhavcopy/current.csv":("NSEcmbhav","NSEcm")}

def default_feed_sources():
    share=os.environ.get("KE2_INPUT_SHARE",r"\\172.16.1.85\Shared")
    sources={"shared/"+name:ntpath.join(share,name)
        for name in ("GreekTokens.csv","BSEIndexTokens.csv")}
    sources.update({key:ntpath.join(share,"Hardik","Bhavcopy",folder)
        for key,(folder,prefix) in BHAV_INPUTS.items()})
    return sources

def atomic_json(path,value):
    from standalone.status_file import StatusWriter
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    StatusWriter(path).write(value)

def _resolve_sources(sources,stamp):
    resolved={};details={};warnings=[]
    for relative,value in sources.items():
        if relative not in ALLOWED:raise ValueError("Unsupported reference target "+relative)
        path=Path(value);trade_date=None
        if relative in BHAV_INPUTS and path.is_dir():
            prefix=BHAV_INPUTS[relative][1]
            pattern=re.compile("^"+prefix+r"(\d{2}[A-Za-z]{3}\d{4})bhav\.csv$",re.I)
            candidates=[]
            for item in path.iterdir():
                match=pattern.fullmatch(item.name)
                if not match or not item.is_file():continue
                try:day=datetime.strptime(match[1],"%d%b%Y").date()
                except ValueError:continue
                if day<stamp.date():candidates.append((day,item))
            if not candidates:raise FileNotFoundError("No previous available bhavcopy in "+str(path))
            selected,path=max(candidates,key=lambda row:row[0])
            trade_date=selected.isoformat()
        modified=datetime.fromtimestamp(path.stat().st_mtime,IST)
        if relative in ("shared/GreekTokens.csv","shared/BSEIndexTokens.csv") and modified.date()!=stamp.date():
            warnings.append(relative+" is dated "+modified.date().isoformat()+"; using latest available and checking again.")
        resolved[relative]=str(path)
        details[relative]={"configured_source":str(value),"source":str(path),
            "modified_at":modified.isoformat(),"trade_date":trade_date}
    if not sources:warnings.append("No authoritative input sources configured; using a dated bundled/previous snapshot.")
    return resolved,details,warnings

def resolve_sources(sources,stamp,fallback_root=None):
    resolved={};details={};warnings=[]
    for relative,value in sources.items():
        if relative not in ALLOWED:raise ValueError("Unsupported reference target "+relative)
        try:
            paths,meta,notes=_resolve_sources({relative:value},stamp)
            resolved.update(paths);details.update(meta);warnings.extend(notes)
        except OSError as exc:
            cached=Path(fallback_root)/relative if fallback_root else None
            if cached is None or not cached.is_file():raise
            resolved[relative]=str(cached)
            modified=datetime.fromtimestamp(cached.stat().st_mtime,IST)
            details[relative]={"configured_source":str(value),"source":str(cached),
                "modified_at":modified.isoformat(),"trade_date":None,
                "fallback":True,"error":str(exc)}
            warnings.append(relative+" unavailable; retaining previous validated input and retrying.")
    if not sources:warnings.append("No authoritative input sources configured; using a dated bundled/previous snapshot.")
    return resolved,details,warnings


def file_digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def source_signature(sources):
    result={}
    for key,value in sources.items():
        if key not in ALLOWED:raise ValueError("Unsupported reference target "+key)
        p=Path(value)
        stat=p.stat()
        result[key]=[str(p),stat.st_size,stat.st_mtime_ns]
    return result

def current(data_dir):
    p=Path(data_dir)/"bod/active.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

def day_activity(data_dir,day):
    db=Path(data_dir)/"data/gamma_weekly_simulation.db"
    if not db.exists():return False
    connection=sqlite3.connect(db,timeout=2)
    try:
        tables={r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("observations","now_requests"):
            if table in tables and connection.execute("SELECT 1 FROM "+table+" WHERE day=? LIMIT 1",(day,)).fetchone():
                return True
        if "lane_results" in tables:
            for row in connection.execute("SELECT payload FROM lane_results WHERE day=?",(day,)):
                state=json.loads(row[0]).get("status","")
                if state!="READY" and not state.startswith("WAITING"):return True
        return False
    finally:connection.close()

def release_empty_binding(data_dir,day):
    """Called before this app's only Gamma worker opens its private database."""
    db=Path(data_dir)/"data/gamma_weekly_simulation.db"
    if not db.exists() or day_activity(data_dir,day):return False
    connection=sqlite3.connect(db,timeout=5)
    try:
        with connection:
            connection.execute("DELETE FROM settings WHERE key=?",("model:"+day,))
            connection.execute("DELETE FROM lane_results WHERE day=?",(day,))
        return True
    finally:connection.close()

def file_hashes(root):
    result={}
    for relative in sorted(ALLOWED|{"GammaShort_Backtest_Final.py"}):
        path=Path(root)/relative
        if path.is_file():result[relative]=file_digest(path)
    return result

def prepare(data_dir,resources,sources,force=False,validate_model=True):
    data_dir=Path(data_dir);resources=Path(resources)
    old=current(data_dir)
    stamp=datetime.now(IST)
    day=stamp.date().isoformat()
    sources,source_details,warnings=resolve_sources(sources,stamp,
        Path(old["root"]) if old else resources/"seed")
    signature=source_signature(sources)
    diagnostics={"last_checked_at":stamp.isoformat(),"source_details":source_details,
        "warnings":warnings,"retry_pending":bool(sources) and bool(warnings),
        "using_fallback_inputs":any(v.get("fallback") for v in source_details.values()),
        "bhavcopy_trade_dates":{k:v["trade_date"]
            for k,v in source_details.items() if v["trade_date"]}}
    if old:
        for key,value in old.get("bhavcopy_trade_dates",{}).items():
            if source_details.get(key,{}).get("fallback"):
                diagnostics["bhavcopy_trade_dates"][key]=value
    seed=json.loads((resources/"seed_manifest.json").read_text(encoding="utf-8"))
    custom_history=bool(old and (old.get("reference_origin")=="configured_sources"
        or old.get("refresh_enabled") or old.get("source_signature")))
    seed_update=False
    if not validate_model and old and not sources and not custom_history:
        def built_at(value):
            parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        seed_update=built_at(seed["built_at"])>built_at(old.get("seed_built_at","0001-01-01"))
    if (old and not force and not seed_update and old["trade_date"]==day
            and old.get("source_signature")==signature):
        record={**old,**diagnostics}
        atomic_json(data_dir/"bod/active.json",record)
        return record,False
    base=resources/"seed" if not old or seed_update else Path(old["root"])
    target=data_dir/"bod/snapshots"/(stamp.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
    target.parent.mkdir(parents=True,exist_ok=True)
    try:
        shutil.copytree(base,target)
        frozen=[]
        locked=validate_model and (day_activity(data_dir,day) or (old and old["trade_date"]==day and stamp.strftime("%H:%M")>="09:15"))
        for relative,source in sources.items():
            # Preserve a day's calculation-reference identity on intraday reloads.
            if old and locked and relative.startswith(("data/gamma_inputs/","live_lut/")):
                frozen.append(relative)
                continue
            dst=target/relative
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,dst)
        if signature!=source_signature(sources):
            raise RuntimeError("Inputs changed during copy; retaining previous complete snapshot")
        for relative,source in sources.items():
            if relative in frozen:continue
            if file_digest(source)!=file_digest(target/relative):
                raise RuntimeError("Input checksum mismatch: "+relative)
        if not validate_model:
            for relative in BHAV_INPUTS:
                path=target/relative
                if not path.exists():continue
                with path.open(encoding="utf-8-sig",newline="") as stream:
                    reader=csv.DictReader(stream)
                    if not reader.fieldnames or next(reader,None) is None:
                        raise ValueError("Empty bhavcopy: "+relative)
        if validate_model:
            shutil.copy2(resources/"GammaShort_Backtest_Final.py",target/"GammaShort_Backtest_Final.py")
        hashes=file_hashes(target)
        if not validate_model:
            hashes={name:value for name,value in hashes.items() if name in FEED_INPUTS}
        if old and old["trade_date"]==day and old.get("file_hashes")==hashes:
            record={**old,**diagnostics,"source_signature":signature,"deferred_reference_updates":frozen,
                    "refresh_enabled":bool(sources),
                    "reference_origin":"configured_sources" if sources or custom_history else "bundled_seed"}
            if seed_update:record["seed_built_at"]=seed["built_at"]
            atomic_json(data_dir/"bod/active.json",record)
            shutil.rmtree(target)
            return record,False
        master=Master(target)
        symbols={i.symbol for i in master.by_id.values()}
        if not {"NIFTY","SENSEX"}<=symbols:
            raise ValueError("Master must contain both NIFTY and SENSEX")
        if not any(i.expiry>=day for i in master.by_id.values() if i.symbol=="NIFTY"):
            raise ValueError("NIFTY master has no current/future listed contract")
        if not any(i.expiry>=day for i in master.by_id.values() if i.symbol=="SENSEX"):
            raise ValueError("SENSEX master has no current/future listed contract")
        # Supplied reference files must parse; missing expiry bindings remain diagnostics.
        if validate_model:
            import pandas as pd
            daily=target/"data/gamma_inputs/GammaShortDailydata.csv"
            calendar=target/"data/gamma_inputs/EventDates.xlsx"
            if daily.exists():pd.read_csv(daily,nrows=3)
            if calendar.exists():pd.read_excel(calendar,nrows=3)
            folder=target/"live_lut/final_r46V2"
            if any(folder.glob("LUT_*.csv")):
                from gamma_weekly_engine import load_engine
                engine=load_engine(target/"GammaShort_Backtest_Final.py")
                engine.load_cw_luts(str(folder))
        from standalone.failover import fingerprints
        record={**diagnostics,"trade_date":day,"root":str(target),"completed_at":stamp.isoformat(),
            "source_signature":signature,"file_hashes":hashes,"refresh_enabled":bool(sources),
            "seed_built_at":seed["built_at"] if not old or seed_update else old.get("seed_built_at",seed["built_at"]),
            "seed_daily_last_date":seed.get("daily_last_date"),"master_fingerprints":fingerprints(master),
            "reference_origin":"configured_sources" if sources or custom_history else "bundled_seed",
            "deferred_reference_updates":frozen,
            "note":"Configure authoritative input_sources for automatic updates; bundled seed is a dated snapshot."}
        atomic_json(data_dir/"bod/active.json",record)
        return record,True
    except BaseException:
        # Keep failed staging for diagnosis; it never becomes the active snapshot.
        raise
