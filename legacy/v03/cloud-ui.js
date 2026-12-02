import {analyzeRemotely,cloudAvailable,currentSession,fetchUsage,restoreSession,signIn,signOut,syncNow} from './cloud.js';
import {metadata} from './memory.js';
import {relevantFacts} from './memory-ui.js';
import {download} from './diagnostics.js';
import {byId as $,text} from './ui.js';

export function attachCloud({selection,detections,prediction,onSync,onSession}) {
  const dialog=$('vision-dialog');
  let preview;
  let hypothesis;
  let syncTimer;
  let busy=false;
  async function renderSession() {
    const signed=Boolean(currentSession());
    $('signin').hidden=!cloudAvailable || signed;
    $('cloud-actions').hidden=!cloudAvailable || !signed;
    $('usage-result').replaceChildren();
    text('cloud-status',cloudAvailable ? (signed?'Sesión privada iniciada. Puedes sincronizar los vectores y etiquetas.':
      'Accede con la cuenta autorizada de AXIOM.') : 'El proyecto privado todavía no está conectado.');
    onSession(signed);
  }

  $('signin').onsubmit=async event=>{
    event.preventDefault();
    const button=event.target.querySelector('button');
    button.disabled=true;
    try {
      await signIn($('email').value,$('password').value);
      event.target.reset();
      await renderSession();
    } catch (error) {text('cloud-status',error.message);}
    finally {$('password').value='';button.disabled=false;}
  };
  $('signout').onclick=async()=>{
    clearTimeout(syncTimer);
    await signOut();
    await renderSession();
  };
  async function synchronize() {
    if (busy || !currentSession()) return;
    busy=true;
    $('sync').disabled=true;
    try {
      const {items,state}=await syncNow();
      onSync(items);
      $('conflicts').hidden=!state.conflicts.length;
      text('cloud-status',state.conflicts.length ?
        'Sincronizado. Hay '+state.conflicts.length+' conflictos archivados para revisión.' : 'Memoria sincronizada.');
    } catch (error) {
      text('cloud-status',(navigator.onLine ? error.message : 'Sin conexión.')+' Los cambios siguen en el dispositivo.');
    } finally {busy=false;$('sync').disabled=false;}
  }
  $('sync').onclick=async()=>{
    if (!(await metadata('sync')) && !confirm('¿Sincronizar etiquetas y vectores con tu cuenta privada? Los recortes se quedan en este dispositivo.')) return;
    await synchronize();
  };
  $('conflicts').onclick=async()=>download('axiom-conflictos.json',(await metadata('sync'))?.conflicts??[]);
  async function schedule() {
    if (!currentSession() || busy || !(await metadata('sync'))) return;
    clearTimeout(syncTimer);
    syncTimer=setTimeout(()=>void synchronize(),1400);
  }
  window.addEventListener('online',()=>void schedule());
  const money=micro=>new Intl.NumberFormat('es',{style:'currency',currency:'USD',minimumFractionDigits:4}).format(micro/1_000_000);
  $('usage').onclick=async()=>{
    try {
      const {account,events}=await fetchUsage();
      if (!account) throw Error('Cuenta sin acceso.');
      const budget=document.createElement('p');
      budget.textContent='Presupuesto configurado '+money(Number(account.budget_microusd))+
        ' · contabilizado '+money(Number(account.spent_microusd))+
        ' · reservado '+money(Number(account.reserved_microusd))+
        ' · disponible '+money(Math.max(0,account.budget_microusd-account.spent_microusd-account.reserved_microusd))+
        '. Son estimaciones de AXIOM. El saldo del proveedor se consulta en Mistral Studio.';
      const table=document.createElement('table');
      const header=table.createTHead().insertRow();
      for (const name of ['Modelo','Tokens','Coste','Caché']) {
        const cell=document.createElement('th');
        cell.scope='col';
        cell.textContent=name;
        header.append(cell);
      }
      const body=table.createTBody();
      for (const item of events) {
        const row=body.insertRow();
        for (const value of [item.model,item.input_tokens===null?'—':item.input_tokens+' / '+item.output_tokens,
          item.total_microusd===null?item.status:money(item.total_microusd),item.cache_hits]) row.insertCell().textContent=value;
      }
      const local=document.createElement('p');
      const stats=await metadata('local-answers');
      local.textContent='Selecciones resueltas localmente '+(stats??0)+'. Últimas '+events.length+' solicitudes en el registro.';
      $('usage-result').replaceChildren(budget,table,local);
    } catch (error) {text('cloud-status',error.message);}
  };

  $('ask').onclick=()=>{
    if (!currentSession()) return;
    preview=selection(768).toDataURL('image/jpeg',0.79);
    $('send-preview').src=preview;
    $('send-consent').checked=false;
    $('send-context').checked=false;
    $('use-hypothesis').hidden=true;
    text('ai-answer','');
    dialog.showModal();
  };
  $('dismiss').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{preview=undefined;$('send-preview').removeAttribute('src');});
  $('ask-form').onsubmit=async event=>{
    event.preventDefault();
    if (!preview || !$('send-consent').checked) return;
    $('send').disabled=true;
    $('use-hypothesis').hidden=true;
    text('ai-answer','Consultando…');
    try {
      const question=$('question').value;
      const labels=detections();
      const guess=prediction();
      const shareContext=$('send-context').checked;
      const notes=shareContext ? await relevantFacts(question,[...labels,guess].filter(Boolean)) : '';
      const context=shareContext ? [labels.join(', '),guess,notes].filter(Boolean).join('. ').slice(0,600) : '';
      const response=await analyzeRemotely({question,mode:$('question-mode').value,context,image:preview,consent:true});
      const {answer}=response;
      hypothesis=answer.label;
      $('ai-answer').replaceChildren(...[
        'Hipótesis · '+answer.hypothesis,
        answer.evidence && 'Evidencia visible · '+answer.evidence,
        answer.uncertainty && 'Dudas · '+answer.uncertainty,
        answer.relation && 'Relación propuesta · '+answer.relation,
        response.model+(response.cached?' · recuperada de caché':'')
      ].filter(Boolean).map(value=>{
        const node=document.createElement('p');node.textContent=value;return node;
      }));
      $('use-hypothesis').hidden=!hypothesis;
    } catch (error) {text('ai-answer',error.message);}
    finally {$('send').disabled=false;}
  };
  $('use-hypothesis').onclick=()=>{
    $('label').value=hypothesis;
    dialog.close();
    $('teach-box').open=true;
    $('label').focus();
  };
  void restoreSession().then(renderSession).then(schedule).catch(error=>text('cloud-status',error.message));
  return {schedule};
}
