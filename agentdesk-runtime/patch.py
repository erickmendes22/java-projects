#!/usr/bin/env python3
from pathlib import Path
import shutil
import re

root=Path("AgentDesk")
src=Path("agentdesk-runtime")
java=root/"app/src/main/java/com/agentdesk/mobile"
for name in ("MainActivity.java","RuntimeService.java"): shutil.copy2(src/name,java/name)
(java/"TermuxResult.java").unlink(missing_ok=True)
assets=root/"app/src/main/assets"
shutil.copy2(src/"auth_bridge.py",assets/"auth_bridge.py")
shutil.copy2(src/"test_auth_bridge.py",root/"tests/test_auth_bridge.py")
(assets/"setup.sh").unlink(missing_ok=True)

manifest=root/"app/src/main/AndroidManifest.xml"
manifest.write_text("""<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET"/>
    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>
    <uses-permission android:name="android.permission.WAKE_LOCK"/>
    <application android:label="AgentDesk" android:icon="@drawable/ic_launcher" android:theme="@style/AppTheme" android:allowBackup="false" android:usesCleartextTraffic="true" android:supportsRtl="true">
        <activity android:name=".MainActivity" android:exported="true" android:configChanges="orientation|screenSize" android:windowSoftInputMode="adjustResize">
            <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
        </activity>
        <service android:name=".RuntimeService" android:exported="false" android:stopWithTask="false"/>
    </application>
</manifest>
""")
# Sideload-only compatibility: Android target 29+ blocks execve of files extracted
# to the application's own writable data directory. Keep native guest execution
# unprivileged and app-private; this is not a Google Play distribution.
gradle=root/"app/build.gradle"
s=gradle.read_text().replace("targetSdk 35","targetSdk 28").replace("versionCode 1","versionCode 4").replace("versionName '0.1.0'","versionName '0.2.2'")
s=s.replace("minSdk 26","minSdk 26\n        testInstrumentationRunner 'androidx.test.runner.AndroidJUnitRunner'")
s=s.replace("buildTypes {","androidResources { noCompress += ['zip'] }\n    lint { disable 'ExpiredTargetSdkVersion' }\n    buildTypes {")
s+="\ndependencies {\n    androidTestImplementation 'androidx.test:runner:1.6.2'\n    androidTestImplementation 'androidx.test.ext:junit:1.2.1'\n    androidTestImplementation 'androidx.test:core:1.6.1'\n}\n"
gradle.write_text(s)
props=root/"gradle.properties"
props.write_text(props.read_text()+"\nandroid.useAndroidX=true\n")
testpath=root/"app/src/androidTest/java/com/agentdesk/mobile"
testpath.mkdir(parents=True,exist_ok=True)
shutil.copy2(src/"RuntimeSmokeTest.java",testpath/"RuntimeSmokeTest.java")
runner=assets/"runner.py"
s=runner.read_text().replace('"version": "0.1.0"','"version": "0.2.2"').replace('AgentDesk/0.1','AgentDesk/0.2')
# Use the same explicitly configured home for the CLI and coordinator.
marker = 'if out["gemini"]["state"] == "installed": out["gemini"]["detail"] += " | Login validado somente ao executar uma tarefa."'
assert marker in s
s=s.replace(marker, '''if out["gemini"]["state"] == "installed":
        home = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home())
        try:
            cfg = json.loads((home / ".gemini/settings.json").read_text())
            selected = cfg.get("security", {}).get("auth", {}).get("selectedType")
            saved = json.loads((home / ".gemini/oauth_creds.json").read_text())
            has_token = isinstance(saved, dict) and any(isinstance(saved.get(k), str) and saved[k].strip() for k in ("refresh_token", "access_token"))
            if has_token and selected == "oauth-personal":
                out["gemini"] = {"state": "saved", "detail": "Login Google salvo. Teste o acesso ao modelo antes de trabalhar."}
            elif has_token:
                out["gemini"] = {"state": "check", "detail": "Credencial encontrada, mas o metodo Google nao esta selecionado."}
            else:
                out["gemini"]["detail"] += " | Autorizacao Google ainda nao concluida."
        except (OSError, ValueError, AttributeError, TypeError):
            out["gemini"]["detail"] += " | Autorizacao Google ainda nao concluida."''')
# The selected repository is already explicitly approved and cloned by the
# coordinator. Trust only the invocation's current directory, never globally.
s=s.replace('args = ["gemini", "--output-format", "stream-json"', 'args = ["gemini", "--skip-trust", "--output-format", "stream-json"')
s=s.replace('def mcp_list():', '''def test_gemini():
    home = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home())
    try:
        cfg = json.loads((home / ".gemini/settings.json").read_text())
        creds = json.loads((home / ".gemini/oauth_creds.json").read_text())
        if cfg["security"]["auth"]["selectedType"] != "oauth-personal" or not any(isinstance(creds.get(k), str) and creds[k].strip() for k in ("refresh_token", "access_token")):
            return {"ok": False, "detail": "Conecte primeiro sua conta Google."}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {"ok": False, "detail": "Conecte primeiro sua conta Google."}
    env = base_env()
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_ACCESS_TOKEN"):
        env.pop(key, None)
    env["NO_BROWSER"] = "true"
    try:
        raw = simple(["gemini", "--skip-trust", "--approval-mode", "plan", "--output-format", "json", "--prompt", "Responda somente OK, sem usar ferramentas ou arquivos."], cwd="/opt/agentdesk/auth-work", env=env, timeout=70)
        answer = json.loads(raw)
        if isinstance(answer, dict) and answer.get("response") and not answer.get("error"):
            return {"ok": True, "detail": "Gemini respondeu a uma solicitacao real."}
        return {"ok": False, "detail": "A CLI nao retornou uma resposta de modelo valida."}
    except (DeskError, ValueError, TypeError) as exc:
        msg = str(exc).lower()
        if "429" in msg or "quota" in msg or "resource_exhausted" in msg:
            detail = "Limite de uso do Gemini atingido."
        elif "403" in msg or "permission_denied" in msg:
            detail = "A conta nao tem permissao para este modelo ou projeto."
        elif "401" in msg or "unauthenticated" in msg or "authentication" in msg:
            detail = "O Gemini recusou a autenticacao. Reconecte sua conta."
        elif "timed out" in msg:
            detail = "O teste do Gemini atingiu o tempo limite."
        else:
            detail = "Falha na chamada real do modelo. Verifique a rede e a conta."
        return {"ok": False, "detail": detail}

def mcp_list():''')
s=s.replace('elif method == "GET" and path == "/repos":', '''elif method == "POST" and path == "/accounts/test-gemini":
                with c.lock:
                    if any(j["status"] in ACTIVE for j in c.jobs.values()): raise DeskError("Aguarde as tarefas em andamento.")
                data = test_gemini()
            elif method == "GET" and path == "/repos":''')
runner.write_text(s)

p=assets/"index.html"
s=p.read_text()
a=s.index('<div class="card"><div class="row between"><h2 style="margin:0">Motor local Android</h2>')
b=s.index('<div class="card"><div class="row between"><h2 style="margin:0">Contas dos agentes</h2>',a)
s=s[:a]+"""<div class="card"><div class="row between"><h2 style="margin:0">Ambiente integrado</h2><span class="pill" id="runtime-state">Desligado</span></div><p class="muted">Linux, Git, Node.js, Codex e Gemini executados no espaço privado do AgentDesk. Não exige instalar ou configurar Termux.</p><button id="runtime-start" class="primary full" onclick="native('start')">Preparar e iniciar</button><button id="runtime-stop" class="full ghost hidden" style="margin-top:8px" onclick="native('stop')">Parar ambiente</button><div id="runtime-progress" class="progress hidden"><span style="width:65%"></span></div><div class="detail" style="margin-top:12px" id="runtime-result"></div><details style="margin-top:14px"><summary>Diagnóstico do motor</summary><pre id="runtime-log" class="log">Nenhum log.</pre><div class="row"><button class="small" onclick="copyText(document.getElementById('runtime-log').textContent)">Copiar log</button><button class="small" onclick="native('diagnostics')">Exportar diagnóstico</button></div></details><div class="notice">Na primeira execução, o aplicativo descompacta seu ambiente e verifica cada agente. Mantenha espaço livre no celular. O motor usa uma notificação durante o trabalho.</div></div>
<div id="auth-panel" class="card hidden"><div class="row between"><h2 id="auth-title" style="margin:0">Autorização</h2><button class="small ghost" id="auth-close-btn" onclick="native('auth-close')">Encerrar</button></div><p id="auth-message" class="muted"></p><p id="auth-help" class="notice"></p><button id="auth-browser" class="primary full hidden" onclick="native('auth-browser')">Abrir autorização oficial no navegador</button><button id="auth-copy-link" class="full ghost hidden" style="margin-top:7px" onclick="native(\'auth-copy-url\')">Copiar link oficial</button><div id="auth-cli-controls"><div id="auth-terminal" style="height:335px;overflow:hidden;margin:12px 0;background:#0b111a;border-radius:8px;padding:6px"></div><div class="row"><button class="small" onclick="authSend(String.fromCharCode(27)+'[A')">↑</button><button class="small" onclick="authSend(String.fromCharCode(27)+'[B')">↓</button><button class="small" onclick="authSend(String.fromCharCode(13))">Confirmar</button><button class="small" onclick="authSend(String.fromCharCode(3))">Cancelar</button></div><div class="field"><label>Código ou resposta de autorização (somente se solicitado pela CLI)</label><input id="auth-response" autocomplete="off" spellcheck="false"></div><button class="full" onclick="authSend(document.getElementById('auth-response').value+String.fromCharCode(13));document.getElementById('auth-response').value=''">Enviar resposta</button></div><details id="auth-acp-details" class="hidden" style="margin-top:12px"><summary>Detalhes do login</summary><pre id="auth-acp-log" class="log"></pre></details><p class="sub">A autenticação é realizada pela CLI oficial. Não informe senhas aqui. Use o navegador para entrar na sua conta.</p></div>"""+s[b:]
s=s.replace("O sandbox Linux pode falhar no PRoot.","O sandbox Linux pode falhar no ambiente PRoot.")
s=s.replace("No primeiro login, o CLI oficial pode abrir o navegador ou exibir código/link de autorização. Escolha “Login with Google” para Gemini. O Gemini instalado não significa que o login foi concluído.","""Escolha Entrar para iniciar a autorização oficial no navegador. O login será finalizado automaticamente. Volte ao AgentDesk depois da autorização. Se quiser trocar de conta durante uma autorização, toque em Entrar na outra conta. <div style="margin-top:9px" class="col"><button class="small ghost" onclick="native(\'codex-device\')">Codex: usar código de dispositivo</button><button class="small ghost" onclick="native(\'codex-security\')">Codex: segurança da conta ChatGPT</button><button class="small ghost" onclick="native(\'gemini-manual\')">Gemini: autorização manual (alternativa)</button><button class="small ghost" id="gemini-test" onclick="testGemini()">Testar conexão Gemini</button><p class="muted" id="gemini-test-result"></p></div>""")
s=s.replace("<script>\n'use strict';",'<!--AGENTDESK_XTERM_CSS--><!--AGENTDESK_XTERM_JS--><script>\n\'use strict\';')
assert '<!--AGENTDESK_XTERM_JS-->' in s
a=s.index("function runtimeState(){")
b=s.index("function tab(",a)
s=s[:a]+"""function runtimeState(){if(!window.NativeDesk)return;try{let s=JSON.parse(NativeDesk.state());let busy=s.phase==='preparing'||s.phase==='starting';let running=s.phase==='online';$('runtime-state').textContent=online?'Ativo':({idle:'Desligado',preparing:'Preparando',starting:'Verificando',online:'Conectando',failed:'Falhou'})[s.phase]||'Não verificado';$('runtime-result').textContent=s.result||'';$('runtime-log').textContent=s.log||'Nenhum log.';$('runtime-start').disabled=busy||running;$('runtime-start').textContent=busy?'Preparando…':s.installed?'Iniciar ambiente':'Preparar e iniciar';$('runtime-stop').classList.toggle('hidden',!busy&&!running);$('runtime-progress').classList.toggle('hidden',!busy);$('runtime-state').className='pill'+(s.phase==='failed'?' bad':running?' good':'');}catch{}}
let authTerm=null,authSession=-1,authOffset=0,authWasActive=false,authKind='',geminiTesting=false;
function authSend(text){if(window.NativeDesk&&authKind!=='gemini')NativeDesk.authInput(btoa(String.fromCharCode(...new TextEncoder().encode(text))))}
function authPoll(){
 if(!window.NativeDesk||activeTab!=='connect')return;
 try{
  let a=JSON.parse(NativeDesk.authState(String(authOffset)));
  if(!a.provider)return;
  if(a.session!==authSession){
   if(authSession!==-1&&online)loadAccounts();
   authSession=a.session;authOffset=0;authKind=a.mode;
   $('auth-panel').classList.remove('hidden');
   $('auth-title').textContent='Autorização · '+({codex:'ChatGPT / Codex',gemini:'Gemini',github:'GitHub'})[a.provider];
   $('auth-response').value='';$('auth-acp-log').textContent='';
   if(authTerm){authTerm.dispose();authTerm=null}
   let container=$('auth-terminal');container.innerHTML='';
   if(a.mode!=='gemini'){
    if(typeof window.Terminal==='function'){authTerm=new window.Terminal({cols:52,rows:20,scrollback:1500,fontSize:11,convertEol:false,theme:{background:'#0b111a',foreground:'#e2ebf6',cursor:'#7fe8c4'}});authTerm.open(container);authTerm.onData(authSend)}
    else{let pre=document.createElement('pre');pre.id='auth-fallback';pre.className='log';container.appendChild(pre)}
   }
   a=JSON.parse(NativeDesk.authState('0'));
  }
  $('auth-message').textContent=a.message||'';
  $('auth-close-btn').textContent=a.active?'Cancelar':'Fechar';
  $('auth-close-btn').onclick=()=>{if(a.active)native('auth-close');else $('auth-panel').classList.add('hidden')};
  $('auth-close-btn').disabled=!!a.stopping;
  $('auth-help').textContent=a.mode==='gemini'?'Autorize a conta Google no navegador. O Gemini confirmará a conclusão automaticamente; não é necessário digitar comandos.':a.mode==='gemini-manual'?'Escolha Login with Google. Cole somente o código de autorização solicitado, nunca a senha.':a.mode==='codex-device'?'Use o código exibido apenas no site oficial. A conta precisa permitir autenticação por dispositivo.':a.provider==='codex'?'Mantenha o motor ativo enquanto autoriza no navegador.':'Autorize o GitHub no navegador usando o código exibido.';
  $('auth-browser').classList.toggle('hidden',!a.url||!a.active);
  $('auth-copy-link').classList.toggle('hidden',!a.url||!a.active);
  $('auth-cli-controls').classList.toggle('hidden',a.mode==='gemini'||!a.active);
  $('auth-acp-details').classList.toggle('hidden',a.mode!=='gemini');
  if(a.data){
   let data=Uint8Array.from(atob(a.data),x=>x.charCodeAt(0));
   if(authTerm)authTerm.write(data);
   else{
    let full=JSON.parse(NativeDesk.authState('0'));
    let plain=new TextDecoder().decode(Uint8Array.from(atob(full.data),x=>x.charCodeAt(0))).replace(/\\x1b\\][^\\x07]*(?:\\x07|\\x1b\\\\)/g,'').replace(/\\x1b\\[[0-?]*[ -/]*[@-~]/g,'').replace(/\\x1b[@-_]/g,'');
    if(a.mode==='gemini')$('auth-acp-log').textContent=plain.replace(/https:\\/\\/accounts\\.google\\.com\\/\\S+/g,'[link oficial disponível no botão]').replace(/AGENTDESK_AUTH_OK/g,'Autorização confirmada');
    else if($('auth-fallback'))$('auth-fallback').textContent=plain;
   }
   authOffset=a.offset;
  }
  if(authWasActive&&!a.active&&online){$('auth-response').value='';loadAccounts()}
  authWasActive=a.active;
 }catch{}
}
async function testGemini(){
 if(geminiTesting)return;
 let a=window.NativeDesk?JSON.parse(NativeDesk.authState('0')):{};
 if(a.active){flash('Conclua ou cancele a autorização antes do teste.');return}
 if(!confirm('Enviar uma mensagem curta de teste ao Gemini? Isso pode consumir uma pequena parte da sua cota.'))return;
 geminiTesting=true;$('gemini-test').disabled=true;$('gemini-test-result').textContent='Testando o modelo real…';
 try{let r=await api('POST','/accounts/test-gemini',{});$('gemini-test-result').textContent=(r.ok?'Conectado: ':'Falha: ')+r.detail;if(r.ok){await loadAccounts();lastAccounts.gemini={state:'connected',detail:'Login Google e resposta do modelo verificados.'};drawAccounts()}}catch(err){$('gemini-test-result').textContent='Falha no teste: '+String(err.message||err)}
 finally{geminiTesting=false;$('gemini-test').disabled=false}
}
"""+s[b:]
s=s.replace("drawWorkers();drawAccounts();poll();setInterval(poll,3500);","drawWorkers();drawAccounts();poll();setInterval(poll,1800);setInterval(authPoll,650);")
s=s.replace("installed:'Instalado · verificar login',","installed:'Instalado · verificar login',saved:'Credencial salva · testar acesso',")
p.write_text(s)
print("Patch standalone auth 0.2.2 applied.")
