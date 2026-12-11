#!/usr/bin/env python3
"""Verify a complete backup or restore it into a new empty offline directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import shutil
import subprocess
import tarfile
import time

def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(4*1024*1024),b""):h.update(block)
    return h.hexdigest()

def safe(name):
    path=PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts or chr(0) in name:
        raise ValueError("Unsafe backup member "+name)
    return path

def process(backup,destination=None,archive_already_hashed=False):
    backup=Path(backup).resolve()
    manifest=json.loads((backup/"FULL_MANIFEST.json").read_text())
    archive=backup/str(safe(manifest["archive"]))
    inventory=backup/str(safe(manifest["inventory"]))
    if digest(inventory)!=manifest["inventory_sha256"]:raise ValueError("Inventory checksum mismatch")
    expected={}
    for line in inventory.read_text(encoding="utf-8").splitlines():
        row=json.loads(line);name=str(safe(row["path"]))
        if name in expected:raise ValueError("Duplicate inventory path "+name)
        expected[name]=row
    if not archive_already_hashed and digest(archive)!=manifest["archive_sha256"]:
        raise ValueError("Archive checksum mismatch")
    if destination:
        destination=Path(destination).resolve()
        if destination.exists() and any(destination.iterdir()):raise ValueError("Restore destination must be empty")
        if os.name=="nt" and any(":" in p for n in expected for p in PurePosixPath(n).parts):
            raise ValueError("Snapshot contains Linux filename metadata; restore the full project in WSL/Linux")
        destination.mkdir(parents=True,exist_ok=True)
    seen=set();last=time.monotonic()
    decompressor=subprocess.Popen(["pigz","-dc",str(archive)],stdout=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=decompressor.stdout,mode="r|") as tar:
            for member in tar:
                name=str(safe(member.name))
                target=destination/Path(name) if destination else None
                if member.isdir():
                    if target:target.mkdir(parents=True,exist_ok=True)
                    continue
                if not member.isfile():raise ValueError("Unexpected special archive member "+name)
                if name not in expected or name in seen:raise ValueError("Unlisted/duplicate archive file "+name)
                wanted=expected[name]
                if member.size!=wanted["bytes"]:raise ValueError("Member size mismatch "+name)
                if target:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    output=target.open("xb")
                else:output=None
                h=hashlib.sha256()
                try:
                    with tar.extractfile(member) as stream:
                        for block in iter(lambda:stream.read(4*1024*1024),b""):
                            h.update(block)
                            if output:output.write(block)
                finally:
                    if output:output.close()
                if h.hexdigest()!=wanted["sha256"]:raise ValueError("Member checksum mismatch "+name)
                if target:
                    target.chmod(wanted["mode"]&0o777)
                    os.utime(target,ns=(wanted["mtime_ns"],wanted["mtime_ns"]))
                seen.add(name)
                if time.monotonic()-last>15:
                    print(json.dumps({"state":"RESTORING" if destination else "VERIFYING","members":len(seen)}),flush=True)
                    last=time.monotonic()
        decompressor.stdout.close()
        if decompressor.wait():raise ValueError("Archive decompression failed")
    except BaseException:
        decompressor.stdout.close();decompressor.terminate();decompressor.wait();raise
    if seen!=set(expected):raise ValueError("Archive missing "+str(len(set(expected)-seen))+" inventory files")
    result={"all_member_hashes_verified":True,"files":len(seen),"destination":str(destination) if destination else None}
    if destination:
        for name,wanted in expected.items():
            if digest(destination/name)!=wanted["sha256"]:raise ValueError("Restored file verification failed "+name)
        result["restored_files_verified_from_disk"]=True
        (destination/"RESTORE_VERIFIED.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("verify","restore"))
    parser.add_argument("--backup",type=Path,required=True)
    parser.add_argument("--destination",type=Path)
    parser.add_argument("--archive-already-hashed",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.command=="restore" and args.destination is None:parser.error("--destination is required for restore")
    process(args.backup,args.destination if args.command=="restore" else None,args.archive_already_hashed)
