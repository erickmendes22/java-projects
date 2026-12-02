const providerNames={codex:'ChatGPT · Codex',agy:'Google · Antigravity',gemini:'Gemini CLI (legado)'};
const effortNames={none:'Nenhum',minimal:'Mínimo',low:'Baixo',medium:'Médio',high:'Alto',xhigh:'Extra alto',max:'Máximo'};
const modelPresets={gemini:[{id:'auto',name:'Automático'},{id:'pro',name:'Pro · raciocínio'},{id:'flash',name:'Flash · velocidade'},{id:'flash-lite',name:'Flash-Lite'}]};
function agentOptions(provider){return Object.entries(providerNames).map(([id,name])=>'<option value="'+e(id)+'" '+(provider===id?'selected':'')+'>'+e(name)+'</option>').join('')}
function cleanChoice(value,defaultProvider='codex'){
 let p=value&&providerNames[value.provider]?value.provider:defaultProvider;
 return {provider:p,model:typeof value?.model==='string'?value.model.slice(0,128):'',effort:typeof value?.effort==='string'&&effortNames[value.effort]?value.effort:'',task:typeof value?.task==='string'?value.task.slice(0,10000):''};
}
function choiceModels(choice){return modelCatalog[choice.provider]?.models||modelPresets[choice.provider]||[]}
function agentChoices(choice){
 let models=choiceModels(choice),matching=models.find(m=>m.id===choice.model);
 // The Codex catalog advertises reasoning levels. AGY effort is encoded in
 // its model slugs; expose explicit effort only for custom/default selections.
 let efforts=choice.provider==='codex'?(matching?.efforts||(!matching?['low','medium','high','xhigh']:[])):choice.provider==='agy'&&!matching?['low','medium','high','xhigh','max']:[];
 return {models,matching,efforts};
}
function mountAgent(container,choice,onchange){
 if(!container)return;
 let {models,matching,efforts}=agentChoices(choice);
 let custom=!!choice.model&&!matching;
 let fields=document.createElement('div');fields.className='agent-fields';
 fields.innerHTML='<div><label>Provedor / agente</label><select data-field="provider" aria-label="Provedor">'+agentOptions(choice.provider)+'</select></div>'+
 '<div><label>Modelo</label><select data-field="model" aria-label="Modelo"><option value="">Padrão da CLI</option>'+
 models.map(m=>'<option value="'+e(m.id)+'">'+e(m.name)+(m.default?' · recomendado':'')+'</option>').join('')+
 '<option value="__custom">Informar modelo manualmente…</option></select></div>'+
 '<div data-custom class="hidden"><label>Identificador do modelo</label><input data-field="custom" autocapitalize="none" spellcheck="false" placeholder="ID exato do modelo" maxlength="128"></div>'+
 '<div data-effort '+(efforts.length?'':'class="hidden"')+'><label>Esforço de raciocínio</label><select data-field="effort"><option value="">Padrão do modelo</option>'+
 efforts.map(v=>'<option value="'+e(v)+'">'+e(effortNames[v]||v)+'</option>').join('')+'</select></div>'+
 '<div class="sub">'+e(choice.provider==='gemini'?'A CLI legada usa o raciocínio definido pelo modelo. Para login pessoal Google, use Antigravity.':choice.provider==='agy'?'Escolha uma variante de modelo com o nível de esforço desejado.':modelCatalog.codex?.detail||'Atualize os modelos após conectar o Codex.')+'</div>';
 container.replaceChildren(fields);
 let field=n=>fields.querySelector('[data-field="'+n+'"]');
 field('model').value=custom?'__custom':choice.model||'';
 field('custom').value=choice.model||'';
 fields.querySelector('[data-custom]').classList.toggle('hidden',!custom);
 if(!efforts.includes(choice.effort))choice.effort='';
 field('effort').value=choice.effort;
 field('provider').onchange=()=>{choice.provider=field('provider').value;choice.model='';choice.effort='';onchange();mountAgent(container,choice,onchange)};
 field('model').onchange=()=>{
  if(field('model').value==='__custom'){fields.querySelector('[data-custom]').classList.remove('hidden');field('custom').value='';choice.model='';choice.effort='';field('effort').value='';field('custom').focus();onchange();return}
  choice.model=field('model').value;choice.effort='';onchange();mountAgent(container,choice,onchange);
 };
 field('custom').oninput=()=>{choice.model=field('custom').value.trim();onchange()};
 field('effort').onchange=()=>{choice.effort=field('effort').value;onchange()};
}
function drawWorkers(){
 let manual=$('mode').value==='manual';
 $('planner-box').classList.toggle('hidden',manual||workers.length===1);
 mountAgent($('planner-agent'),plannerChoice,saveDraft);
 mountAgent($('reviewer-agent'),reviewerChoice,saveDraft);
 let holder=$('workers');holder.replaceChildren();
 workers.forEach((w,i)=>{
  let item=document.createElement('div');item.className='worker';
  let head=document.createElement('div');head.className='row between';
  let title=document.createElement('h3');title.style.margin='0';title.textContent='Executor '+(i+1);head.append(title);
  if(workers.length>1){let remove=document.createElement('button');remove.className='small ghost';remove.textContent='Remover';remove.onclick=()=>removeWorker(i);head.append(remove)}
  item.append(head);let fields=document.createElement('div');item.append(fields);mountAgent(fields,w,saveDraft);
  let scope=document.createElement('div');scope.className=manual?'field':'sub';scope.style.marginTop='8px';
  if(manual){let label=document.createElement('label');label.textContent='Escopo do executor';let input=document.createElement('textarea');input.style.minHeight='72px';input.placeholder='Arquivos, objetivos e critérios de aceite';input.value=w.task||'';input.oninput=()=>{w.task=input.value;saveDraft()};scope.append(label,input)}
  else scope.textContent=workers.length===1?'Receberá o objetivo completo, seguido de revisão independente.':'Receberá o escopo definido pelo planejador.';
  item.append(scope);holder.append(item);
 });
 saveDraft();
}
function addWorker(){if(workers.length>=4){flash('Até quatro executores por equipe.');return}workers.push(cleanChoice({},workers.length%2?'agy':'codex'));drawWorkers()}
function removeWorker(i){if(workers.length<=1)return;workers.splice(i,1);drawWorkers()}
function teamPreset(name){
 if(workers.some(w=>w.task)&&!confirm('Substituir a configuração atual da equipe?'))return;
 let google=lastAccounts.agy?.state==='missing'?'codex':'agy';
 plannerChoice=cleanChoice({},'codex');reviewerChoice=cleanChoice({},'codex');
 workers=Array.from({length:name==='solo'?1:name==='four'?4:2},(_,i)=>cleanChoice({},i%2?google:'codex'));
 if(name!=='solo'&&google==='agy')reviewerChoice=cleanChoice({},'agy');
 $('mode').value='auto';drawWorkers();
}
function drawRevisionChoices(){if($('rev-agent-picker'))mountAgent($('rev-agent-picker'),revChoices.agent,()=>{});if($('rev-reviewer-picker'))mountAgent($('rev-reviewer-picker'),revChoices.reviewer,()=>{})}
async function refreshModels(loud=true){
 if(modelLoading)return;
 if(!online){if(loud)flash('Inicie o motor para consultar modelos.');return}
 modelLoading=true;$('refresh-models').disabled=true;$('catalog-status').textContent='Consultando catálogos das CLIs…';
 try{
  let providers=['codex','agy','gemini'];
  let results=await Promise.allSettled(providers.map(provider=>api('GET','/models?provider='+provider)));
  results.forEach((r,i)=>{if(r.status==='fulfilled'&&Array.isArray(r.value.models))modelCatalog[providers[i]]=r.value});
  $('catalog-status').textContent=providers.map(p=>providerNames[p]+': '+(modelCatalog[p]?.models?.length||0)+' opção(ões)'+(modelCatalog[p]?.source==='documented'?' documentadas':'')).join(' · ');
  drawWorkers();drawRevisionChoices();
  if(loud&&modelCatalog.codex?.source==='unavailable')flash(modelCatalog.codex.detail);
 }finally{modelLoading=false;$('refresh-models').disabled=false}
}
function humanSize(bytes){if(bytes>=1048576)return (bytes/1048576).toFixed(1)+' MiB';if(bytes>=1024)return (bytes/1024).toFixed(1)+' KiB';return bytes+' B'}
function renderAttachments(){
 let box=$('attachments-list');if(!box)return;box.replaceChildren();
 for(let file of attachedFiles){
  let row=document.createElement('div');row.className='file-row';
  let cb=document.createElement('input');cb.type='checkbox';cb.checked=selectedAttachments.has(file.id);cb.disabled=creatingJob;cb.setAttribute('aria-label','Incluir '+file.name);cb.onchange=()=>{if(cb.checked)selectedAttachments.add(file.id);else selectedAttachments.delete(file.id);saveDraft();renderAttachments()};
  let text=document.createElement('div');text.className='file-name';
  let name=document.createElement('b');name.textContent=file.name;
  let size=document.createElement('div');size.className='sub';size.textContent=humanSize(file.size);text.append(name,size);
  let remove=document.createElement('button');remove.className='small ghost';remove.textContent='Excluir';remove.disabled=attachmentBusy||creatingJob;
  remove.onclick=()=>{if(confirm('Excluir da biblioteca local? As cópias de tarefas anteriores serão mantidas.'))NativeDesk.removeAttachment(file.id)};
  row.append(cb,text,remove);box.append(row);
 }
 if(attachedFiles.length){let total=attachedFiles.filter(f=>selectedAttachments.has(f.id)).reduce((sum,f)=>sum+f.size,0);let summary=document.createElement('p');summary.className='sub';summary.textContent=selectedAttachments.size+' selecionado(s) · '+humanSize(total);box.append(summary)}
}
async function pollAttachments(){
 if(attachmentPollBusy||!window.NativeDesk||typeof NativeDesk.attachments!=='function')return;
 attachmentPollBusy=true;
 try{
  let value=JSON.parse(NativeDesk.attachments());
  if(!Array.isArray(value.files))return;
  let wasBusy=attachmentBusy;attachmentBusy=!!value.busy;
  let current=new Set(value.files.map(f=>f.id));
  for(let id of current)if(!knownAttachments.has(id))selectedAttachments.add(id);
  for(let id of [...selectedAttachments])if(!current.has(id))selectedAttachments.delete(id);
  knownAttachments=current;attachedFiles=value.files;
  $('attachment-status').textContent=value.message||'';
  $('add-attachment').disabled=attachmentBusy||creatingJob;
  $('start-job').disabled=!online||creatingJob||attachmentBusy;
  let sig=JSON.stringify([value.files,[...selectedAttachments],attachmentBusy,creatingJob]);
  if(sig!==attachmentSignature){attachmentSignature=sig;renderAttachments();saveDraft()}
 }catch(err){$('attachment-status').textContent='Não foi possível atualizar os anexos.'}
 finally{attachmentPollBusy=false}
}
function jobAttachmentMarkup(j){
 let files=j.attachments||[];if(!files.length)return '';
 return '<details style="margin-top:8px"><summary>'+files.length+' anexo(s) de contexto</summary>'+files.map(f=>'<div class="file-row"><div class="file-name">'+e(f.name)+'<div class="sub">'+e(humanSize(f.size))+'</div></div></div>').join('')+'</details>';
}
function saveDraft(){
 if(!draftReady)return;
 try{
  let draft={fields:{},planner:plannerChoice,reviewer:reviewerChoice,workers,selected:[...selectedAttachments],known:[...knownAttachments]};
  for(let id of ['repo','branch','objective','mode','parallelism','test'])draft.fields[id]=$(id).value;
  draft.fields.relaxed=$('relaxed').checked;
  localStorage.setItem('agentdesk-draft-v3',JSON.stringify(draft));
 }catch{}
}
function restoreDraft(){
 try{
  let draft=JSON.parse(localStorage.getItem('agentdesk-draft-v3')||'null');
  if(draft){
   for(let id of ['repo','branch','objective','mode','parallelism','test'])if(typeof draft.fields?.[id]==='string')$(id).value=draft.fields[id];
   $('relaxed').checked=draft.fields?.relaxed===true;
   plannerChoice=cleanChoice(draft.planner);reviewerChoice=cleanChoice(draft.reviewer);
   if(Array.isArray(draft.workers)&&draft.workers.length)workers=draft.workers.slice(0,4).map(w=>cleanChoice(w));
   selectedAttachments=new Set(Array.isArray(draft.selected)?draft.selected:[]);
   knownAttachments=new Set(Array.isArray(draft.known)?draft.known:[]);
  }else workers=[cleanChoice({},'codex'),cleanChoice({},'codex')];
 }catch{}
 draftReady=true;
 for(let id of ['repo','branch','objective','mode','parallelism','test','relaxed']){$(id).addEventListener('input',saveDraft);$(id).addEventListener('change',saveDraft)}
}
let agyTesting=false;
async function testAgy(){
 if(agyTesting)return;
 let state=JSON.parse(NativeDesk.authState('0'));if(state.active){flash('Conclua a instalação ou autorização primeiro.');return}
 if(!confirm('Enviar uma mensagem curta de teste à Antigravity? Pode consumir parte da cota.'))return;
 agyTesting=true;$('agy-test').disabled=true;$('agy-test-result').textContent='Testando…';
 try{let r=await api('POST','/accounts/test-agy',{});$('agy-test-result').textContent=(r.ok?'Conectado: ':'Falha: ')+r.detail;if(r.ok){lastAccounts.agy={state:'connected',detail:'Resposta real confirmada nesta sessão.'};drawAccounts();refreshModels(false)}}catch(err){$('agy-test-result').textContent=String(err.message||err)}
 finally{agyTesting=false;$('agy-test').disabled=false}
}
