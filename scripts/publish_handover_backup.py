#!/usr/bin/env python3
"""Publish a reviewed public export in an isolated checkout; never the private archive."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
ROOT=Path(__file__).resolve().parents[1]
def run(cmd,**kwargs):return subprocess.check_output(cmd,text=True,stderr=subprocess.STDOUT,**kwargs).strip()
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(4*1024*1024),b""):h.update(b)
 return h.hexdigest()
def publish(export,staging,push):
 export=export.resolve();staging=staging.resolve()
 manifest=json.loads((export/"PUBLIC_EXPORT_MANIFEST.json").read_text())
 repo="git@github.com:hritzs/nse-sensex-ke2-system-backup.git"
 env=os.environ.copy();env["GIT_LFS_SKIP_SMUDGE"]="1"
 if not (staging/".git").exists():
  staging.parent.mkdir(parents=True,exist_ok=True)
  print(run(["git","clone","--depth","1","--filter=blob:none","--no-checkout",repo,str(staging)],env=env),flush=True)
 parent=run(["git","-C",str(staging),"rev-parse","HEAD"])
 run(["git","-C",str(staging),"read-tree","HEAD"])
 paths=[]
 for entry in manifest["source_files"]:
  rel=Path(entry["path"]);source=export/"source"/rel
  if sha(source)!=entry["sha256"]:raise ValueError("Changed source export "+str(rel))
  target=staging/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
  paths.append(str(rel))
 release=staging/"releases/handover-20261211";release.mkdir(parents=True,exist_ok=True)
 for name in ("PUBLIC_SOURCE.tar.gz","KT.tar.gz","PUBLIC_EXPORT_MANIFEST.json","BUILD_CATALOG.json","SHA256SUMS.txt"):
  shutil.copy2(export/name,release/name)
 shutil.copytree(export/"build-parts",release/"build-parts",dirs_exist_ok=True)
 for source,name in ((ROOT/"dist/ke2-auto-lan/KE2Feed.zip","KE2Feed.zip"),
     (ROOT/"dist/windows-split-logging-fix/WhiteGamma.exe","WhiteGamma.exe"),
     (ROOT/"dist/windows-split-logging-fix/GammaSimulator.exe","GammaSimulator.exe")):
  shutil.copy2(source,release/name)
 sums=(release/"SHA256SUMS.txt").read_text()
 for name in ("KE2Feed.zip","WhiteGamma.exe","GammaSimulator.exe"):
  sums+=sha(release/name)+"  "+name+"\n"
 (release/"SHA256SUMS.txt").write_text(sums)
 (release/"RELEASE_NOTES.md").write_text("""Public source, existing build generations and detailed system KT, captured 11 December 2026.

Start with docs/kt/README.md, NEW_PC_MIGRATION.md, OPERATIONS_AND_DEVELOPMENT.md
and BACKUP_CONTENTS_AND_RECOVERY.md in the repository or KT.tar.gz.

- PUBLIC_SOURCE.tar.gz is the exact reviewed current source/template/documentation export.
- PUBLIC_BUILDS.tar.gz preserves all 35 catalogued distributable files as found.
- KE2Feed.zip is the current stored KE2 auto-LAN package. Extract the entire directory.
- WhiteGamma.exe and GammaSimulator.exe are independent stored application builds.
- BUILD_CATALOG.json and SHA256SUMS.txt identify every package. Builds were not recompiled or newly certified by this backup.
- Complete private databases, portfolios, logs and environments are stored separately on the authorized Shared/Hritik destination, not uploaded here.

At inspection no project WSL services were listening and the workspace's last
BOD receipt was 3 November. Dated inputs/retained prices are not fresh live
quotes. Historical successful tests and Windows policy blocks remain scoped
to their exact builds. New-PC GUI, trust, actual exchange connectivity and
physical cross-PC acceptance must be checked on the destination.

The public source archive is the authoritative export list; repository history
also retains older backup material. This snapshot is a backup prerelease, not
a new production-approved trading/feed deployment.
""")
 paths+=["releases/handover-20261211"]
 # Explicit paths preserve inherited repository data without checking out old LFS market files.
 run(["git","-C",str(staging),"add","--force","--"]+paths,env=env)
 changed=run(["git","-C",str(staging),"diff","--cached","--name-only"]).splitlines()
 for name in changed:
  p=staging/name
  if p.is_file() and p.stat().st_size>=100*1024*1024:raise ValueError("Git file too large "+name)
  if "PRIVATE_COMPLETE" in name or "private-runtime" in name:raise ValueError("Private archive staged")
 identity=run(["git","-C",str(staging),"log","-1","--format=%an%n%ae"]).splitlines()
 run(["git","-C",str(staging),"-c","user.name="+identity[0],"-c","user.email="+identity[1],
     "commit","-m","Back up current system source builds and detailed migration KT for 11 December 2026"],env=env)
 commit=run(["git","-C",str(staging),"rev-parse","HEAD"])
 tag="handover-backup-20261211"
 run(["git","-C",str(staging),"-c","user.name="+identity[0],"-c","user.email="+identity[1],
      "tag","-a",tag,"-m","Complete source, distributable builds and KT backup baseline"])
 receipt={"repository":"hritzs/nse-sensex-ke2-system-backup","parent":parent,"commit":commit,
     "tag":tag,"changed_files":len(changed),"uploaded":False}
 (export/"GITHUB_PREPARED_RECEIPT.json").write_text(json.dumps(receipt,indent=2))
 print(json.dumps(receipt,indent=2),flush=True)
 if push:
  subprocess.run(["git","-C",str(staging),"-c","pack.threads=4","-c","pack.windowMemory=64m",
     "push","--atomic","origin","main","refs/tags/"+tag],check=True,env=env)
  remote=run(["git","-C",str(staging),"ls-remote","origin","refs/heads/main"]).split()[0]
  if remote!=commit:raise RuntimeError("Published main mismatch")
  receipt["uploaded"]=True
  (export/"GITHUB_UPLOAD_RECEIPT.json").write_text(json.dumps(receipt,indent=2))
  print(json.dumps(receipt,indent=2),flush=True)
if __name__=="__main__":
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--export",type=Path,required=True)
 p.add_argument("--staging",type=Path,required=True);p.add_argument("--push",action="store_true")
 a=p.parse_args();publish(a.export,a.staging,a.push)
