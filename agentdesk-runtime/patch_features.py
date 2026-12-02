#!/usr/bin/env python3
from pathlib import Path
import shutil
root=Path("AgentDesk")
src=Path("agentdesk-runtime")
assets=root/"app/src/main/assets"
shutil.copy2(src/"task_features.py",assets/"task_features.py")
shutil.copy2(src/"AttachmentStore.java",root/"app/src/main/java/com/agentdesk/mobile/AttachmentStore.java")
shutil.copy2(src/"test_task_features.py",root/"tests/test_task_features.py")
p=root/"app/build.gradle"
s=p.read_text()
assert "versionCode 4" in s and "versionName '0.2.2'" in s
p.write_text(s.replace("versionCode 4","versionCode 5").replace("versionName '0.2.2'","versionName '0.3.0'"))

p=assets/"runner.py"
s=p.read_text()
def rep(old,new):
    global s
    if old not in s:raise RuntimeError("Missing patch: "+old[:150])
    s=s.replace(old,new,1)
rep("from urllib.parse import parse_qs, urlsplit","from urllib.parse import parse_qs, urlsplit\nimport task_features as tf")
rep('PROVIDERS = {"codex", "gemini"}','PROVIDERS = {"codex", "gemini", "agy"}')
rep('return {"provider": value["provider"], "model": model}','''effort = value.get("effort", "")
    if not isinstance(effort, str) or (effort and effort not in tf.EFFORTS):
        raise DeskError("Esforco de raciocinio invalido.")
    if effort and value["provider"] == "gemini":
        raise DeskError("A Gemini CLI legada controla raciocinio pelo modelo.")
    if effort and value["provider"] == "agy" and effort not in {"low","medium","high","xhigh","max"}:
        raise DeskError("Esforco Antigravity invalido.")
    return {"provider": value["provider"], "model": model, "effort": effort}''')
rep('        planner = valid_agent(spec.get("planner"))','''        parallelism = spec.get("parallelism", 4)
        if type(parallelism) is not int or not 1 <= parallelism <= 4:
            raise DeskError("Paralelismo invalido (1 a 4).")
        planner = valid_agent(spec.get("planner"))''')
rep('        with self.lock:\n            # Avoid uncontrolled resource use on phones.', '''        job["parallelism"] = parallelism
        with self.lock:
            # Avoid uncontrolled resource use on phones.''')
rep('            self.jobs[job["id"]] = job\n            self.events[job["id"]] = threading.Event()', '''            if parent and "attachments" not in spec:
                previous = self.lookup(parent)
                sources = tf.inherited_sources(self.folder(previous), previous.get("attachments", []))
            else:
                sources = tf.attachment_sources(self.root, spec.get("attachments", []))
            folder = self.folder(job)
            folder.mkdir(mode=0o700)
            try:
                job["attachments"] = tf.snapshot(folder, sources)
            except Exception:
                shutil.rmtree(folder,ignore_errors=True)
                raise
            self.jobs[job["id"]] = job
            self.events[job["id"]] = threading.Event()''')
rep('        prompt = prompt + guard','''        attachments = job.get("attachments", [])
        prompt = prompt + tf.context_prompt(self.folder(job), attachments) + guard
        attachment_dir = str(self.folder(job) / "attachments")
        if provider == "agy":
            args = ["agy", "-p", prompt, "--output-format", "json", "--mode", "plan" if read_only else "accept-edits"]
            if agent["model"]: args += ["--model", agent["model"]]
            if agent.get("effort"): args += ["--effort", agent["effort"]]
            if attachments: args += ["--add-dir", attachment_dir]
            raw = self.process(job, role, args, cwd, agent=True)
            for line in reversed(raw.splitlines()):
                try: result=json.loads(line)
                except ValueError: continue
                if isinstance(result,dict) and result.get("status")=="SUCCESS" and isinstance(result.get("response"),str) and result["response"].strip():
                    return result["response"]
            raise DeskError("Antigravity nao retornou uma resposta valida. Consulte o log.")''')
rep('            if agent["model"]: args += ["--model", agent["model"]]\n            args += ["-"]','''            if agent["model"]: args += ["--model", agent["model"]]
            if agent.get("effort"): args += ["-c", "model_reasoning_effort="+json.dumps(agent["effort"])]
            if attachments: args += ["--add-dir", attachment_dir]
            args += ["-"]''')
rep('        if agent["model"]: args += ["--model", agent["model"]]\n        args += ["--prompt", prompt]','''        if agent["model"]: args += ["--model", agent["model"]]
        if attachments: args += ["--include-directories", attachment_dir]
        args += ["--prompt", prompt]''')
rep('            if job["mode"] == "auto":','            if job["mode"] == "auto" and len(job["workers"]) == 1:\n                tasks = [job["objective"]]\n            elif job["mode"] == "auto":')
rep('with futures.ThreadPoolExecutor(max_workers=len(tasks)) as pool:', 'with futures.ThreadPoolExecutor(max_workers=min(len(tasks),job.get("parallelism",4))) as pool:')
rep('"model": w["model"], "task": tasks[i]', '"model": w["model"], "effort": w.get("effort",""), "task": tasks[i]')
rep('"relaxed": job["relaxed"]}, parent=jid)', '"relaxed": job["relaxed"], "parallelism": job.get("parallelism",4)}, parent=jid)')
rep('    # Gemini CLI has no stable auth-status command.', '''    if shutil.which("agy"):
        try:
            version = simple(["agy","--version"],timeout=15).strip()
            out["agy"] = {"state":"installed","detail":version[:160]+" | Entre com Google e teste o modelo."}
        except DeskError:
            out["agy"] = {"state":"check","detail":"Antigravity instalada, mas nao iniciou."}
    else:
        out["agy"] = {"state":"missing","detail":"Instale o agente oficial para usar contas Google pessoais."}
    # Gemini CLI has no stable auth-status command.''')
rep('def mcp_list():','''def test_agy():
    if not shutil.which("agy"):return {"ok":False,"detail":"Instale Antigravity primeiro."}
    try:
        raw=simple(["agy","-p","Responda somente OK. Nao use ferramentas ou arquivos.","--mode","plan","--output-format","json","--print-timeout","50s"],cwd="/opt/agentdesk/auth-work",timeout=65)
        for line in reversed(raw.splitlines()):
            try: value=json.loads(line)
            except ValueError:continue
            if isinstance(value,dict) and value.get("status")=="SUCCESS" and value.get("response"):
                return {"ok":True,"detail":"Antigravity respondeu a uma solicitacao real."}
        return {"ok":False,"detail":"O agente nao retornou uma resposta valida."}
    except DeskError as exc:
        msg=str(exc).lower()
        if "authentication required" in msg or "unauthenticated" in msg:return {"ok":False,"detail":"Entre com sua conta Google."}
        if "quota" in msg or "429" in msg:return {"ok":False,"detail":"Limite de uso atingido."}
        return {"ok":False,"detail":"Falha na chamada real. Verifique o login, rede e diagnostico."}

def mcp_list():''')
rep('    name = spec.get("name")\n    if provider not in PROVIDERS','    name = spec.get("name")\n    if provider == "agy":raise DeskError("Cadastro MCP da Antigravity ainda nao suportado pela interface.")\n    if provider not in PROVIDERS')
rep('            elif method == "GET" and path == "/accounts": data = accounts()', '''            elif method == "GET" and path == "/accounts": data = accounts()
            elif method == "GET" and path == "/models": data = tf.catalog(get("provider"))
            elif method == "POST" and path == "/accounts/test-agy":
                with c.lock:
                    if any(j["status"] in ACTIVE for j in c.jobs.values()):raise DeskError("Aguarde a equipe terminar.")
                data = test_agy()''')
rep('"version": "0.2.2"','"version": "0.3.0"')
p.write_text(s)

p=assets/"index.html"
s=p.read_text()
rep('</textarea></div></div>\n<div class="card"><div class="eyebrow">02 / Equipe de IA', '''</textarea></div><div class="field"><div class="row between"><label>Arquivos de contexto</label><button class="small" onclick="native('attach-files')" id="add-attachment">+ Anexar</button></div><p class="sub">Logs, imagens, código, documentos e arquivos compactados. Até 16 arquivos, 256 MiB por arquivo e 1 GiB total. O conteúdo pode ser enviado aos provedores escolhidos durante a tarefa; nada é incluído automaticamente no Git.</p><div id="attachment-status" class="sub"></div><div id="attachments-list"></div></div></div>
<div class="card"><div class="eyebrow">02 / Equipe de IA''')
rep('<div id="planner-box" class="worker"><h3>Planejador</h3><div class="two"><select id="planner"><option value="codex">ChatGPT · Codex</option><option value="gemini">Google · Gemini</option></select><input id="planner-model" placeholder="Modelo padrão (opcional)"></div></div>',
'''<div class="row" style="flex-wrap:wrap;margin:10px 0"><button class="small ghost" onclick="teamPreset('solo')">Solo + revisão</button><button class="small ghost" onclick="teamPreset('duo')">Dupla</button><button class="small ghost" onclick="teamPreset('four')">4 agentes</button></div><div class="field"><label>Execução simultânea</label><select id="parallelism" onchange="saveDraft()"><option value="1">1 executor por vez</option><option value="2">Até 2 executores</option><option value="3">Até 3 executores</option><option value="4" selected>Até 4 executores</option></select></div><div class="row between" style="margin:10px 0"><span class="sub">Modelos por agente</span><button id="refresh-models" class="small" onclick="refreshModels()">Atualizar modelos</button></div><p id="catalog-status" class="sub">Inicie o motor para consultar o catálogo das CLIs.</p><div id="planner-box" class="worker"><h3>Planejador</h3><div id="planner-agent"></div></div>''')
rep('<div class="two"><select id="reviewer"><option value="gemini">Google · Gemini</option><option value="codex">ChatGPT · Codex</option></select><input id="reviewer-model" placeholder="Modelo padrão (opcional)"></div>','<div id="reviewer-agent"></div>')
rep('const labels=', '''let plannerChoice={provider:'codex',model:'',effort:''},reviewerChoice={provider:'codex',model:'',effort:''};
let modelCatalog={},modelLoading=false,attachedFiles=[],selectedAttachments=new Set(),knownAttachments=new Set(),attachmentBusy=false,attachmentPollBusy=false,attachmentSignature='';
let draftReady=false,creatingJob=false,revChoices={};
const labels=''')
a=s.index("function drawWorkers(){")
b=s.index("async function loadRepos()",a)
s=s[:a]+(src/"task_ui.js").read_text()+"\n"+s[b:]
rep("function agentOptions(provider){return ", "function legacyAgentOptions(provider){return ")
rep("planner:{provider:$('planner').value,model:$('planner-model').value.trim()},reviewer:{provider:$('reviewer').value,model:$('reviewer-model').value.trim()},", "planner:{...plannerChoice},reviewer:{...reviewerChoice},parallelism:Number($('parallelism').value),attachments:[...selectedAttachments],")
rep("async function createJob(){let spec=", "async function createJob(){if(creatingJob||attachmentBusy){flash('Aguarde a operação atual.');return}let spec=")
rep("if(spec.relaxed&&!confirm(", "if(spec.attachments.length&&!confirm('Os agentes selecionados poderão consultar os anexos e enviar conteúdo aos provedores de IA. Continuar?'))return;if(spec.relaxed&&!confirm(")
rep("$('start-job').disabled=true;try{let r=await api('POST','/jobs',spec);", "creatingJob=true;$('start-job').disabled=true;saveDraft();try{let r=await api('POST','/jobs',spec);")
rep("finally{$('start-job').disabled=!online}}","finally{creatingJob=false;$('start-job').disabled=!online||attachmentBusy}}")
rep("$('start-job').disabled=!online}", "$('start-job').disabled=!online||creatingJob||attachmentBusy}")
rep("Executor ${i+1} · ${e(t.provider)}</b>", "Executor ${i+1} · ${e(t.provider)} ${e(t.model||'padrão')} ${e(t.effort||'')}</b>")
rep('<div class="detail">${e(j.objective)}</div>', '<div class="detail">${e(j.objective)}</div>${jobAttachmentMarkup(j)}')
a=s.index("function revisionForm(");b=s.index("function openPublished()",a)
s=s[:a]+'''function revisionForm(id){revChoices={agent:{provider:'codex',model:'',effort:''},reviewer:{provider:'codex',model:'',effort:''}};$('revision').innerHTML='<div class="worker"><h3>Corrigir revisão anterior</h3><label class="muted">Executor</label><div id="rev-agent-picker"></div><label class="muted">Revisor</label><div id="rev-reviewer-picker"></div><div class="field"><textarea id="rev-objective" placeholder="Instruções adicionais (opcional)"></textarea></div><div class="sub">Os anexos da tarefa anterior serão preservados.</div><button class="primary full" id="rev-start">Iniciar correção e reavaliar</button></div>';drawRevisionChoices();$('rev-start').onclick=()=>revise(id)}
async function revise(id){try{let r=await api('POST','/jobs/'+id+'/revise',{agent:revChoices.agent,reviewer:revChoices.reviewer,objective:$('rev-objective').value});jobId=r.job.id;lastJobStatus='';await loadJobs(true)}catch(err){showError(err)}}
'''+s[b:]
rep("['gemini','Google · Gemini','G'],['github'", "['agy','Google · Antigravity','A'],['gemini','Google · Gemini (legado)','G'],['github'")
rep("""<button class="small" onclick="native('${k}')">Entrar</button>""","""<button class="small" onclick="native('${k==='agy'&&info.state==='missing'?'agy-install':k}')">${k==='agy'&&info.state==='missing'?'Instalar':'Entrar'}</button>""")
rep("gemini:'Gemini',github:'GitHub'", "gemini:'Gemini (legado)',agy:'Google Antigravity',github:'GitHub'")
rep("a.mode==='gemini'?'Autorize a conta Google no navegador.", "a.mode==='agy-install'?'Instalando a CLI oficial no ambiente privado. Quando terminar, use Entrar.':a.mode==='agy'?'Siga a autorização Google da CLI. Se o navegador exibir um código, cole somente esse código no campo de resposta.':a.mode==='gemini'?'Autorize a conta Google no navegador.")
rep("Gemini: autorização manual (alternativa)</button>", """Gemini legado: autorização manual</button><div class="notice">Desde 18/06/2026, contas pessoais Google AI migraram da Gemini CLI para Antigravity. Use Antigravity para novas conexões pessoais.</div><button class="small ghost" id="agy-test" onclick="testAgy()">Testar conexão Antigravity</button><p class="muted" id="agy-test-result"></p>""")
rep("drawWorkers();drawAccounts();poll();setInterval(poll,1800);setInterval(authPoll,650);", "restoreDraft();drawWorkers();drawAccounts();poll();pollAttachments();setInterval(poll,1800);setInterval(authPoll,650);setInterval(pollAttachments,900);")
rep("await api('GET','/health');setOnline(true);", "await api('GET','/health');let becameOnline=!online;setOnline(true);if(becameOnline)refreshModels(false);")
rep("</style>",""".agent-fields{display:grid;gap:9px;margin-top:9px}.agent-fields label{font-size:12px;color:var(--muted,#9ca9b9);display:block;margin-bottom:5px}.agent-fields select,.agent-fields input{width:100%;min-width:0;box-sizing:border-box}.file-row{display:flex;align-items:center;gap:8px;margin-top:8px;padding:9px;border:1px solid #34465b;border-radius:12px;min-width:0}.file-row .file-name{flex:1;min-width:0;overflow-wrap:anywhere}.file-row input{width:auto;flex-shrink:0}.file-row button{flex-shrink:0}</style>""")
p.write_text(s)
print("Task features 0.3.0 applied.")
