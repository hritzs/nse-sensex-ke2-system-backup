#!/usr/bin/env python3
"""Complete private project capture with consistent SQLite snapshots and hashes."""
import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import time
from zoneinfo import ZoneInfo

IST=ZoneInfo("Asia/Kolkata")
ROOT=Path(__file__).resolve().parents[1]
MANAGEMENT={".git",".aws",".ssh",".azure",".codex",".agents"}
BROWSER={"browser-profile","EBWebView","Crashpad","Cache","Code Cache","GPUCache"}

def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(4*1024*1024),b""):h.update(block)
    return h.hexdigest()

def atomic(path,value):
    path=Path(path);tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,indent=2),encoding="utf-8");tmp.replace(path)

def optional(command):
    try:
        p=subprocess.run(command,capture_output=True,text=True,timeout=45)
        return {"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr[:2000]}
    except Exception as e:return {"error":str(e)}

def sqlite_copy(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic()
    def progress(*ignored):
        if time.monotonic()-started>600:raise TimeoutError("SQLite snapshot timeout: "+str(source))
    from urllib.parse import quote
    with closing(sqlite3.connect("file:"+quote(str(source))+"?mode=ro",uri=True,timeout=10)) as original:
        original.execute("BEGIN")
        original.execute("SELECT rootpage FROM sqlite_master LIMIT 1").fetchall()
        with closing(sqlite3.connect(target)) as copied:
            original.backup(copied,pages=2048,progress=progress,sleep=.01)
            result=copied.execute("PRAGMA quick_check").fetchall()
            if result!=[("ok",)]:raise RuntimeError("SQLite quick_check failed: "+str(source))
    return {"quick_check":"ok","seconds":round(time.monotonic()-started,2)}

class HashedReader:
    def __init__(self,stream,size):
        self.stream=stream;self.remaining=size;self.offset=0;self.hash=hashlib.sha256()
    def read(self,n=-1):
        if n<0 or n>self.remaining:n=self.remaining
        for attempt in range(3):
            try:
                self.stream.seek(self.offset)
                data=self.stream.read(n)
                break
            except OSError:
                if attempt==2:raise
                time.sleep(1)
        self.offset+=len(data);self.remaining-=len(data);self.hash.update(data)
        return data

def collect(root,label,excluded,links,windows=False):
    items=[]
    for base,dirs,files in os.walk(root,followlinks=False):
        base=Path(base)
        kept=[]
        for name in sorted(dirs):
            path=base/name;rel=Path(label)/path.relative_to(root)
            if name in MANAGEMENT or (root==ROOT and path==ROOT/"backups/complete") or (windows and name in BROWSER):
                excluded.append({"path":str(rel),"reason":"Git bundle/credential directory, backup recursion, or nonportable browser cache"});continue
            if path.is_symlink():
                links.append({"path":str(rel),"target":os.readlink(path)});continue
            kept.append(name)
        dirs[:]=kept
        items.append((base,Path(label)/base.relative_to(root),"directory"))
        for name in sorted(files):
            path=base/name;rel=Path(label)/path.relative_to(root)
            if windows and name=="instance.lock":
                excluded.append({"path":str(rel),"reason":"Active Windows process lock; nonportable runtime state","bytes":path.stat().st_size})
                continue
            if path.is_symlink():links.append({"path":str(rel),"target":os.readlink(path)});continue
            try:
                if not path.is_file():excluded.append({"path":str(rel),"reason":"Non-regular runtime object"});continue
                if name.endswith(("-wal","-shm")):
                    paired=path.with_name(name[:-4])
                    if paired.is_file():
                        with paired.open("rb") as stream:header=stream.read(16)
                        if header==b"SQLite format 3\0":
                            excluded.append({"path":str(rel),"reason":"Included through consistent SQLite main snapshot"});continue
                items.append((path,rel,"file"))
            except FileNotFoundError:excluded.append({"path":str(rel),"reason":"Transient file vanished during inventory"})
    return items

def create(output,threads):
    output=output.resolve();output.mkdir(parents=True,mode=0o700,exist_ok=False)
    (output/"INCOMPLETE").write_text("Capture/verification not complete.\n")
    excluded=[];links=[]
    roots=[(ROOT,"project",False)]
    for name in ("WhiteGammaKE2Feed","WhiteGammaDesktop","GammaSimulator","WhiteGammaStandalone","WhiteGammaApplication"):
        p=Path("/mnt/c/Users/Administrator/AppData/Local")/name
        if p.is_dir():roots.append((p,"runtime/windows/"+name,True))
    p=Path("/mnt/c/Users/Administrator/AppData/Local/WhiteGammaBuild/Python314")
    if p.is_dir():roots.append((p,"runtime/windows-build-python",False))
    p=Path("/opt/uWebSockets")
    if p.exists():roots.append((p.resolve(),"runtime/native/uWebSockets",False))
    metadata=output/"metadata";metadata.mkdir()
    items=[]
    for source,label,windows in roots:items.extend(collect(source,label,excluded,links,windows))
    atomic(output/"ROOTS_AND_EXCLUSIONS.json",{
        "created_at":datetime.now(IST).isoformat(),"roots":[{"source":str(p),"archive":label} for p,label,_ in roots],
        "excluded":excluded,"symlinks_not_activated":links,
        "scope":"All regular project files including old backups, builds, environments and logs; selected external app state."})
    host={name:optional(cmd) for name,cmd in {
        "uname":["uname","-a"],"packages":["dpkg-query","-W"],
        "native_links":["ldd",str(ROOT/"build-ke2/nse_decoder")],
        "feed_packages":[str(ROOT/"venv/bin/python"),"-m","pip","freeze"],
        "api_packages":[str(ROOT/".venv-ke2-api/bin/python"),"-m","pip","freeze"],
        "ports":["ss","-ltnp"],"user_service":["systemctl","--user","show","nse-ke2-stack.service"]}.items()}
    atomic(metadata/"HOST_STATE_PRIVATE.json",host)
    for p in [Path("/etc/os-release"),Path("/etc/wsl.conf"),Path("/etc/fstab")]+list((Path.home()/".config/systemd/user").glob("nse-ke2*")):
        if p.is_file():
            dst=metadata/("host-"+p.name);shutil.copy2(p,dst)
    bundle=output/"original-git-history.bundle"
    subprocess.run(["git","-C",str(ROOT),"bundle","create",str(bundle),"--all"],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    subprocess.run(["git","-C",str(ROOT),"bundle","verify",str(bundle)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    shutil.copy2(ROOT/"scripts/verify_complete_backup.py",output/"VERIFY_RESTORE.py")
    shutil.copytree(ROOT/"docs/kt",output/"KT")
    archive=output/"PRIVATE_COMPLETE.tar.gz"
    print(json.dumps({"state":"CAPTURING","output":str(output),"items":len(items),"threads":threads}),flush=True)
    captured=[];snapshots=[];changed=[];last=time.monotonic()
    with archive.open("wb") as raw:
        compressor=subprocess.Popen(["pigz","-1","-p",str(threads)],stdin=subprocess.PIPE,stdout=raw)
        try:
            with tarfile.open(fileobj=compressor.stdin,mode="w|",format=tarfile.PAX_FORMAT) as tar:
                for index,(source,rel,kind) in enumerate(items):
                    if kind=="directory":
                        try:info=tar.gettarinfo(str(source),arcname=str(rel));tar.addfile(info)
                        except FileNotFoundError:continue
                        continue
                    try:stream=source.open("rb")
                    except FileNotFoundError:
                        excluded.append({"path":str(rel),"reason":"Transient file vanished before capture"});continue
                    with stream:
                        before=os.fstat(stream.fileno())
                        for attempt in range(3):
                            try:stream.seek(0);header=stream.read(16);stream.seek(0);break
                            except OSError:
                                if attempt==2:raise
                                time.sleep(1)
                        snapshot=None
                        if header==b"SQLite format 3\0":
                            target=output/".sqlite-stage"/rel
                            snapshot=sqlite_copy(source,target)
                            snapshots.append({"path":str(rel),**snapshot})
                            stream.close();stream=target.open("rb")
                            copied=target.stat();size=copied.st_size
                        else:size=before.st_size
                        info=tarfile.TarInfo(str(rel));info.size=size
                        info.mode=stat.S_IMODE(before.st_mode);info.mtime=before.st_mtime
                        reader=HashedReader(stream,size)
                        tar.addfile(info,reader)
                        after=os.fstat(stream.fileno());stream.close()
                        if reader.remaining:raise RuntimeError("Short file read: "+str(rel))
                        mode="sqlite_consistent" if snapshot else "file_capture"
                        if not snapshot and (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                            if source.suffix==".log" and after.st_size>=before.st_size:mode="bounded_live_log_prefix"
                            else:raise RuntimeError("Source changed in place during capture: "+str(rel))
                        captured.append({"path":str(rel),"bytes":size,"sha256":reader.hash.hexdigest(),
                            "mode":info.mode,"mtime_ns":before.st_mtime_ns,"capture":mode})
                    if time.monotonic()-last>15:
                        print(json.dumps({"state":"CAPTURING","items_processed":index+1,"files":len(captured),
                            "archive_gib":round(archive.stat().st_size/1024**3,2)}),flush=True);last=time.monotonic()
            compressor.stdin.close()
            if compressor.wait():raise RuntimeError("Parallel compression failed")
        except BaseException as error:
            atomic(output/"FAILED.json",{"source":str(source),"path":str(rel),"captured_files":len(captured),"error":str(error)})
            compressor.stdin.close();compressor.terminate();compressor.wait();raise
    with (output/"SOURCE_INVENTORY.jsonl").open("w",encoding="utf-8") as stream:
        for entry in captured:stream.write(json.dumps(entry,ensure_ascii=False)+"\n")
    manifest={"format":1,"created_at":datetime.now(IST).isoformat(),"client_date":datetime.now(IST).date().isoformat(),
        "archive":archive.name,"archive_sha256":digest(archive),"archive_bytes":archive.stat().st_size,
        "files":len(captured),"logical_bytes":sum(e["bytes"] for e in captured),
        "inventory":"SOURCE_INVENTORY.jsonl","inventory_sha256":digest(output/"SOURCE_INVENTORY.jsonl"),
        "sqlite_snapshots":snapshots,"excluded":excluded,"symlinks":links,
        "roots":[{"source":str(p),"archive":label} for p,label,_ in roots],
        "consistency":"Individual SQLite snapshots are consistent. Per-file filesystem capture; no global cross-service transaction.",
        "git_bundle_verified":True}
    atomic(output/"FULL_MANIFEST.json",manifest)
    print(json.dumps({"state":"VERIFYING_ALL_ARCHIVE_MEMBERS","files":len(captured),"archive_bytes":archive.stat().st_size}),flush=True)
    subprocess.run([str(Path("/usr/bin/python3")),str(output/"VERIFY_RESTORE.py"),"verify","--backup",str(output),"--archive-already-hashed"],check=True)
    (output/"VERIFIED.json").write_text(json.dumps({"verified_at":datetime.now(IST).isoformat(),
        "all_member_hashes":True,"sqlite_quick_checks":len(snapshots),"archive_sha256":manifest["archive_sha256"]},indent=2))
    (output/"INCOMPLETE").unlink()
    checks=[]
    for p in sorted(output.rglob("*")):
        if not p.is_file() or ".sqlite-stage" in p.relative_to(output).parts or p.name=="SHA256SUMS.txt":continue
        checks.append((manifest["archive_sha256"] if p==archive else digest(p))+"  "+str(p.relative_to(output)))
    (output/"SHA256SUMS.txt").write_text("\n".join(checks)+"\n")
    print(json.dumps({"state":"VERIFIED","output":str(output),"files":len(captured),
        "sqlite_snapshots":len(snapshots),"archive_gib":round(archive.stat().st_size/1024**3,2)}),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--threads",type=int,default=8)
    args=parser.parse_args();os.umask(0o077)
    create(args.output,args.threads)
