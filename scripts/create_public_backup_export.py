#!/usr/bin/env python3
"""Allowlisted public source and existing build export; no private runtime."""
import argparse
import ast
from datetime import datetime,timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import zipfile
ROOT=Path(__file__).resolve().parents[1]
CODE={".py",".cpp",".cc",".c",".h",".hpp",".sh",".ps1",".spec",".cmake",".md",".html",".js",".jsx",".ts",".tsx",".css",".svg",".yml",".yaml",".toml",".def",".map",".bat",".cmd",".hh",".ipp"}
ALLOWED_JSON={"package.json","package-lock.json","tsconfig.json","settings.default.json","whitegamma.default.json",
 "KE2_API_EXAMPLES.json","KE2_WebSim_Feed_Spec.json","KE2_WebSim_Feed_Spec(1).json"}
DENIED_DIRS={".git",".aws",".ssh",".azure",".codex",".agents",".buildenv",".venv","venv","venvdash",".venv-ke2-api",
 "node_modules","__pycache__","build","build-ke2","data","docker-data","logs","backups","dist","user_configs"}
SECRETS=re.compile(rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|xox[baprs]-[A-Za-z0-9-]{20,}|-----BEGIN (?:OPENSSH|RSA|EC) PRIVATE KEY-----|https?://[^\s/@:]+:[^\s/@]+@)")
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as s:
  for b in iter(lambda:s.read(4*1024*1024),b""):h.update(b)
 return h.hexdigest()
def secret_reason(path,content):
 dummy = b"http://" + b"user:password@127.0.0.1/"
 scanned=content.replace(dummy,b"http://127.0.0.1/")
 if SECRETS.search(scanned):return "credential pattern"
 if path.suffix==".py":
  try:tree=ast.parse(content.decode("utf-8-sig"))
  except (ValueError,SyntaxError,UnicodeDecodeError):return None
  for n in ast.walk(tree):
   if isinstance(n,(ast.Assign,ast.AnnAssign)):
    value=n.value
    targets=n.targets if isinstance(n,ast.Assign) else [n.target]
    names=[t.id.lower() for t in targets if isinstance(t,ast.Name)]
    if isinstance(value,ast.Constant) and isinstance(value.value,str) and len(value.value)>=8:
     if any(any(k in name for k in ("password","api_key","access_token","client_secret","private_key")) for name in names):
      text=value.value.strip().lower()
      if not any(k in text for k in ("example","placeholder","your_","replace","<",">")):
       return "literal credential-like assignment"
 return None
def source_paths():
 for base,dirs,files in os.walk(ROOT,followlinks=False):
  base=Path(base)
  dirs[:]=[d for d in dirs if d not in DENIED_DIRS and not d.startswith("build-")
       and not (base/d).is_symlink()
       and not (base==ROOT/"standalone" and d in ("assets","ke2_assets","native"))
       and not (base.parts[-2:]==("whitegammaApp","whitegammaApp") and d in ("samples","span"))]
  for name in files:
   p=base/name
   if p.is_symlink() or ":" in name:continue
   if p.suffix in CODE or name in ALLOWED_JSON or name.startswith(("requirements","Dockerfile")) or name in ("CMakeLists.txt",".gitignore",".gitattributes",".dockerignore"):
    yield p
 # Only clean templates/static launcher resources from generated asset roots.
 for folder in ("standalone/assets","standalone/ke2_assets"):
  for p in (ROOT/folder).iterdir():
   if p.is_file() and (p.name in ALLOWED_JSON or p.suffix in (".html",".js",".manifest")):yield p

def artifacts():
 result=[]
 for folder in (ROOT/"dist").iterdir():
  if not folder.is_dir():continue
  for p in folder.iterdir():
   if p.is_file() and p.suffix.lower() in (".exe",".dll",".so",".zip"):result.append(p)
 for folder in ("dist/feed-sdk/windows-x64","dist/feed-sdk/linux-x64"):
  for p in (ROOT/folder).glob("*"):
   if p.is_file() and not p.is_symlink() and (p.suffix in (".dll",".so") or ".so." in p.name):result.append(p)
 return sorted(set(result))
def inspect_zip(path):
 private=[]
 try:
  with zipfile.ZipFile(path) as z:
   for n in z.namelist():
    name=Path(n.replace(chr(92),"/")).name.lower()
    if n.endswith("/"):continue
    if name in ("settings.json","marks.json","trade_check.txt","ui_state.json",".env") or name.endswith((".db",".sqlite",".pfx",".pem",".key")):
     private.append(n)
    if name.endswith((".py",".json",".txt",".yaml",".yml",".ini",".env")):
     info=z.getinfo(n)
     if info.file_size<=4*1024*1024 and SECRETS.search(z.read(n)):private.append(n)
 except zipfile.BadZipFile:private.append("invalid ZIP")
 return private

def export(output):
 output=output.resolve();output.mkdir(parents=True,exist_ok=False)
 source=output/"source";source.mkdir()
 entries=[];omitted=[];seen=set()
 for p in source_paths():
  rel=p.relative_to(ROOT)
  if str(rel) in seen:continue
  seen.add(str(rel))
  content=p.read_bytes();reason=secret_reason(p,content)
  if reason:omitted.append({"path":str(rel),"reason":reason});continue
  target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
  entries.append({"path":str(rel),"bytes":len(content),"sha256":hashlib.sha256(content).hexdigest()})
 catalog=[];accepted=[]
 for p in artifacts():
  suspects=inspect_zip(p) if p.suffix.lower()==".zip" else []
  row={"path":str(p.relative_to(ROOT)),"bytes":p.stat().st_size,"sha256":sha(p),
       "modified_at":datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),
       "selection":"preserved existing build, not rebuilt or newly certified"}
  if suspects:
   row["public_export"]=False;row["reason"]="private runtime/credential candidate in package"
   row["flagged_member_names"]=suspects[:20]
  else:row["public_export"]=True;accepted.append(p)
  catalog.append(row)
 manifest={"created_at":datetime.now(timezone.utc).isoformat(),"scope":"Public source/templates/documentation and distributable builds only",
     "private_snapshot_published":False,"source_files":entries,"omitted_source":omitted,
     "artifact_catalog":catalog}
 (output/"PUBLIC_EXPORT_MANIFEST.json").write_text(json.dumps(manifest,indent=2))
 (output/"BUILD_CATALOG.json").write_text(json.dumps(catalog,indent=2))
 for name,folder in (("PUBLIC_SOURCE.tar.gz",source),("KT.tar.gz",ROOT/"docs/kt")):
  with tarfile.open(output/name,"w:gz",compresslevel=6) as t:
   for p in sorted(folder.rglob("*")):
    if p.is_file():t.add(p,arcname=str(Path("source" if folder==source else "KT")/p.relative_to(folder)),recursive=False)
 builds=output/"PUBLIC_BUILDS.tar.gz"
 with tarfile.open(builds,"w:gz",compresslevel=1) as t:
  for p in accepted:t.add(p,arcname=str(p.relative_to(ROOT)),recursive=False)
 if builds.stat().st_size>=2*1024**3:raise RuntimeError("Build archive exceeds single GitHub release asset limit")
 parts=output/"build-parts";parts.mkdir()
 part_names=[]
 with builds.open("rb") as stream:
  index=1
  while True:
   block=stream.read(95*1024*1024)
   if not block:break
   p=parts/("PUBLIC_BUILDS.tar.gz.part%03d"%index);p.write_bytes(block)
   part_names.append(str(p.relative_to(output)));index+=1
 sums=[]
 for name in ["PUBLIC_SOURCE.tar.gz","KT.tar.gz","PUBLIC_BUILDS.tar.gz","PUBLIC_EXPORT_MANIFEST.json","BUILD_CATALOG.json"]+part_names:
  sums.append(sha(output/name)+"  "+name)
 (output/"SHA256SUMS.txt").write_text("\n".join(sums)+"\n")
 print(json.dumps({"public_source_files":len(entries),"omitted_source":len(omitted),
     "builds":len(accepted),"builds_private_only":len(catalog)-len(accepted),
     "build_archive_bytes":builds.stat().st_size,"parts":len(part_names),"output":str(output)},indent=2),flush=True)

if __name__=="__main__":
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 export(a.output)
