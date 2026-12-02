"""Verify official CLI account state without reading or exporting OAuth credentials."""
import json
import os
import re
import shutil
import subprocess
import threading
import time

_LOCK = threading.RLock()
_CACHE = None

def result(state, detail):
    return {"state":state,"detail":detail}

def classify_usage(rc, stdout, stderr):
    try:
        value=json.loads(stdout)
    except (ValueError,TypeError):
        value={}
    if not isinstance(value,dict):value={}
    # Success must include actual quota data returned by the official command,
    # not a model answer, installed version, or exit code alone.
    command=value.get("command")
    data=command.get("data") if isinstance(command,dict) else None
    if rc==0 and value.get("status")=="SUCCESS" and isinstance(data,dict) and isinstance(data.get("groups"),list) and data["groups"]:
        return result("connected","Conta Google confirmada pela consulta oficial de uso.")
    # Error text is inspected in memory, never shown or persisted verbatim.
    error=(str(value.get("error",""))+" "+stderr+" "+stdout[:16000]).lower()
    if re.search(r"not eligible|eligibility|verify your account|account verification",error):
        return result("check","O Google exige elegibilidade ou verificacao adicional da conta.")
    if re.search(r"authentication required|unauthenticated|not logged in|invalid_grant|sign in|log in|login required|\b401\b",error):
        return result("check","A CLI nao encontrou uma sessao Google valida. Entre novamente.")
    if re.search(r"keyring|keychain|secret service|d-bus|dbus",error):
        return result("check","A CLI encontrou um erro no armazenamento local de credenciais.")
    if re.search(r"permission_denied|forbidden|\b403\b",error):
        return result("check","O Google recusou a consulta de uso desta conta.")
    if re.search(r"429|resource_exhausted|rate limit",error):
        return result("check","Consulta de uso limitada pelo Google. Tente novamente mais tarde.")
    if re.search(r"no such host|could not resolve|network|connection|deadline|timeout|dns",error):
        return result("check","Nao foi possivel consultar o Google pela rede.")
    return result("check","A CLI nao retornou dados de uso validos. Login ainda nao confirmado.")

def cached_status(version):
    with _LOCK:
        if _CACHE is not None:
            return dict(_CACHE)
    return result("installed",version[:80]+" | Toque em Verificar para confirmar a sessao Google.")

def remember_status(value):
    global _CACHE
    with _LOCK:
        _CACHE=dict(value)
    return dict(value)

def verify_agy(env=None,command=None,cwd="/opt/agentdesk/auth-work"):
    if command is None and not shutil.which("agy"):
        return remember_status(result("missing","Antigravity integrada indisponivel. Use Reparar."))
    # This command is read-only, not a model prompt. Invoke only in response
    # to a user-triggered login or explicit account refresh.
    args=command or ["agy","-p","/usage","--output-format","json","--print-timeout","30s"]
    try:
        p=subprocess.run(args,cwd=cwd,env=env or os.environ.copy(),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE,text=True,errors="replace",timeout=40)
        return remember_status(classify_usage(p.returncode,p.stdout,p.stderr))
    except subprocess.TimeoutExpired:
        return remember_status(result("check","Tempo limite consultando a conta Google."))
    except OSError:
        return remember_status(result("check","Nao foi possivel iniciar a consulta oficial da Antigravity."))
