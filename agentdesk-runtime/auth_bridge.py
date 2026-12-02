#!/usr/bin/env python3
"""Use the installed Gemini CLI's ACP authentication, not a chat session."""
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

WORK = Path("/opt/agentdesk/auth-work")
HOME = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home())
URL = re.compile(r"https://accounts\.google\.com/[^\s<>\"'\\]+")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
STOP = threading.Event()

def say(text):
    print(text, flush=True)

def credential_present(home=HOME):
    try:
        data = json.loads((home / ".gemini/oauth_creds.json").read_text())
        return isinstance(data, dict) and any(isinstance(data.get(k), str) and data[k].strip() for k in ("access_token", "refresh_token"))
    except (OSError, ValueError, TypeError):
        return False

def auth_method_saved(home=HOME):
    try:
        return json.loads((home / ".gemini/settings.json").read_text())["security"]["auth"]["selectedType"] == "oauth-personal"
    except (OSError, ValueError, KeyError, TypeError):
        return False

def run_auth(command=None, timeout=330, home=HOME, cwd=WORK, probe=False):
    q = queue.Queue()
    env = dict(os.environ)
    # Keep the official Google account method independent of ambient API keys.
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_ACCESS_TOKEN", "NO_BROWSER"):
        env.pop(key, None)
    env.update(GEMINI_CLI_HOME=str(home), HOME=str(home))
    cwd.mkdir(parents=True, exist_ok=True)
    if command is None:
        try:
            help_text=subprocess.run(["gemini","--help"],cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace",timeout=35).stdout
            flag="--acp" if re.search(r"(?<![\w-])--acp\b",help_text) else "--experimental-acp"
            command=["gemini",flag,"--skip-trust"]
            say("Modo de protocolo: "+flag)
        except (OSError,subprocess.SubprocessError):
            say("Nao foi possivel consultar os argumentos da CLI.")
            return 1
    proc = subprocess.Popen(command, cwd=cwd, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, errors="replace", bufsize=1, start_new_session=True)
    def read(stream, kind):
        try:
            for line in stream:
                q.put((kind, line))
        finally:
            q.put((kind, None))
    for stream, kind in ((proc.stdout, "rpc"), (proc.stderr, "err")):
        threading.Thread(target=read, args=(stream, kind), daemon=True).start()
    def send(message):
        proc.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        proc.stdin.flush()
    def request(mid, method, params):
        send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
    deadline = time.monotonic() + timeout
    def expose_urls(line):
        for found in URL.findall(ANSI.sub("", line)):
            say(found.rstrip(").,"))
    def response(mid, limit):
        until = min(deadline, time.monotonic() + limit)
        while not STOP.is_set() and time.monotonic() < until:
            try: kind, line = q.get(timeout=.25)
            except queue.Empty:
                if proc.poll() is not None: raise RuntimeError("A CLI encerrou antes da resposta.")
                continue
            if line is None:
                if kind == "rpc": raise RuntimeError("O canal ACP foi encerrado.")
                continue
            if kind == "err":
                expose_urls(line)
                continue
            try: value = json.loads(line)
            except ValueError:
                expose_urls(line)
                continue
            if not isinstance(value, dict): continue
            if value.get("id") == mid and ("result" in value or "error" in value):
                if "error" in value:
                    err = value["error"]
                    # Do not print raw error data or secrets.
                    code = err.get("code", "desconhecido") if isinstance(err, dict) else "desconhecido"
                    raise RuntimeError("Gemini recusou a operacao ACP (codigo %s)." % code)
                return value.get("result")
            if "method" in value and "id" in value:
                # Authentication should not require file or tool access.
                send({"jsonrpc":"2.0","id":value["id"],"error":{"code":-32601,"message":"Unsupported during authentication"}})
            elif "method" in value:
                # Some CLI versions publish the browser URL as a notification.
                def urls(obj):
                    if isinstance(obj,str): expose_urls(obj)
                    elif isinstance(obj,dict):
                        for v in obj.values(): urls(v)
                    elif isinstance(obj,list):
                        for v in obj: urls(v)
                urls(value.get("params",{}))
        raise RuntimeError("Autorizacao cancelada ou tempo limite atingido.")
    try:
        say("Conectando ao Gemini CLI...")
        request(1, "initialize", {"protocolVersion":1,"clientCapabilities":{},"clientInfo":{"name":"agentdesk","version":"0.3.0"}})
        hello = response(1, 40)
        if not isinstance(hello,dict) or hello.get("protocolVersion")!=1:
            raise RuntimeError("Resposta initialize ACP invalida.")
        methods = hello.get("authMethods",[])
        personal = any(isinstance(x,dict) and x.get("id") == "oauth-personal" for x in methods)
        if probe:
            say("ACP_INIT_OK")
            say("Login pessoal anunciado: "+str(personal))
            return 0
        if not personal:
            raise RuntimeError("A Gemini CLI legada nao anunciou login Google pessoal. Use Antigravity.")
        say("Entre com Google no navegador quando o link aparecer.")
        request(2, "authenticate", {"methodId":"oauth-personal"})
        response(2, timeout)
        # The OAuth result and persistence are separate; wait for official CLI
        # async credential writes before letting the user proceed.
        until = min(deadline, time.monotonic()+15)
        while time.monotonic()<until and not STOP.is_set():
            if credential_present(home) and auth_method_saved(home):
                say("AGENTDESK_AUTH_OK")
                return 0
            time.sleep(.3)
        raise RuntimeError("A CLI confirmou a operacao, mas a credencial Google nao foi encontrada no armazenamento local.")
    except (RuntimeError, OSError, ValueError) as e:
        say(str(e))
        return 1
    finally:
        try: proc.stdin.close()
        except OSError: pass
        try: proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try: os.killpg(proc.pid,signal.SIGTERM)
            except OSError: pass
            try: proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try: os.killpg(proc.pid,signal.SIGKILL)
                except OSError: pass
                proc.wait(timeout=5)

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    raise SystemExit(run_auth(probe='--probe' in sys.argv))
