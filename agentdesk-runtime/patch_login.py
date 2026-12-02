#!/usr/bin/env python3
"""Apply the Gemini OAuth code UI after the 0.3.0 feature patch."""
from pathlib import Path
import shutil
root=Path("AgentDesk")
assets=root/"app/src/main/assets"
src=Path("agentdesk-runtime")
shutil.copy2(src/"gemini_login.py",assets/"gemini_login.py")
shutil.copy2(src/"test_gemini_login.py",root/"tests/test_gemini_login.py")
p=root/"app/build.gradle"
s=p.read_text()
assert "versionCode 5" in s and "versionName '0.3.0'" in s
p.write_text(s.replace("versionCode 5","versionCode 6").replace("versionName '0.3.0'","versionName '0.3.1'"))
p=assets/"runner.py"
s=p.read_text()
assert '"version": "0.3.0"' in s
p.write_text(s.replace('"version": "0.3.0"','"version": "0.3.1"'))
p=assets/"index.html"
s=p.read_text()
def rep(a,b):
    global s
    if a not in s:raise RuntimeError("Missing login UI marker: "+a[:160])
    s=s.replace(a,b,1)

rep('<div id="auth-cli-controls">','''<div id="gemini-code-box" class="hidden" style="margin-top:14px">
<div class="notice">Depois de autorizar a conta no navegador, copie o código exibido pelo Google e cole aqui. Não compartilhe o código com outras pessoas.</div>
<div class="field"><label for="gemini-code">Código de verificação Google</label><input id="gemini-code" type="password" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false" maxlength="4096" placeholder="Cole o código recebido"></div>
<button class="primary full" id="gemini-submit" onclick="submitGeminiCode()">Confirmar login</button>
<p class="sub" id="gemini-code-status"></p>
</div><div id="auth-cli-controls">''')
rep("O Gemini confirmará a conclusão automaticamente; não é necessário digitar comandos.","Copie o código de verificação exibido pelo Google e cole no campo desta tela. Não é necessário digitar comandos.")
rep("$('auth-response').value='';$('auth-acp-log').textContent='';","$('auth-response').value='';$('gemini-code').value='';$('gemini-code-status').textContent='';$('auth-acp-log').textContent='';")
rep("$('auth-cli-controls').classList.toggle('hidden',a.mode==='gemini'||!a.active);","""$('auth-cli-controls').classList.toggle('hidden',a.mode==='gemini'||!a.active);
  let needsCode=a.mode==='gemini'&&a.active&&a.needsCode&&!a.stopping;
  $('gemini-code-box').classList.toggle('hidden',!needsCode);
  $('gemini-submit').disabled=!needsCode;
  if(!needsCode)$('gemini-code').value='';
  if(!a.active)$('gemini-code-status').textContent='';""")
rep("async function testGemini(){","""function submitGeminiCode(){
 let field=$('gemini-code'),value=field.value.trim(),status=$('gemini-code-status');
 if(!value||value.length>4096){status.textContent='Cole o código recebido do Google.';return}
 let a=JSON.parse(NativeDesk.authState('0'));
 if(!a.active||!a.needsCode||a.mode!=='gemini'){field.value='';status.textContent='A sessão expirou. Reinicie a autorização.';return}
 if(NativeDesk.submitGeminiCode(String(a.session),value)){
  field.value='';$('gemini-submit').disabled=true;$('gemini-code-box').classList.add('hidden');
  status.textContent='';authPoll();
 }else{
  status.textContent='Código inválido ou sessão encerrada. Use o código da autorização atual.';
 }
}
async function testGemini(){""")
rep("Gemini legado: autorização manual</button>","Gemini legado: terminal alternativo</button>")
s=s.replace("O login será finalizado automaticamente. Volte ao AgentDesk depois da autorização.","Após autorizar no navegador, volte ao AgentDesk e confirme o código quando solicitado. A sessão será finalizada automaticamente.")
p.write_text(s)
print("Gemini code login patch 0.3.1 applied.")
