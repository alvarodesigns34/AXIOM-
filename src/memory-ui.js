import {classify,model,validateExamples} from './learning.js';
import {classifierVersion,compareEvaluation,exampleGuidance,trainClassifier} from './classifier.js';
import {download} from './diagnostics.js';
import {text} from './ui.js';
import {exportSnapshot,metadata,read,restoreSnapshot,update} from './memory.js';

const $=id=>document.getElementById(id);
export const canonical=value=>value.trim().normalize('NFC').toLocaleLowerCase('es');
const format=new Intl.NumberFormat('es',{maximumFractionDigits:0});
const percent=(value,total)=>total ? format.format(100*value/total)+' %' : '—';

export function attachMemory({embed,selection,change,sessionId}) {
  let current=[];
  let learner=trainClassifier([]);
  let ready=false;
  async function mutate(transform,message) {
    try {
      refresh(await update(transform));
      text('memory-status',message);
      text('teach-status',message);
    } catch (error) {
      text('memory-status',error.message);
      text('teach-status',error.message);
    }
  }

  function refresh(items) {
    current=items;
    learner=trainClassifier(current);
    text('count',current.length+(current.length===1?' ejemplo':' ejemplos'));
    text('classifier-state',learner.classes+' categorías o instancias. '+(learner.policy.calibrated ?
      'Reconocimiento ajustado con grupos independientes.' : 'Umbral inicial. Añade grupos de calibración con conocidos y desconocidos.'));
    $('evaluate').disabled=!learner.classes || !current.some(item=>item.split==='test');
    $('export').disabled=!current.length;
    text('report','');
    $('evaluation').replaceChildren();
    $('examples').replaceChildren(...current.map(item=>{
      const li=document.createElement('li');
      if (item.image) {
        const image=document.createElement('img');
        image.src=item.image;
        image.alt='';
        image.loading='lazy';
        li.append(image);
      }
      li.append(item.label+(item.kind==='instance'?' · instancia':'')+
        (item.split==='test'?' · prueba':item.split==='calibration'?' · calibración':'')+(item.negative?' · negativo':''));
      const actions=document.createElement('div');
      actions.className='actions';
      const edit=document.createElement('button');
      edit.textContent='Corregir';
      edit.setAttribute('aria-label','Corregir etiqueta de '+item.label);
      edit.onclick=()=>{
        const answer=prompt('Nombre verificado',item.label);
        const label=answer===null ? '' : canonical(answer);
        if (label && label!==item.label) void mutate(all=>all.map(row=>row.id===item.id?{...row,label}:row),'Etiqueta corregida.');
      };
      const remove=document.createElement('button');
      remove.textContent='Eliminar';
      remove.setAttribute('aria-label','Eliminar ejemplo de '+item.label);
      remove.onclick=()=>{
        if (confirm('¿Eliminar este ejemplo de la memoria?')) void mutate(all=>all.filter(row=>row.id!==item.id),'Ejemplo eliminado.');
      };
      actions.append(edit,remove);
      li.append(actions);
      return li;
    }));
    change();
  }

  $('teach').addEventListener('submit',event=>{
    event.preventDefault();
    const label=canonical($('label').value);
    const session=canonical($('session').value)||sessionId();
    const split=$('split').value;
    const kind=$('kind').value;
    const negative=$('negative').checked;
    if (!label) return text('teach-status','Escribe un nombre verificado.');
    let image;
    if ($('keep-image').checked) {
      image=selection(192).toDataURL('image/jpeg',0.66);
      if (image.length>42000) return text('teach-status','El recorte es demasiado grande para conservarlo.');
    }
    text('teach-status','Extrayendo características…');
    void embed(vector=>mutate(all=>{
      const warning=exampleGuidance(all,vector,label,kind,negative);
      if (warning) throw Error(warning);
      return [...all,{id:crypto.randomUUID(),label,session,split,kind,negative,vector,createdAt:Date.now(),...(image?{image}:{})}];
    },split==='train' && !negative && current.filter(item=>item.label===label && item.kind===kind && item.split==='train').length<2 ?
      'Ejemplo guardado. Otra vista o fondo ayudará a comprobar el reconocimiento.' : 'Ejemplo guardado.'),
    message=>text('teach-status',message));
  });

  $('recognize').onclick=()=>{
    text('prediction','Comparando con la memoria…');
    void embed(vector=>{
      const guess=learner.predict(vector);
      text('prediction',learner.classes ? (guess.label ?? 'Desconocido')+' · similitud '+guess.score.toFixed(2) :
        'Guarda un primer ejemplo para poder reconocerlo.');
      if (learner.classes && !guess.label) $('teach-box').open=true;
    },message=>text('prediction',message));
  };
  $('evaluate').onclick=async()=>{
    try {
      const {rows,totals}=compareEvaluation(current,learner,classify);
      const total=totals.known+totals.unknown;
      text('report',totals.correct+' de '+total+' aciertos. Conocidos '+percent(totals.recognized,totals.known)+
        ' · rechazo de desconocidos '+percent(totals.rejected,totals.unknown)+
        ' · cobertura '+percent(totals.accepted,total)+
        '. Línea base: '+percent(totals.baselineRecognized,totals.known)+' y '+percent(totals.baselineRejected,totals.unknown)+
        (total<30 || totals.known<10 || totals.unknown<10 ? '. Muestra insuficiente para concluir mejora.' : '.'));
      const table=document.createElement('table');
      const header=table.createTHead().insertRow();
      for (const label of ['Clase','Aciertos / ejemplos','Precisión']) {
        const cell=document.createElement('th');
        cell.scope='col';
        cell.textContent=label;
        header.append(cell);
      }
      const body=table.createTBody();
      for (const row of rows) {
        const tr=body.insertRow();
        for (const cell of [row.label ?? 'Desconocidos',row.correct+' / '+row.total,percent(row.correct,row.predicted)]) tr.insertCell().textContent=cell;
      }
      $('evaluation').replaceChildren(table);
      const referenceIds=current.filter(item=>item.split==='test').map(item=>JSON.stringify([item.id,item.label,item.kind,item.negative])).sort();
      const last=(await metadata('evaluations')??[]).at(-1);
      if (last && last.extractor===model && JSON.stringify(last.referenceIds)===JSON.stringify(referenceIds)) {
        const diff=totals.correct-last.totals.correct;
        text('report',$('report').textContent+' Desde la última evaluación comparable: '+(diff>=0?'+':'')+diff+' aciertos.');
      }
      await metadata('evaluations',previous=>[...(previous??[]).slice(-29),{
        at:new Date().toISOString(),extractor:model,classifier:classifierVersion,policy:learner.policy,totals,
        referenceIds
      }]);
    } catch (error) {text('report',error.message);}
  };

  function setCheckpointLabel(checkpoint) {
    $('restore-checkpoint').disabled=!checkpoint;
    $('delete-checkpoint').disabled=!checkpoint;
  }
  $('checkpoint').onclick=async()=>{
    try {
      if (!current.length) return text('report','Guarda ejemplos antes de crear un punto de restauración.');
      const checkpoint=await metadata('checkpoint',()=>({examples:current,model,policy:learner.policy,at:Date.now()}));
      setCheckpointLabel(checkpoint);
      text('report','Punto de restauración guardado con '+checkpoint.examples.length+' ejemplos.');
    } catch (error) {text('report',error.message);}
  };
  $('restore-checkpoint').onclick=async()=>{
    const checkpoint=await metadata('checkpoint');
    if (!checkpoint || checkpoint.model!==model ||
        !confirm('¿Restaurar los ejemplos guardados en este punto?')) return;
    await mutate(()=>checkpoint.examples,'Punto de restauración aplicado.');
  };
  $('delete-checkpoint').onclick=async()=>{
    if (!confirm('¿Borrar la copia local del punto de restauración?')) return;
    await metadata('checkpoint',()=>null);
    setCheckpointLabel(null);
    text('report','Punto de restauración borrado.');
  };
  void metadata('checkpoint').then(setCheckpointLabel).catch(()=>{});
  $('history-export').onclick=async()=>download('axiom-evaluaciones.json',await metadata('evaluations')??[]);
  $('export').onclick=async()=>download('axiom-memoria.json',{
    schema:2,model,...await exportSnapshot()
  });
  $('import-button').onclick=()=>$('import').click();
  $('import').onchange=async event=>{
    const [file]=event.target.files;
    event.target.value='';
    if (!file) return;
    try {
      if (file.size>43_000_000) throw Error('Copia demasiado grande.');
      const backup=JSON.parse(await file.text());
      if (![1,2].includes(backup.schema) || backup.model!==model) throw Error('Esquema o extractor incompatible.');
      validateExamples(backup.examples);
      const extra=backup.schema===2 ? {facts:validateFacts(backup.facts??[]),evaluations:validateHistory(backup.evaluations??[])} : {};
      if (confirm('¿Restaurar los ejemplos y relaciones de esta copia en el dispositivo?')) {
        const stored=await restoreSnapshot(backup.examples,extra);
        await showFacts();
        refresh(stored);
        text('memory-status','Copia restaurada.');
      }
    } catch (error) {text('memory-status',error.message);}
  };

  read().then(items=>{
    ready=true;
    refresh(items);
    text('memory-status',items.length?'Memoria disponible.':'Enseña un objeto desde Visión para empezar.');
  }).catch(error=>text('memory-status','Memoria no disponible. '+error.message));
  return {refresh, ready:()=>ready, learner:()=>learner};
}

function validateHistory(history) {
  if (!Array.isArray(history) || history.length>30 || !history.every(item=>item&&
    typeof item.at==='string' && Number.isFinite(Date.parse(item.at)) &&
    typeof item.extractor==='string' && item.extractor.length<=70 &&
    typeof item.classifier==='string' && item.classifier.length<=70 &&
    Number.isSafeInteger(item.totals?.correct) && item.totals.correct>=0 && item.totals.correct<=1000 &&
    Array.isArray(item.referenceIds) && item.referenceIds.length<=1000 &&
    item.referenceIds.every(id=>typeof id==='string' && id.length<=300))) throw Error('Historial de evaluación inválido.');
  const counts=['known','unknown','recognized','rejected','baselineRecognized','baselineRejected','accepted','correct'];
  return history.map(({at,extractor,classifier,policy,totals,referenceIds})=>({
    at,extractor,classifier,policy:policy&&{
      method:['neighbors','centroid','ridge'].includes(policy.method)?policy.method:null,
      threshold:Number.isFinite(policy.threshold)?policy.threshold:null,
      margin:Number.isFinite(policy.margin)?policy.margin:null,
      calibrated:policy.calibrated===true
    },
    totals:Object.fromEntries(counts.filter(key=>Number.isSafeInteger(totals[key]) && totals[key]>=0 && totals[key]<=1000)
      .map(key=>[key,totals[key]])),referenceIds
  }));
}

function validateFacts(facts) {
  if (!Array.isArray(facts) || facts.length>150 || !facts.every(item=>item&&
    typeof item.subject==='string' && item.subject.length>0 && item.subject.length<=60 &&
    ['es un tipo de','tiene la propiedad','se usa para','se parece a'].includes(item.relation) &&
    typeof item.object==='string' && item.object.length>0 && item.object.length<=120)) throw Error('Relaciones inválidas.');
  return facts.map(({subject,relation,object})=>({subject,relation,object}));
}

async function showFacts() {
  const values=await metadata('facts')??[];
  $('facts').replaceChildren(...values.map((item,index)=>{
    const row=document.createElement('li');
    const remove=document.createElement('button');
    remove.textContent='Eliminar';
    remove.onclick=async()=>{
      if (!confirm('¿Eliminar esta relación confirmada?')) return;
      await metadata('facts',all=>all.filter(fact=>JSON.stringify(fact)!==JSON.stringify(values[index])));
      await showFacts();
    };
    row.append([item.subject,item.relation,item.object].join(' '),remove);
    return row;
  }));
}
export function attachFacts() {
  $('facts-form').onsubmit=async event=>{
    event.preventDefault();
    try {
      const relation={subject:canonical($('fact-subject').value),relation:$('fact-relation').value,object:$('fact-object').value.trim()};
      await metadata('facts',all=>{
        const values=all??[];
        if (values.some(item=>JSON.stringify(item)===JSON.stringify(relation))) throw Error('Esa relación ya está guardada.');
        return validateFacts([...values,relation]);
      });
      event.target.reset();
      await showFacts();
      text('facts-status','Relación confirmada guardada.');
    } catch (error) {text('facts-status',error.message);}
  };
  void showFacts().catch(error=>text('facts-status',error.message));
}
export async function relevantFacts(question,labels) {
  const words=new Set(canonical(question+' '+labels.join(' ')).match(/[\p{L}\p{N}]{3,}/gu)??[]);
  const values=await metadata('facts')??[];
  return values.map(item=>({item,score:[...new Set(canonical(item.subject+' '+item.object).match(/[\p{L}\p{N}]{3,}/gu)??[])]
    .filter(word=>words.has(word)).length})).filter(match=>match.score>0).sort((a,b)=>b.score-a.score)
    .slice(0,3).map(({item})=>[item.subject,item.relation,item.object].join(' ')).join('. ');
}
