"""Antigravity headless protocol and actionable startup diagnostics."""
import json
import re
import subprocess
from functools import lru_cache

@lru_cache(maxsize=1)
def help_text():
    try:
        p=subprocess.run(["agy","--help"],stdin=subprocess.DEVNULL,capture_output=True,text=True,errors="replace",timeout=15)
        return p.stdout+"\n"+p.stderr
    except (OSError,subprocess.SubprocessError):
        return ""

def command(agent,prompt,read_only,attachments=None,timeout="20m"):
    help=help_text()
    args=["agy"]
    if "--no-server" in help: args+=["--no-server"]
    args+=["-p",prompt,"--output-format","stream-json" if "stream-json" in help else "json","--mode","plan" if read_only else "accept-edits"]
    if "--print-timeout" in help: args+=["--print-timeout",timeout]
    if agent.get("model"): args+=["--model",agent["model"]]
    if agent.get("effort"): args+=["--effort",agent["effort"]]
    if attachments: args+=["--add-dir",str(attachments)]
    return args

def envelope(evt):
    if not isinstance(evt,dict):return None
    result=evt.get("result") if evt.get("event")=="result" else evt
    return result if isinstance(result,dict) and isinstance(result.get("status"),str) else None

def events(line):
    try:evt=json.loads(line)
    except ValueError:return []
    if not isinstance(evt,dict):return []
    if evt.get("event")=="init":return [("status","Antigravity iniciou a sessão.")]
    step=evt.get("step_update")
    if evt.get("event")=="step_update" and isinstance(step,dict):
        if step.get("step_type")=="agent_response" and isinstance(step.get("text_delta"),str) and step["text_delta"]:
            return [("delta",step["text_delta"])]
        if step.get("step_type")=="tool" and step.get("state")=="ACTIVE":
            return [("status","Antigravity executando ferramenta.")]
    result=envelope(evt)
    if result and evt.get("event")!="result" and result.get("status")=="SUCCESS" and isinstance(result.get("response"),str):
        return [("message",result["response"])]
    return []

def result_from(raw):
    try:
        full=envelope(json.loads(raw))
        if full:return full
    except ValueError:pass
    for line in reversed(raw.splitlines()):
        try:result=envelope(json.loads(line))
        except ValueError:continue
        if result:return result
    return {}

def detail(raw):
    result=result_from(raw)
    msg=str(result.get("error") or raw).lower()
    checks=[
      (r"invalid model|unknown model|not recognized|invalid.*effort","Modelo ou esforço não aceito pela CLI. Atualize o catálogo ou selecione o padrão."),
      (r"authentication required|unauthenticated|not logged in|invalid_grant|login required|\b401\b","Sessão Google inválida. Entre novamente em Conexões."),
      (r"quota|resource_exhausted|rate limit|\b429\b","Limite de uso do Google atingido."),
      (r"permission_denied|forbidden|\b403\b|not eligible","Google recusou acesso à conta ou ao modelo."),
      (r"keyring|keychain|secret service|dbus|d-bus","Falha no armazenamento de credenciais da CLI."),
      (r"unknown flag|unknown option|flag provided but not defined","Opção incompatível com a versão da CLI."),
      (r"deadline|timeout|timed out|no such host|connection refused|network|dns","Falha de rede ou tempo limite."),
      (r"sandbox|operation not permitted|ptrace|seccomp|permission denied","Falha de permissão ou compatibilidade do ambiente Android/PRoot."),
    ]
    for pattern,message in checks:
        if re.search(pattern,msg):return message
    status=result.get("status")
    if status in {"CANCELED","INTERRUPTED","INVALID","WAITING","RUNNING"}:return "Antigravity terminou com estado "+status+"."
    return "Antigravity não concluiu uma resposta. Consulte o log da tarefa."

def answer(raw):
    result=result_from(raw)
    if result.get("status")=="SUCCESS" and isinstance(result.get("response"),str) and result["response"].strip():
        return result["response"]
    raise ValueError(detail(raw))
