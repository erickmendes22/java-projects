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
p.write_text(s.replace("versionCode 6","versionCode 8").replace("versionName '0.3.1'","versionName '0.3.3'"))
p=assets/"runner.py"
s=p.read_text()
assert '"version": "0.3.1"' in s
s=s.replace('"version": "0.3.1"','"version": "0.3.3"')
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
rep("async function loadAccounts(){try{lastAccounts=await api('GET','/accounts');drawAccounts()}catch(err){showError(err)}}","""let accountLoading=false,accountPendingRefresh=false,verifiedAuthSession=-1,verifiedAuthDetail='';
async function loadAccounts(refresh=false){
 if(accountLoading){accountPendingRefresh=accountPendingRefresh||refresh;return}
 accountLoading=true;let button=$('verify-accounts');if(button){button.disabled=true;button.textContent='Verificando…'}
 try{
  lastAccounts=await api('GET','/accounts'+(refresh?'?refresh=1':''));
  drawAccounts();
  if(refresh&&lastAccounts.agy?.state==='connected')refreshModels(false);
 }catch(err){showError(err)}
 finally{accountLoading=false;if(button){button.disabled=false;button.textContent='Verificar'}if(accountPendingRefresh){accountPendingRefresh=false;loadAccounts(true)}}
}""")
rep("if(authWasActive&&!a.active&&online){$('auth-response').value='';loadAccounts()}","""if(!a.active&&a.completed&&a.mode==='agy'&&online&&verifiedAuthSession!==a.session){
   verifiedAuthSession=a.session;verifiedAuthDetail='Conferindo a sessao Google salva…';
   (async()=>{await loadAccounts(true);let current=JSON.parse(NativeDesk.authState('0'));if(current.session===a.session){verifiedAuthDetail=lastAccounts.agy?.state==='connected'?'Conta Google conectada e verificada.':lastAccounts.agy?.detail||'Login ainda nao confirmado. Toque em Verificar.'}})();
  }else if(authWasActive&&!a.active&&online&&a.mode!=='agy'){$('auth-response').value='';loadAccounts()}
  if(a.mode==='agy'&&!a.active&&a.completed&&verifiedAuthSession===a.session)$('auth-message').textContent=verifiedAuthDetail;
""")
rep("Siga a autorização Google da CLI. Se o navegador exibir um código, cole somente esse código no campo de resposta.","Siga a autorização oficial no navegador. Quando a CLI terminar, o aplicativo verificará a sessão em um novo processo. Se o navegador solicitar um código, cole-o apenas enquanto a autorização estiver ativa.")
p.write_text(s)
print("Integrated account verification patch 0.3.3 applied.")
