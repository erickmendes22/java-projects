#!/usr/bin/env python3
"""Official Gemini CLI manual OAuth via a private PTY; no token exchange here."""
import json
import os
import re
import select
import errno
import fcntl
import pty
import struct
import termios
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from auth_bridge import credential_present, auth_method_saved

WORK=Path("/opt/agentdesk/auth-work")
HOME=Path(os.environ.get("GEMINI_CLI_HOME") or Path.home())
URL=re.compile(r"https://accounts\.google\.com/[^\s<>\"'\\]+(?=\s)")
ANSI=re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
OSC=re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
CODE=re.compile(r"[A-Za-z0-9._~+/%=-]{1,4096}\Z")
PROMPT=re.compile(r"enter (?:the |your )?(?:authorization|verification|authentication) code\s*:",re.I)
STOP=False

def say(msg): print(msg,flush=True)

def clean(s):
    return ANSI.sub("",OSC.sub("",s)).replace("\r","")

def official_url(s):
    try:
        u=urlsplit(s)
        q=parse_qs(u.query)
        return (u.scheme=="https" and u.netloc=="accounts.google.com" and "oauth" in u.path
                and q.get("redirect_uri")==["https://codeassist.google.com/authcode"]
                and all(q.get(k) for k in ("client_id","state","code_challenge")))
    except (ValueError,TypeError):
        return False

def configure_google(home):
    """The user selected Google sign-in. Preserve all unrelated settings."""
    d=home/".gemini"
    d.mkdir(mode=0o700,parents=True,exist_ok=True)
    p=d/"settings.json"
    if p.is_symlink():raise ValueError("Configuracao Gemini invalida.")
    data=json.loads(p.read_text()) if p.exists() else {}
    if not isinstance(data,dict):raise ValueError("Configuracao Gemini invalida.")
    sec=data.setdefault("security",{})
    if not isinstance(sec,dict):raise ValueError("Configuracao Gemini invalida.")
    auth=sec.setdefault("auth",{})
    if not isinstance(auth,dict):raise ValueError("Configuracao Gemini invalida.")
    if auth.get("selectedType")=="oauth-personal":return
    auth["selectedType"]="oauth-personal"
    payload=json.dumps(data,indent=2)+"\n"
    # A clean Android install does not need a rename syscall. The PRoot
    # guest reported ENOSYS during settings creation in the previous probe.
    # Exclusive creation avoids replacing an existing user's configuration.
    try:
        with p.open("x",encoding="utf-8") as f:f.write(payload)
        return
    except FileExistsError:
        pass
    # Existing settings must never be truncated if atomic replacement fails.
    tmp=d/(".agentdesk-auth-"+str(os.getpid())+"-"+str(time.monotonic_ns()))
    try:
        with tmp.open("x",encoding="utf-8") as f:f.write(payload)
        os.replace(tmp,p)
    finally:
        if tmp.exists():tmp.unlink()

def stamp(home):
    try:
        st=(home/".gemini/oauth_creds.json").stat()
        return st.st_mtime_ns,st.st_size,st.st_ino
    except OSError:return None

def stop_process(p):
    if p.poll() is None:
        try:os.killpg(p.pid,signal.SIGTERM)
        except OSError:pass
        try:p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:os.killpg(p.pid,signal.SIGKILL)
            except OSError:pass
            p.wait(timeout=5)

def run_login(command=None,home=HOME,cwd=WORK,input_fd=0,timeout=320,emit=say):
    """Read the real CLI's prompt; send one code only to that process.
    Never emit terminal output, code echoes, credentials or raw provider errors.
    """
    global STOP
    env=dict(os.environ)
    for k in ("GEMINI_API_KEY","GOOGLE_API_KEY","GOOGLE_APPLICATION_CREDENTIALS","GOOGLE_CLOUD_ACCESS_TOKEN"):
        env.pop(k,None)
    env.update(HOME=str(home),GEMINI_CLI_HOME=str(home),NO_BROWSER="true",TERM="xterm-256color")
    cwd.mkdir(parents=True,exist_ok=True)
    try:configure_google(home)
    except (OSError,ValueError,TypeError) as exc:
        emit("Nao foi possivel selecionar login Google: "+type(exc).__name__+" (errno="+str(getattr(exc,"errno",None))+").")
        return 1
    initial=stamp(home)
    master=slave=None
    try:
        master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",30,120,0,0))
        attrs=termios.tcgetattr(slave)
        attrs[3]&=~termios.ECHO
        termios.tcsetattr(slave,termios.TCSANOW,attrs)
        p=subprocess.Popen(command or ["gemini","--skip-trust"],cwd=cwd,env=env,
                           stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
    except OSError:
        if master is not None:os.close(master)
        emit("Nao foi possivel iniciar o terminal privado do Gemini.")
        return 1
    finally:
        if slave is not None:os.close(slave)
    deadline=time.monotonic()+timeout
    raw=""
    pending_url=""
    ready=False
    submitted=False
    code_buffer=bytearray()
    try:
        emit("Preparando login Google na CLI oficial...")
        while not STOP and time.monotonic()<deadline:
            # The CLI persists tokens after successful exchange. An old token
            # alone cannot count as a newly completed code submission.
            if submitted and stamp(home)!=initial and credential_present(home) and auth_method_saved(home):
                emit("AGENTDESK_AUTH_OK")
                return 0
            fds=[master]
            if ready:fds.append(input_fd)
            available,_,_=select.select(fds,[],[],.25)
            if master in available:
                try:data=os.read(master,65536)
                except OSError as exc:
                    if exc.errno==errno.EIO:break
                    raise
                if not data:break
                raw=(raw+data.decode("utf-8","replace"))[-64000:]
                plain=clean(raw)
                for candidate in URL.findall(plain):
                    if official_url(candidate) and candidate!=pending_url:
                        pending_url=candidate;ready=False;submitted=False
                        emit(candidate)
                if pending_url and not ready and not submitted and PROMPT.search(plain):
                    ready=True
                    emit("AGENTDESK_CODE_REQUIRED")
                    raw=""  # do not rediscover stale prompts
                elif "Failed to authenticate with authorization code" in plain or "Failed to authenticate with user code" in plain:
                    if submitted:
                        submitted=False;ready=False
                        emit("O Google recusou o codigo. Aguarde um novo link ou reinicie o login.")
                        raw=""
                elif ("Type your message" in plain or "Authentication succeeded" in plain) and not pending_url and credential_present(home) and auth_method_saved(home):
                    emit("AGENTDESK_AUTH_OK")
                    return 0
            if ready and input_fd in available:
                data=os.read(input_fd,8192)
                if not data:break
                code_buffer.extend(data)
                if len(code_buffer)>8192:
                    code_buffer.clear();emit("AGENTDESK_CODE_REQUIRED");continue
                if b"\n" not in code_buffer:continue
                line,_,_=code_buffer.partition(b"\n")
                code_buffer.clear()
                try:code=line.decode("ascii").strip()
                except UnicodeError:code=""
                if not CODE.fullmatch(code):
                    emit("Codigo invalido. Cole somente o codigo exibido pelo Google.")
                    emit("AGENTDESK_CODE_REQUIRED")
                    continue
                # The PTY may echo input: only curated events are exposed.
                payload=code.encode("ascii")+b"\r"
                sent=0
                while sent<len(payload):sent+=os.write(master,payload[sent:])
                code="";line=b""
                submitted=True;ready=False;raw=""
                emit("AGENTDESK_CODE_SENT")
            if p.poll() is not None:
                if submitted and stamp(home)!=initial and credential_present(home) and auth_method_saved(home):
                    emit("AGENTDESK_AUTH_OK")
                    return 0
                break
        if submitted and stamp(home)!=initial and credential_present(home) and auth_method_saved(home):
            emit("AGENTDESK_AUTH_OK")
            return 0
        emit("Login nao confirmado. Reinicie a autorizacao ou use a alternativa interativa.")
        return 1
    except (OSError,ValueError,subprocess.SubprocessError):
        emit("Falha no canal de autorizacao. Tente novamente.")
        return 1
    finally:
        code_buffer.clear()
        try:stop_process(p)
        finally:os.close(master)

def probe():
    """Verify the real installed CLI and the private PTY, without account data."""
    result=subprocess.run(["script","-qefc","gemini --skip-trust --help","/dev/null"],stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=40,check=False)
    if result.returncode or not result.stdout.strip():
        say("CLI_HELP_FAILED");return 1
    # Actual PTY round trip using a synthetic prompt and non-secret test value.
    WORK.mkdir(parents=True,exist_ok=True)
    # Exercise the same Android bind mount used for real account settings.
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        root=Path(d);fake=root/"fake.py"
        fake.write_text("""import json, os, pathlib, sys
print('https://accounts.google.com/o/oauth2/v2/auth?client_id=test&state=test&code_challenge=test&redirect_uri=https%3A%2F%2Fcodeassist.google.com%2Fauthcode',flush=True)
print('Enter the authorization code: ',end='',flush=True)
code=input()
assert code=='fixture-code'
home=pathlib.Path(os.environ['HOME'])/'.gemini'
(home/'oauth_creds.json').write_text(json.dumps({'refresh_token':'synthetic-fixture'}))
print('Authentication succeeded',flush=True)
""")
        rd,wr=os.pipe()
        try:
            os.write(wr,b"fixture-code\n");os.close(wr);wr=-1
            events=[]
            rc=run_login([sys.executable,str(fake)],root/"home",root/"work",rd,15,events.append)
            if rc or "AGENTDESK_CODE_REQUIRED" not in events or "AGENTDESK_CODE_SENT" not in events or "AGENTDESK_AUTH_OK" not in events or any("fixture-code" in e or "synthetic-fixture" in e for e in events):
                # The fixture emits only curated messages, never raw PTY output.
                say("PTY_CODE_ROUNDTRIP_FAILED rc="+str(rc)+" required="+str("AGENTDESK_CODE_REQUIRED" in events)+" sent="+str("AGENTDESK_CODE_SENT" in events)+" saved="+str("AGENTDESK_AUTH_OK" in events))
                for event in events:
                    if not event.startswith("https://") and "fixture-code" not in event and "synthetic-fixture" not in event:say(event)
                return 1
            say("GEMINI_MANUAL_PTY_OK");return 0
        finally:
            os.close(rd)
            if wr>=0:os.close(wr)

def stop(*_):
    global STOP
    STOP=True

if __name__=="__main__":
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    raise SystemExit(probe() if "--probe" in sys.argv else run_login())
