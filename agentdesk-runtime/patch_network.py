#!/usr/bin/env python3
from pathlib import Path
import shutil
root=Path("AgentDesk")
assets=root/"app/src/main/assets"
src=Path("agentdesk-runtime")
shutil.copy2(src/"account_status.py",assets/"account_status.py")
shutil.copy2(src/"test_account_status.py",root/"tests/test_account_status.py")
p=root/"app/build.gradle"
s=p.read_text()
assert "versionCode 6" in s and "versionName '0.3.1'" in s
p.write_text(s.replace("versionCode 6","versionCode 10").replace("versionName '0.3.1'","versionName '0.3.5'"))
p=assets/"runner.py"
s=p.read_text()
assert '"version": "0.3.1"' in s
s=s.replace('"version": "0.3.1"','"version": "0.3.5"')
s=s.replace("Instale o agente oficial para usar contas Google pessoais.","Antigravity integrada indisponivel. Use Reparar e consulte o diagnostico.")
# Account state is never inferred from the version or successful login exit.
assert "def accounts():" in s
s=s.replace("def accounts():","def accounts(refresh_agy=False):")
s=s.replace("import task_features as tf","import task_features as tf\nimport account_status as account_check")
assert "import account_status as account_check" in s
marker='out["agy"] = {"state":"installed","detail":version[:160]+" | Entre com Google e teste o modelo."}'
assert marker in s
s=s.replace(marker,'out["agy"] = account_check.verify_agy(env=base_env()) if refresh_agy else account_check.cached_status(version)')
assert 'path == "/accounts": data = accounts()' in s
s=s.replace('path == "/accounts": data = accounts()', 'path == "/accounts": data = accounts(refresh_agy=get("refresh")=="1")')
marker='return {"ok":True,"detail":"Antigravity respondeu a uma solicitacao real."}'
assert marker in s
s=s.replace(marker,'account_check.remember_status({"state":"connected","detail":"Resposta real do modelo verificada."})\n                '+marker)
# Keep GitHub's full pagination, normalize records rather than limiting the list.
old='''                raw = simple(["gh", "api", f"repos/{repo}/branches?per_page=100", "--paginate", "--jq", ".[].name"], timeout=60)
                data = {"branches": raw.splitlines()}'''
assert old in s
s=s.replace(old,'''                data = remote_branches(repo)''')
marker="class Coordinator:"
assert marker in s
s=s.replace(marker,'''def remote_branches(repo):
    repo = valid_repo(repo)
    raw = simple(["gh", "api", f"repos/{repo}/branches?per_page=100", "--paginate", "--jq", ".[].name"], timeout=90)
    names = list(dict.fromkeys(x for x in raw.splitlines() if x.strip()))
    return {"branches": names, "count": len(names)}

class Coordinator:''',1)
shutil.copy2(src/"test_branches.py",root/"tests/test_branches.py")
# Do not register a queued job until its state and attachments are persisted.
old='''            self.jobs[job["id"]] = job
            self.events[job["id"]] = threading.Event()
            self.processes[job["id"]] = set()
            self.save(job)
            self.pool.submit(self.execute, job)
            return copy.deepcopy(job)'''
new='''            try:
                self.save(job)
            except Exception as exc:
                shutil.rmtree(folder,ignore_errors=True)
                raise DeskError("Nao foi possivel salvar a tarefa local ("+type(exc).__name__+"). Verifique o armazenamento.") from exc
            self.jobs[job["id"]] = job
            self.events[job["id"]] = threading.Event()
            self.processes[job["id"]] = set()
            try:
                self.pool.submit(self.execute, job)
            except Exception as exc:
                self.jobs.pop(job["id"],None)
                self.events.pop(job["id"],None)
                self.processes.pop(job["id"],None)
                shutil.rmtree(folder,ignore_errors=True)
                raise DeskError("Nao foi possivel enfileirar a tarefa.") from exc
            return copy.deepcopy(job)'''
assert s.count(old)==1
s=s.replace(old,new,1)
shutil.copy2(src/"task_launch_probe.py",assets/"task_launch_probe.py")
shutil.copy2(src/"test_task_launch.py",root/"tests/test_task_launch.py")
p.write_text(s)
p=assets/"index.html"
s=p.read_text()
def rep(a,b):
    global s
    if a not in s:raise RuntimeError("Missing network UI marker: "+a[:150])
    s=s.replace(a,b,1)
rep("Instalando a CLI oficial no ambiente privado. Quando terminar, use Entrar.","A Antigravity já está incluída no APK. O aplicativo verifica e extrai o binário sem download. Se falhar, abra o diagnóstico do motor.")
rep("k==='agy'&&info.state==='missing'?'Instalar':'Entrar'","k==='agy'&&info.state==='missing'?'Reparar':'Entrar'")
rep("Na primeira execução, o aplicativo descompacta seu ambiente e verifica cada agente.","Na primeira execução, o aplicativo descompacta seu ambiente e instala a Antigravity já incluída no APK. Nenhum download adicional é necessário para instalar o agente.")
rep('<input id="auth-response" autocomplete="off" spellcheck="false">','<input id="auth-response" type="password" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false">')
rep("$(\'auth-message\').textContent=a.message||'';", """$('auth-message').textContent=a.message||'';
  if(a.mode==='agy-install'&&!a.active&&a.message&&a.message.includes('falhou')){
   $('auth-message').textContent+=' Abra o diagnóstico do motor para ver o erro.';
  }""")
# Only explicit refresh and completion of the user's login trigger quota lookup.
rep('onclick="loadAccounts()">Verificar','id="verify-accounts" onclick="loadAccounts(true)">Verificar')
rep("async function loadAccounts(){try{lastAccounts=await api('GET','/accounts');drawAccounts()}catch(err){showError(err)}}","""let accountChain=Promise.resolve(),accountChecking=0,verifiedAuthSession=-1,verifiedAuthDetail='';
function loadAccounts(refresh=false){
 accountChecking++;let button=$('verify-accounts');if(button){button.disabled=true;button.textContent='Verificando…'}
 let run=async()=>{
  try{
   lastAccounts=await api('GET','/accounts'+(refresh?'?refresh=1':''));
   drawAccounts();
   if(refresh&&lastAccounts.agy?.state==='connected')refreshModels(false);
   return lastAccounts;
  }catch(err){showError(err);return null}
  finally{accountChecking--;if(button&&!accountChecking){button.disabled=false;button.textContent='Verificar'}}
 };
 accountChain=accountChain.then(run,run);
 return accountChain;
}""")
rep("if(authWasActive&&!a.active&&online){$('auth-response').value='';loadAccounts()}","""if(!a.active&&a.completed&&a.mode==='agy'&&online&&verifiedAuthSession!==a.session){
   verifiedAuthSession=a.session;verifiedAuthDetail='Conferindo a sessao Google salva…';
   (async()=>{let checked=await loadAccounts(true);let current=JSON.parse(NativeDesk.authState('0'));if(current.session===a.session){verifiedAuthDetail=checked?.agy?.state==='connected'?'Conta Google conectada e verificada.':checked?.agy?.detail||'Login ainda nao confirmado. Toque em Verificar.'}})();
  }else if(authWasActive&&!a.active&&online&&a.mode!=='agy'){$('auth-response').value='';loadAccounts()}
  if(a.mode==='agy'&&!a.active&&a.completed&&verifiedAuthSession===a.session)$('auth-message').textContent=verifiedAuthDetail;
""")
rep("Siga a autorização Google da CLI. Se o navegador exibir um código, cole somente esse código no campo de resposta.","Siga a autorização oficial no navegador. Quando a CLI terminar, o aplicativo verificará a sessão em um novo processo. Se o navegador solicitar um código, cole-o apenas enquanto a autorização estiver ativa.")
old='<div class="field"><label>Branch de origem</label><div class="row"><input id="branch" style="flex:1;min-width:100px" value="main" list="branches" autocapitalize="none" spellcheck="false"><datalist id="branches"></datalist><button class="small" onclick="loadBranches()">Branches</button></div></div>'
new='''<div class="field"><div class="row between"><label>Branch de origem</label><button id="branch-refresh" class="small" onclick="loadBranches()">Atualizar</button></div><input id="branch-filter" type="search" placeholder="Filtrar branches (opcional)" oninput="renderBranches()" autocapitalize="none" spellcheck="false"><select id="branch-list" style="width:100%;margin-top:8px;min-width:0" onchange="selectBranch()" aria-label="Todas as branches remotas"><option value="">Carregar branches…</option></select><p id="branch-count" class="sub">Selecione um repositório para listar suas branches.</p><details><summary>Informar branch manualmente</summary><input id="branch" value="main" autocapitalize="none" spellcheck="false" oninput="renderBranches();saveDraft()"></details></div>'''
rep(old,new)
start=s.index("async function loadBranches(){")
end=s.index("function renderRepos()",start)
s=s[:start]+(src/"branch_picker.js").read_text()+"\n"+s[end:]
rep("if(becameOnline)refreshModels(false);","if(becameOnline){refreshModels(false);if($('repo').value.trim())loadBranches();}")
# The task form also refreshes the selected branch after a GitHub login.
rep("if(refresh&&lastAccounts.agy?.state==='connected')refreshModels(false);","if(refresh&&lastAccounts.agy?.state==='connected')refreshModels(false);if(lastAccounts.github?.state==='connected'&&$('repo').value.trim()&&(!loadedBranches.length||refresh))loadBranches();")
# Reset stale requests when changing repository; preserve explicit branch choice
# for draft restoration if the remote still contains it.
rep("$('repo').value=r.name;$('branch').value=r.branch;$('run-repo').value=r.name;loadBranches()","$('repo').value=r.name;$('branch').value=r.branch;$('run-repo').value=r.name;loadBranches();saveDraft()")
# Always show validation errors and launch progress in the form itself.
rep('<p class="sub" style="margin-bottom:0">Sem push automático.', '<div id="launch-status" class="notice hidden" role="status" aria-live="polite" style="margin-top:12px"></div><p class="sub" style="margin-bottom:0">Sem push automático.')
a=s.index("async function createJob(){")
b=s.index("function cls(",a)
s=s[:a]+(src/"task_launch.js").read_text()+"\n"+s[b:]
p.write_text(s)
print("Task launch and confirmation patch 0.3.5 applied.")
