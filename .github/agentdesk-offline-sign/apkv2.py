"""APK signature scheme v2 offline assembly. Private key is never used by CI.
Reference: https://source.android.com/docs/security/features/apksigning/v2
"""
import argparse,base64,hashlib,json,struct,shutil
from pathlib import Path

MAGIC=b"APK Sig Block 42"
ID=0x7109871a
ALG=0x0103
PIN="0841b26cf05ff77bcf9e30eab939f6ceff7329fe54b55f569227bd347dad0bcd"
CHUNK=1024*1024
def u32(n):return struct.pack("<I",n)
def u64(n):return struct.pack("<Q",n)
def lp(x):return u32(len(x))+x
def b64(x):return base64.b64encode(x).decode()
def un64(x):return base64.b64decode(x,validate=True)
def sections(p):
    n=p.stat().st_size
    with p.open("rb") as f:
        f.seek(max(0,n-65557));tail=f.read()
        for i in range(len(tail)-22,-1,-1):
            if tail[i:i+4]==b"PK\x05\x06" and struct.unpack_from("<H",tail,i+20)[0]==len(tail)-i-22:break
        else:raise ValueError("EOCD missing")
        eocd=tail[i:];end=n-len(eocd)
        _,disk,diskcd,n1,n2,sz,cd,_=struct.unpack_from("<4s4H2IH",eocd)
        if disk or diskcd or n1!=n2 or cd+sz!=end or cd==0xffffffff:raise ValueError("unsupported ZIP")
        if cd>=16:
            f.seek(cd-16)
            if f.read(16)==MAGIC:raise ValueError("APK already signed")
    return cd,end,eocd

def digest(p):
    cd,end,eocd=sections(p);digests=[]
    with p.open("rb") as f:
        for start,stop in ((0,cd),(cd,end),(end,p.stat().st_size)):
            f.seek(start);remaining=stop-start
            while remaining:
                b=f.read(min(CHUNK,remaining))
                if not b:raise ValueError("truncated ZIP")
                remaining-=len(b);digests.append(hashlib.sha256(b"\xa5"+u32(len(b))+b).digest())
    return hashlib.sha256(b"\x5a"+u32(len(digests))+b"".join(digests)).digest()
def signed_data(content_digest,cert):
    if hashlib.sha256(cert).hexdigest()!=PIN:raise ValueError("certificate pin mismatch")
    return lp(lp(u32(ALG)+lp(content_digest)))+lp(lp(cert))+lp(b"")
def block(data,signature,pub):
    signer=lp(data)+lp(lp(u32(ALG)+lp(signature)))+lp(pub)
    value=lp(lp(signer))
    pair=u64(4+len(value))+u32(ID)+value
    length=len(pair)+24
    return u64(length)+pair+u64(length)+MAGIC
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def request(p):
    return {"sha256":sha(p),"digest":b64(digest(p)),"bytes":p.stat().st_size}
def apply(p,out,payload):
    req=request(p)
    if req != payload["request"]:raise ValueError("unsigned APK changed")
    cert,pub,sig=(un64(payload[k]) for k in ("certificate","public_key","signature"))
    data=signed_data(un64(req["digest"]),cert)
    signing=block(data,sig,pub)
    cd,end,eocd=sections(p)
    adjusted=bytearray(eocd);struct.pack_into("<I",adjusted,16,cd+len(signing))
    with p.open("rb") as src,out.open("wb") as dst:
        for count in (cd,):
            remaining=count
            while remaining:
                b=src.read(min(CHUNK,remaining));remaining-=len(b);dst.write(b)
        dst.write(signing)
        remaining=end-cd
        while remaining:
            b=src.read(min(CHUNK,remaining));remaining-=len(b);dst.write(b)
        dst.write(adjusted)
def main():
    p=argparse.ArgumentParser();p.add_argument("operation",choices=["request","apply"]);p.add_argument("apk",type=Path);p.add_argument("--payload",type=Path);p.add_argument("--out",type=Path);a=p.parse_args()
    if a.operation=="request":print(json.dumps(request(a.apk),separators=(",",":")))
    else:apply(a.apk,a.out,json.loads(a.payload.read_text()))
if __name__=="__main__":main()
