#!/usr/bin/env python3
"""Package a Debian OCI rootfs and the Android PRoot binaries. No Termux app."""
import argparse
import gzip
import hashlib
import json
import lzma
import pathlib
import posixpath
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.request
import zipfile

REPO="https://packages.termux.dev/apt/termux-main/"
def download(url):
    for n in range(4):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"AgentDesk-runtime-builder/0.2"})
            with urllib.request.urlopen(req, timeout=120) as r:return r.read()
        except Exception:
            if n==3:raise
            time.sleep(3*(n+1))

def get_index(arch):
    base=REPO+"dists/stable/main/binary-"+arch+"/Packages"
    last=None
    for suffix,decompress in ((".xz",lzma.decompress),(".gz",gzip.decompress),("",lambda b:b)):
        try:
            raw=decompress(download(base+suffix)).decode()
            records={}
            for paragraph in raw.split("\n\n"):
                fields={}
                for line in paragraph.splitlines():
                    if line.startswith(" ") or ": " not in line:continue
                    k,v=line.split(": ",1);fields[k]=v
                if fields.get("Package") and fields.get("Filename") and fields.get("SHA256"):
                    records[fields["Package"]]=fields
            if "proot" not in records:raise RuntimeError("proot ausente do indice")
            return records
        except Exception as e:last=e
    raise RuntimeError(f"Indice Termux indisponivel: {last}")

def fetch_host(arch,tmp):
    idx=get_index(arch)
    dest=tmp/"packages";dest.mkdir()
    versions={}
    queue=["proot","libtalloc","libandroid-shmem"]
    seen=set()
    while queue:
        package=queue.pop(0)
        if package in seen:continue
        seen.add(package)
        info=idx[package]
        path=info["Filename"].lstrip("./")
        blob=download(REPO+path)
        if hashlib.sha256(blob).hexdigest()!=info["SHA256"]:raise RuntimeError("Checksum invalido: "+package)
        deb=tmp/(package+".deb");deb.write_bytes(blob)
        subprocess.run(["dpkg-deb","-x",str(deb),str(dest)],check=True)
        versions[package]=info["Version"]
        # Resolve additional library dependencies when present, not package manager tools.
        import re
        for dep in re.split(r",\s*",info.get("Depends","")):
            name=dep.strip().split(" ")[0].split("|")[0].strip()
            if name.startswith("lib") and name in idx and name not in seen:queue.append(name)
    prefix=dest/"data/data/com.termux/files/usr"
    host=tmp/"host";host.mkdir();(host/"lib").mkdir()
    for src,out in [(prefix/"bin/proot",host/"proot"),(prefix/"libexec/proot/loader",host/"loader")]:
        if not src.is_file():raise RuntimeError(f"PRoot package missing {src}")
        shutil.copyfile(src,out);out.chmod(0o755)
    if (prefix/"libexec/proot/loader32").is_file():
        shutil.copyfile(prefix/"libexec/proot/loader32",host/"loader32");(host/"loader32").chmod(0o755)
    def extracted(f):
        # Termux packages may contain absolute symlinks to their original prefix.
        # Resolve those links inside the extracted package, not on the CI host.
        for _ in range(16):
            if not f.is_symlink():return f
            target=pathlib.Path(f.readlink())
            f=dest/str(target).lstrip("/") if target.is_absolute() else f.parent/target
        raise RuntimeError("Symlink loop: "+str(f))
    for f in (prefix/"lib").glob("*.so*"):
        resolved=extracted(f)
        if resolved.is_file():shutil.copyfile(resolved,host/"lib"/f.name)
    for lib in ("libtalloc.so.2","libandroid-shmem.so"):
        if not (host/"lib"/lib).is_file():raise RuntimeError("Missing required Android library: "+lib)
    print("PRoot components:",versions,flush=True)
    subprocess.run(["readelf","-d",str(host/"proot")],check=True)
    # Include the source locations and available copyright texts of redistributed components.
    notice=host/"NOTICE.txt"
    notice.write_text("Android PRoot binaries from the official Termux packages repository.\n"
      "PRoot: GPL-2.0-or-later; source https://github.com/termux/proot\n"
      "Package source/build recipes https://github.com/termux/termux-packages\n"
      "Versions: "+json.dumps(versions)+"\n")
    for f in prefix.glob("share/doc/*/copyright"):
        resolved=extracted(f)
        if resolved.is_file():
            with notice.open("a") as out:out.write("\n"+str(f.parent.name)+"\n"+resolved.read_text(errors="replace"))
        else:print("License symlink not included in package:",f.name,flush=True)
    return host

def normalized(name):
    while name.startswith("./"):name=name[2:]
    name=name.rstrip("/")
    if not name:return ""
    if name.startswith("/") or ".." in name.split("/"):raise RuntimeError("Unsafe rootfs entry "+name)
    return name

def pack(tar_path,host,output):
    links=[]; executables=[]; seen=set(); files=0
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z,tarfile.open(tar_path,"r:") as tar:
        z.writestr("rootfs/","");z.writestr("host/","");z.writestr("host/lib/","")
        for member in tar:
            name=normalized(member.name)
            if not name:continue
            if name in {"etc/hosts","etc/resolv.conf","etc/hostname",".dockerenv"}:continue
            if name.split("/")[0] in {"dev","proc","sys"}:
                if name in {"dev","proc","sys"}:z.writestr("rootfs/"+name+"/","")
                continue
            key="rootfs/"+name
            if key in seen:raise RuntimeError("Duplicate entry: "+key)
            seen.add(key)
            if member.isdir():z.writestr(key+"/","")
            elif member.issym():links.append([key,member.linkname])
            elif member.isfile() or member.islnk():
                with tar.extractfile(member) as src,z.open(key,"w") as out:shutil.copyfileobj(src,out,1024*1024)
                if member.mode&0o111:executables.append(key)
                files+=1
            else:print("Skipping special file",name,flush=True)
        for f in sorted(host.rglob("*")):
            if not f.is_file():continue
            key="host/"+f.relative_to(host).as_posix()
            z.write(f,key)
            if f.name in {"proot","loader","loader32"}:executables.append(key)
        z.writestr("manifest.json",json.dumps({"links":links,"executables":executables},separators=(",",":")))
    print("Runtime:",files,"regular files,",len(links),"links,",output.stat().st_size,"bytes",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--arch",choices=["aarch64","x86_64"],required=True);p.add_argument("--rootfs",type=pathlib.Path,required=True);p.add_argument("--output",type=pathlib.Path,required=True);args=p.parse_args()
    with tempfile.TemporaryDirectory() as t:pack(args.rootfs,fetch_host(args.arch,pathlib.Path(t)),args.output)
