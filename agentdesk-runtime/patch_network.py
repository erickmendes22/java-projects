#!/usr/bin/env python3
from pathlib import Path
root=Path("AgentDesk")
assets=root/"app/src/main/assets"
p=root/"app/build.gradle"
s=p.read_text()
assert "versionCode 6" in s and "versionName '0.3.1'" in s
p.write_text(s.replace("versionCode 6","versionCode 7").replace("versionName '0.3.1'","versionName '0.3.2'"))
p=assets/"runner.py"
s=p.read_text()
assert '"version": "0.3.1"' in s
s=s.replace('"version": "0.3.1"','"version": "0.3.2"')
s=s.replace("Instale o agente oficial para usar contas Google pessoais.","Antigravity integrada indisponivel. Use Reparar e consulte o diagnostico.")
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
p.write_text(s)
print("Integrated Antigravity and network patch 0.3.2 applied.")
