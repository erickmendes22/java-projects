#!/usr/bin/env python3
"""Sign distribution builds using the same private GitHub Actions secret."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

# Public certificate fingerprint only. The signing key stays in Actions secrets.
EXPECTED="0841b26cf05ff77bcf9e30eab939f6ceff7329fe54b55f569227bd347dad0bcd"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--build-tools",type=Path,required=True)
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    raw=os.environ.get("AGENTDESK_SIGNING_BUNDLE","")
    if not raw:
        raise SystemExit("Configure AGENTDESK_SIGNING_BUNDLE_V2 in GitHub Actions repository secrets. Compilation artifacts are retained; rerun only the failed signing jobs.")
    try:
        bundle=json.loads(raw)
        blob=base64.b64decode(bundle["keystore"],validate=True)
        password=bundle["password"]
        if not isinstance(password,str) or not 12<=len(password)<=128:raise ValueError()
    except (ValueError,TypeError,KeyError):
        raise SystemExit("Invalid signing secret format.")
    env=os.environ.copy()
    env.pop("AGENTDESK_SIGNING_BUNDLE",None)
    env["AGENTDESK_KEY_PASS"]=password
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agentdesk-signing-") as tmp:
        d=Path(tmp)
        ks=d/"agentdesk.p12"
        ks.write_bytes(blob)
        ks.chmod(0o600)
        cert=subprocess.run(["keytool","-exportcert","-storetype","PKCS12","-keystore",str(ks),"-storepass:env","AGENTDESK_KEY_PASS","-alias","agentdesk"],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False)
        if cert.returncode or hashlib.sha256(cert.stdout).hexdigest()!=EXPECTED:
            raise SystemExit("Signing certificate does not match the pinned AgentDesk certificate. APK publication blocked.")
        aligned=d/"aligned.apk"
        subprocess.run([str(args.build_tools/"zipalign"),"-P","16","-f","4",str(args.input),str(aligned)],check=True)
        subprocess.run([str(args.build_tools/"apksigner"),"sign","--ks",str(ks),"--ks-type","PKCS12","--ks-key-alias","agentdesk","--ks-pass","env:AGENTDESK_KEY_PASS","--key-pass","env:AGENTDESK_KEY_PASS","--out",str(args.output),str(aligned)],env=env,check=True)
        verified=subprocess.check_output([str(args.build_tools/"apksigner"),"verify","--verbose","--print-certs",str(args.output)],text=True)
        found=re.findall(r"Signer #\d+ certificate SHA-256 digest:\s*([0-9a-fA-F]+)",verified)
        if len(found)!=1 or found[0].lower()!=EXPECTED:
            args.output.unlink(missing_ok=True)
            raise SystemExit("Final APK signature does not match the permanent certificate.")
        subprocess.run([str(args.build_tools/"zipalign"),"-c","-P","16","4",str(args.output)],check=True)
        print("Verified stable AgentDesk signer SHA-256:",EXPECTED)
if __name__=="__main__":main()
