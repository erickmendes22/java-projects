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
s=gradle.read_text().replace("targetSdk 35","targetSdk 28").replace("versionCode 1","versionCode 3").replace("versionName '0.1.0'","versionName '0.2.1'")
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
s=runner.read_text().replace('"version": "0.1.0"','"version": "0.2.1"').replace('AgentDesk/0.1','AgentDesk/0.2')
# Report the presence of a saved OAuth credential without claiming that
# a model request or token refresh was tested.
marker = 'if out["gemini"]["state"] == "installed": out["gemini"]["detail"] += " | Login validado somente ao executar uma tarefa."'
assert marker in s
s = s.replace(marker, '''if out["gemini"]["state"] == "installed":
        try:
            saved = json.loads((Path.home() / ".gemini" / "oauth_creds.json").read_text())
            if saved.get("refresh_token") or saved.get("access_token"):
                out["gemini"] = {"state": "saved", "detail": "Credencial Google salva. O acesso ao modelo sera validado na primeira tarefa."}
            else:
                out["gemini"]["detail"] += " | Entre com sua conta Google."
        except (OSError, ValueError, AttributeError):
            out["gemini"]["detail"] += " | Entre com sua conta Google."''')
runner.write_text(s)

p=assets/"index.html"
s=p.read_text()
a=s.index('<div class="card"><div class="row between"><h2 style="margin:0">Motor local Android</h2>')
b=s.index('<div class="card"><div class="row between"><h2 style="margin:0">Contas dos agentes</h2>',a)
s=s[:a]+"""<div class="card"><div class="row between"><h2 style="margin:0">Ambiente integrado</h2><span class="pill" id="runtime-state">Desligado</span></div><p class="muted">Linux, Git, Node.js, Codex e Gemini executados no espaço privado do AgentDesk. Não exige instalar ou configurar Termux.</p><button id="runtime-start" class="primary full" onclick="native('start')">Preparar e iniciar</button><button id="runtime-stop" class="full ghost hidden" style="margin-top:8px" onclick="native('stop')">Parar ambiente</button><div id="runtime-progress" class="progress hidden"><span style="width:65%"></span></div><div class="detail" style="margin-top:12px" id="runtime-result"></div><details style="margin-top:14px"><summary>Diagnóstico do motor</summary><pre id="runtime-log" class="log">Nenhum log.</pre><div class="row"><button class="small" onclick="copyText(document.getElementById('runtime-log').textContent)">Copiar log</button><button class="small" onclick="native('diagnostics')">Exportar diagnóstico</button></div></details><div class="notice">Na primeira execução, o aplicativo descompacta seu ambiente e verifica cada agente. Mantenha espaço livre no celular. O motor usa uma notificação durante o trabalho.</div></div>
<div id="auth-panel" class="card hidden"><div class="row between"><h2 id="auth-title" style="margin:0">Autorização</h2><button class="small ghost" onclick="native('auth-close')">Encerrar</button></div><p id="auth-message" class="muted"></p><p id="auth-help" class="notice"></p><button id="auth-browser" class="primary full hidden" onclick="native('auth-browser')">Abrir autorização oficial no navegador</button><button id="auth-copy-link" class="full ghost hidden" style="margin-top:7px" onclick="native(\'auth-copy-url\')">Copiar link oficial</button><div id="auth-terminal" style="height:335px;overflow:hidden;margin:12px 0;background:#0b111a;border-radius:8px;padding:6px"></div><div class="row"><button class="small" onclick="authSend(String.fromCharCode(27)+'[A')">↑</button><button class="small" onclick="authSend(String.fromCharCode(27)+'[B')">↓</button><button class="small" onclick="authSend(String.fromCharCode(13))">Confirmar</button><button class="small" onclick="authSend(String.fromCharCode(3))">Cancelar</button></div><div class="field"><label>Código ou resposta de autorização (somente se solicitado pela CLI)</label><input id="auth-response" autocomplete="off" spellcheck="false"></div><button class="full" onclick="authSend(document.getElementById('auth-response').value+String.fromCharCode(13));document.getElementById('auth-response').value=''">Enviar resposta</button><p class="sub">A autenticação é realizada pela CLI oficial. Não informe senhas aqui. Use o navegador para entrar na sua conta.</p></div>"""+s[b:]
s=s.replace("O sandbox Linux pode falhar no PRoot.","O sandbox Linux pode falhar no ambiente PRoot.")
s=s.replace("No primeiro login, o CLI oficial pode abrir o navegador ou exibir código/link de autorização. Escolha “Login with Google” para Gemini. O Gemini instalado não significa que o login foi concluído.","""Escolha Entrar para iniciar a autorização oficial no navegador. Depois de entrar, volte ao AgentDesk e toque em Verificar. Se o Gemini continuar aberto após o login, toque em Encerrar e Verificar. <div style="margin-top:9px" class="col"><button class="small ghost" onclick="native(\'codex-device\')">Codex: usar código de dispositivo</button><button class="small ghost" onclick="native(\'codex-security\')">Codex: segurança da conta ChatGPT</button><button class="small ghost" onclick="native(\'gemini-manual\')">Gemini: autorização manual (alternativa)</button></div>""")
s=s.replace("<script>\n'use strict';",'<!--AGENTDESK_XTERM_CSS--><!--AGENTDESK_XTERM_JS--><script>\n\'use strict\';')
assert '<!--AGENTDESK_XTERM_JS-->' in s
a=s.index("function runtimeState(){")
b=s.index("function tab(",a)
s=s[:a]+"""function runtimeState(){if(!window.NativeDesk)return;try{let s=JSON.parse(NativeDesk.state());let busy=s.phase==='preparing'||s.phase==='starting';let running=s.phase==='online';$('runtime-state').textContent=online?'Ativo':({idle:'Desligado',preparing:'Preparando',starting:'Verificando',online:'Conectando',failed:'Falhou'})[s.phase]||'Não verificado';$('runtime-result').textContent=s.result||'';$('runtime-log').textContent=s.log||'Nenhum log.';$('runtime-start').disabled=busy||running;$('runtime-start').textContent=busy?'Preparando…':s.installed?'Iniciar ambiente':'Preparar e iniciar';$('runtime-stop').classList.toggle('hidden',!busy&&!running);$('runtime-progress').classList.toggle('hidden',!busy);$('runtime-state').className='pill'+(s.phase==='failed'?' bad':running?' good':'');}catch{}}
let authTerm=null,authSession=-1,authOffset=0,authProvider='',authWasActive=false;
function authSend(text){if(window.NativeDesk)NativeDesk.authInput(btoa(String.fromCharCode(...new TextEncoder().encode(text))))}
function authPoll(){if(!window.NativeDesk||activeTab!=='connect')return;try{let a=JSON.parse(NativeDesk.authState(String(authOffset)));if(!a.provider)return;if(a.session!==authSession){authSession=a.session;authOffset=0;authProvider=a.provider;$('auth-panel').classList.remove('hidden');$('auth-title').textContent='Autorização · '+({codex:'ChatGPT / Codex',gemini:'Gemini',github:'GitHub'})[a.provider];if(authTerm){authTerm.dispose();authTerm=null}let container=$('auth-terminal');container.innerHTML='';if(typeof window.Terminal==='function'){authTerm=new window.Terminal({cols:52,rows:20,scrollback:1500,fontSize:11,convertEol:false,theme:{background:'#0b111a',foreground:'#e2ebf6',cursor:'#7fe8c4'}});authTerm.open(container);authTerm.onData(authSend)}else{let pre=document.createElement('pre');pre.id='auth-fallback';pre.className='log';container.appendChild(pre)}a=JSON.parse(NativeDesk.authState('0'));}
$('auth-message').textContent=a.message||'';$('auth-help').textContent=a.mode==='codex-device'?'O login por dispositivo exige autorização em ChatGPT → Configurações → Segurança (ou pelo administrador do workspace). Use o código exibido apenas no site oficial.':a.mode==='gemini-manual'?'Escolha Login with Google. Se o Google pedir um código de autorização, cole o código no campo abaixo, nunca a senha.':a.provider==='gemini'?'Escolha Login with Google e confirme. Abra o navegador quando aparecer o link. Volte após a confirmação; se a CLI continuar aberta, encerre a sessão e toque em Verificar.':a.provider==='codex'?'O login abre o fluxo padrão do Codex. Mantenha o motor ativo enquanto autoriza no navegador; o retorno é local no próprio celular.':'Autorize o GitHub no navegador usando o código exibido.';$('auth-browser').classList.toggle('hidden',!a.url||!a.active);$('auth-copy-link').classList.toggle('hidden',!a.url||!a.active);if(a.data){let data=Uint8Array.from(atob(a.data),x=>x.charCodeAt(0));if(authTerm)authTerm.write(data);else if($('auth-fallback')){let full=JSON.parse(NativeDesk.authState('0'));let plain=new TextDecoder().decode(Uint8Array.from(atob(full.data),x=>x.charCodeAt(0)));$('auth-fallback').textContent=plain.replace(/\\x1b\\][^\\x07]*(?:\\x07|\\x1b\\\\)/g,'').replace(/\\x1b\\[[0-?]*[ -/]*[@-~]/g,'').replace(/\\x1b[@-_]/g,'');}authOffset=a.offset}if(authWasActive&&!a.active&&online)loadAccounts();authWasActive=a.active;}catch{}}
"""+s[b:]
s=s.replace("drawWorkers();drawAccounts();poll();setInterval(poll,3500);","drawWorkers();drawAccounts();poll();setInterval(poll,1800);setInterval(authPoll,650);")
s=s.replace("installed:'Instalado · verificar login',","installed:'Instalado · verificar login',saved:'Credencial salva · testar acesso',")
p.write_text(s)
print("Patch standalone auth 0.2.1 applied.")
