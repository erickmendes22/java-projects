// Keep validation, consent, RPC and activity navigation in one guarded flow.
function launchStatus(message,kind='info'){
 const box=$('launch-status');
 box.textContent=message;
 box.className='notice'+(kind==='error'?' warning':'');
 box.classList.toggle('hidden',!message);
}
function taskSpec(){
 return {repo:$('repo').value.trim(),branch:$('branch').value.trim(),objective:$('objective').value.trim(),
  workers:workers.map(x=>({...x})),mode:$('mode').value,planner:{...plannerChoice},reviewer:{...reviewerChoice},
  parallelism:Number($('parallelism').value),attachments:[...selectedAttachments],
  test:$('test').value.trim(),relaxed:$('relaxed').checked};
}
function taskValidation(spec){
 if(!spec.repo)return 'Selecione um repositório do GitHub.';
 if(!spec.branch)return 'Selecione a branch de origem.';
 if(!spec.objective)return 'Preencha o objetivo da tarefa.';
 if(spec.objective.length>16000)return 'O objetivo excede o limite de 16.000 caracteres.';
 if(!spec.workers.length||spec.workers.length>4)return 'Selecione entre 1 e 4 executores.';
 if(spec.mode==='manual'&&spec.workers.some(x=>!String(x.task||'').trim()))return 'Defina o escopo de cada executor.';
 return '';
}
async function createJob(){
 if(creatingJob)return;
 if(attachmentBusy){launchStatus('Aguarde a importação dos anexos.','error');return}
 if(!online){launchStatus('O motor está offline. Abra Conexões e inicie o motor.','error');return}
 let button=$('start-job'),accepted=false;
 creatingJob=true;button.disabled=true;button.textContent='Preparando equipe…';
 try{
  const spec=taskSpec(),invalid=taskValidation(spec);
  if(invalid){launchStatus(invalid,'error');return}
  // Never silently proceed when the user has not confirmed sensitive actions.
  if(spec.attachments.length){
   launchStatus('Confirme o envio do contexto aos agentes selecionados.');
   if(!confirm('Os agentes selecionados poderão consultar os anexos e enviar conteúdo aos provedores de IA. Continuar?')){
    launchStatus('Envio dos anexos não autorizado. Nenhuma tarefa criada.');return
   }
  }
  if(spec.relaxed){
   launchStatus('Confirme a execução sem sandbox.');
   if(!confirm('Confirma execução sem sandbox do Codex? O PRoot não protege arquivos ou credenciais contra código não confiável.')){
    launchStatus('Execução sem sandbox não autorizada. Nenhuma tarefa criada.');return
   }
  }
  button.textContent='Iniciando equipe…';launchStatus('Enviando tarefa ao motor local. A preparação dos anexos pode levar alguns instantes.');
  saveDraft();
  const r=await api('POST','/jobs',spec);
  if(!r?.job||typeof r.job.id!=='string'||!/^[a-f0-9]{16}$/.test(r.job.id))throw Error('O motor não confirmou a criação da tarefa. Consulte Atividade antes de tentar novamente.');
  accepted=true;jobId=r.job.id;lastJobStatus='';lastJobUpdated=0;
  launchStatus('Equipe criada. Acompanhe a aba Atividade.');
  tab('jobs');
  renderJob(r.job,'Tarefa recebida pelo motor. Aguardando registro da execução…');
  flash('Equipe iniciada. Acompanhe a atividade.');
  // The normal polling loop refreshes the current job, including failures.
 }catch(err){
  const detail=String(err?.message||err||'Falha desconhecida.');
  if(accepted){launchStatus('Tarefa criada; falha ao mostrar detalhes. Abra Atividade.','error');flash('Tarefa criada. Abra Atividade para acompanhar.')}
  else{launchStatus('Não foi possível iniciar a equipe: '+detail,'error');flash(detail)}
 }finally{
  creatingJob=false;button.textContent='Iniciar equipe';button.disabled=!online||attachmentBusy;
 }
}
