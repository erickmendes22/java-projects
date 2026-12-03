// Explicit branch list: never filter by the already selected branch.
let loadedBranches=[],branchesRepo='',branchesRequest=0;
function normalizeBranchList(value){
 if(!Array.isArray(value))throw Error('Resposta de branches inválida.');
 return [...new Set(value.filter(x=>typeof x==='string'&&x.trim()))];
}
function renderBranches(){
 let select=$('branch-list'),filter=$('branch-filter').value.trim().toLowerCase();
 let current=$('branch').value.trim();
 let visible=loadedBranches.filter(b=>!filter||b.toLowerCase().includes(filter));
 select.replaceChildren();
 let placeholder=document.createElement('option');
 placeholder.value='';placeholder.textContent=loadedBranches.length?'Selecionar branch…':'Nenhuma branch carregada';
 select.append(placeholder);
 for(let b of visible){let opt=document.createElement('option');opt.value=b;opt.textContent=b;select.append(opt)}
 select.value=visible.includes(current)?current:'';
 select.disabled=!visible.length;
 $('branch-count').textContent=loadedBranches.length+' branch(es) remotas'+(filter?' · '+visible.length+' encontrada(s)':'');
}
function selectBranch(){
 let value=$('branch-list').value;
 if(value){$('branch').value=value;saveDraft()}
}
async function loadBranches(){
 let repo=$('repo').value.trim(),generation=++branchesRequest;
 if(repo!==branchesRepo){
  branchesRepo=repo;loadedBranches=[];$('branch-filter').value='';renderBranches();
 }
 if(!repo){$('branch-count').textContent='Selecione um repositório.';return}
 $('branch-refresh').disabled=true;
 $('branch-count').textContent='Consultando todas as branches remotas…';
 try{
  let r=await api('GET','/branches?repo='+encodeURIComponent(repo));
  if(generation!==branchesRequest||$('repo').value.trim()!==repo)return;
  loadedBranches=normalizeBranchList(r.branches);
  let current=$('branch').value.trim();
  if(!loadedBranches.includes(current)){
   let preferred=repos.find(r=>r.name===repo)?.branch;
   $('branch').value=loadedBranches.includes(preferred)?preferred:loadedBranches.includes('main')?'main':loadedBranches[0]||'';
  }
  renderBranches();saveDraft();
 }catch(err){
  if(generation!==branchesRequest)return;
  $('branch-count').textContent='Falha ao listar branches: '+String(err.message||err);
 }finally{if(generation===branchesRequest)$('branch-refresh').disabled=false}
}
