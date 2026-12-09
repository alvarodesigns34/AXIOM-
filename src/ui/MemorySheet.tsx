// Memoria: qué sabe AXIOM, cuánto de bien lo sabe (medido, no estimado) y cómo mejorarlo.
import {useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {open, sheetArg, toast, close} from '../app/state.ts';
import {liveConcepts, liveExamples, coverage, runEvaluation, versions, restore, snapshot, factsAbout, setFactStatus, deleteFact,
  addFact, renameConcept, deleteConcept, deleteExample, mergeConcepts, pendingReembed, reembed, conceptName, facts} from '../memory/knowledge.ts';
import {exportAll} from '../memory/db.ts';
import {importBackup} from '../memory/migrate.ts';
import {download} from '../core/diagnostics.ts';
import {embed} from '../perception/workers.ts';
import {dataUrlToBlob} from '../camera/camera.ts';
import {relationKinds, type RelationKind} from '../core/types.ts';
import {IconCube, IconPulse, IconTeach} from './icons.tsx';

const statusText = {empty: 'sin vistas', weak: 'aprendiendo', fair: 'mejorable', good: 'sólido'};
const relationText: Record<RelationKind, string> = {es_un: 'es un/a', parte_de: 'es parte de', tiene_parte: 'tiene', se_usa_para: 'se usa para',
  material: 'está hecho de', relacionado_con: 'se relaciona con', se_confunde_con: 'se confunde con'};

type EvalResult = Awaited<ReturnType<typeof runEvaluation>>;

export function MemorySheet() {
  const [evaluation, setEvaluation] = useState<EvalResult | null>(null);
  const [working, setWorking] = useState('');
  const [query, setQuery] = useState('');
  const concepts = liveConcepts.value;
  const examples = liveExamples.value;
  const pending = pendingReembed();

  async function evaluate() {
    setWorking('Evaluando…');
    await new Promise(r => setTimeout(r, 30));
    try { setEvaluation(await runEvaluation()); } catch (e) { toast((e as Error).message, 'error'); } finally { setWorking(''); }
  }

  async function migrate() {
    setWorking('Actualizando vistas antiguas…');
    try {
      const n = await reembed(async thumbs => {
        const bitmaps = await Promise.all(thumbs.map(t => createImageBitmap(dataUrlToBlob(t))));
        const {vectors} = await embed(bitmaps, true);
        return thumbs.map((_, i) => ({vector: vectors[i * 2]!, flipped: vectors[i * 2 + 1]!}));
      }, 8, (done, total) => setWorking(`Actualizando vistas antiguas… ${done}/${total}`));
      toast(n + ' vistas actualizadas al motor nuevo.', 'success');
    } catch (e) { toast((e as Error).message, 'error'); } finally { setWorking(''); }
  }

  async function importFile(file: File | undefined) {
    if (!file) return;
    try {
      if (file.size > 60_000_000) throw new Error('El archivo es demasiado grande.');
      const r = await importBackup(JSON.parse(await file.text()));
      toast(`Importados ${r.accepted} registros${r.rejected ? `, ${r.rejected} descartados por inválidos` : ''}.`, 'success');
    } catch (e) { toast((e as Error).message, 'error'); }
  }

  const accuracy = evaluation && evaluation.heldOutTotal ? Math.round(100 * evaluation.heldOutCorrect / evaluation.heldOutTotal) : null;
  const filtered = query.trim()
    ? concepts.filter(c => c.name.toLowerCase().includes(query.trim().toLowerCase()))
    : concepts;

  return (
    <Sheet title="Memoria" actions={<button type="button" class="btn small ghost" onClick={() => open('evolution')}><IconPulse />Evolución</button>}>
      <div class="stats">
        <div><strong>{concepts.length}</strong><span>conceptos</span></div>
        <div><strong>{examples.filter(e => !e.negative).length}</strong><span>vistas</span></div>
        <div><strong>{accuracy === null ? '—' : accuracy + ' %'}</strong><span>acierto medido</span></div>
      </div>

      {pending.length > 0 && <div class="card">
        <p><b>{pending.length} vistas de AXIOM 0.3</b> pueden pasarse al motor nuevo con sus recortes guardados.</p>
        <button class="btn primary" disabled={Boolean(working)} onClick={migrate}>Actualizar ahora</button>
      </div>}

      <div class="section">
        <h3>Tus objetos</h3>
        {concepts.length >= 4 && <input class="input" type="search" aria-label="Buscar en tu memoria" placeholder="Buscar concepto…" value={query} onInput={e => setQuery((e.target as HTMLInputElement).value)} />}
        {filtered.length ? <div class="list">{filtered.map(c => {
          const cov = coverage(c.id);
          const thumb = examples.find(e => e.conceptId === c.id && e.thumb && !e.negative)?.thumb;
          return <button key={c.id} class="item" onClick={() => open('concept', c.id)}>
            {thumb ? <img class="thumb" src={thumb} alt="" /> : <span class="thumb"><IconCube /></span>}
            <span><span class="title">{c.name}</span><br /><span class="sub num">{c.kind === 'instance' ? 'objeto' : 'categoría'} · {cov.views} vistas · {cov.sessions} sesiones</span></span>
            <span class={'status ' + cov.status}>{statusText[cov.status]}</span>
          </button>;
        })}</div> : concepts.length ? <p class="faint">Ningún concepto coincide con «{query}».</p> : <p class="muted">Aún no has enseñado nada. Encuadra un objeto y pulsa +.</p>}
      </div>

      {concepts.length > 0 && <div class="card">
        <div class="row">
          <div class="grow"><b>Comprobar acierto</b><br /><span class="faint">Mide con sesiones independientes sin trampa.</span></div>
          <button class="btn small" disabled={Boolean(working)} onClick={evaluate}>{working || 'Evaluar'}</button>
        </div>
        {evaluation && <>
          <p class="num">{evaluation.heldOutCorrect} de {evaluation.heldOutTotal} vistas nuevas reconocidas · {evaluation.wrong} confundidas · {evaluation.abstained} sin decidir</p>
          {evaluation.confusions.slice(0, 3).map((c, i) => <p key={i} class="faint">«{conceptName(c.expected)}» tomado por «{conceptName(c.predicted)}» ({c.count})</p>)}
          {!evaluation.heldOutTotal && <p class="faint">Enseña un mismo objeto en dos sesiones distintas para medirlo.</p>}
        </>}
      </div>}

      <details class="panel">
        <summary>Versiones y copia de seguridad</summary>
        <div class="panel-body">
          <div class="section">
            <h3>Copia de seguridad</h3>
            <div class="row">
              <button class="btn small grow" onClick={async () => download('axiom-memoria-' + new Date().toISOString().slice(0, 10) + '.json', await exportAll())}>Exportar</button>
              <label class="btn small grow">Importar<input type="file" accept="application/json,.json" hidden onChange={e => { void importFile((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }} /></label>
            </div>
          </div>
          <div class="section">
            <h3>Puntos de restauración</h3>
            {versions.value.slice(0, 5).map(v => <div key={v.id} class="row"><span class="grow num faint">{new Date(v.at).toLocaleString('es')} · {v.reason} · {v.conceptIds.length}</span>
              <button class="btn small ghost" onClick={async () => { if (confirm('¿Restaurar la memoria a este punto? Se guardará antes el estado actual.')) { await restore(v.id); toast('Memoria restaurada.', 'success'); } }}>Restaurar</button></div>)}
            <button class="btn small" onClick={async () => { await snapshot('Manual'); toast('Punto de restauración creado.', 'success'); }}>Crear punto ahora</button>
          </div>
        </div>
      </details>
    </Sheet>
  );
}

export function ConceptSheet() {
  const id = sheetArg.value!;
  const concept = liveConcepts.value.find(c => c.id === id);
  const [name, setName] = useState(concept?.name ?? '');
  const [relation, setRelation] = useState<RelationKind>('se_usa_para');
  const [object, setObject] = useState('');
  const [mergeInto, setMergeInto] = useState('');
  void facts.value; // se vuelve a pintar al cambiar los hechos
  if (!concept) return <Sheet title="Concepto" onClose={() => open('memory')}><p class="muted">Este concepto ya no existe.</p></Sheet>;
  const cov = coverage(concept.id);
  const {confirmed, hypotheses} = factsAbout(concept.id);
  const views = liveExamples.value.filter(e => e.conceptId === concept.id);

  return (
    <Sheet title={concept.name} onClose={() => open('memory')}>
      <div class="row"><span class={'status ' + cov.status}>{statusText[cov.status]}</span><span class="faint num">{concept.kind === 'instance' ? 'Objeto concreto' : 'Categoría'} · {cov.views} vistas · {cov.sessions} sesiones · {cov.negatives} «no es»</span></div>
      {cov.advice.length > 0 && <ul class="bullets">{cov.advice.map((a, i) => <li key={i}>{a}</li>)}</ul>}
      <button class="btn primary" onClick={() => { close(); open('teach', concept.name); }}><IconTeach />Enseñar más vistas</button>

      <div class="section">
        <h3>Lo que sabe</h3>
        {confirmed.map(f => <div key={f.id} class="fact"><span class="grow">{relationText[f.relation]} <b>{f.object}</b></span>
          <button class="btn ghost small" onClick={() => deleteFact(f.id)}>Quitar</button></div>)}
        {hypotheses.map(f => <div key={f.id} class="fact"><span class="grow">{relationText[f.relation]} <b>{f.object}</b> <span class="status hypothesis">hipótesis</span></span>
          <button class="btn small" onClick={() => setFactStatus(f.id, 'confirmed')}>Confirmar</button>
          <button class="btn ghost small" onClick={() => setFactStatus(f.id, 'rejected')}>Rechazar</button></div>)}
        {!confirmed.length && !hypotheses.length && <p class="faint">Sin relaciones. Añádelas tú o pregunta a Mistral.</p>}
        <div class="row">
          <select class="input" style={{flex: '0 0 auto', width: 'auto'}} value={relation} onChange={e => setRelation((e.target as HTMLSelectElement).value as RelationKind)}>
            {relationKinds.map(r => <option key={r} value={r}>{relationText[r]}</option>)}</select>
          <input class="input grow" maxLength={120} placeholder="por ejemplo: beber café" value={object} onInput={e => setObject((e.target as HTMLInputElement).value)} />
          <button class="btn" disabled={!object.trim()} onClick={async () => { await addFact(concept.id, relation, object, 'confirmed', 'user'); setObject(''); }}>Añadir</button>
        </div>
      </div>

      {views.some(v => v.thumb) && <div class="section"><h3>Vistas</h3>
        <div class="row">{views.filter(v => v.thumb).map(v => <button key={v.id} class="thumb" style={{padding: 0, border: v.negative ? '2px solid var(--danger)' : '0', width: '56px', height: '56px'}}
          aria-label="Borrar esta vista" onClick={() => { if (confirm('¿Borrar esta vista?')) void deleteExample(v.id); }}><img class="thumb" style={{width: '100%', height: '100%'}} src={v.thumb} alt="" /></button>)}</div>
        <p class="faint">Toca una vista para borrarla. Con borde rojo: ejemplos de «no es».</p></div>}

      <div class="section">
        <h3>Editar</h3>
        <div class="row"><input class="input grow" value={name} maxLength={60} onInput={e => setName((e.target as HTMLInputElement).value)} />
          <button class="btn" disabled={name.trim() === concept.name || !name.trim()} onClick={async () => { try { await renameConcept(concept.id, name); toast('Renombrado.', 'success'); } catch (e) { toast((e as Error).message, 'error'); } }}>Renombrar</button></div>
        <div class="row"><select class="input grow" value={mergeInto} onChange={e => setMergeInto((e.target as HTMLSelectElement).value)}>
          <option value="">Fusionar con…</option>{liveConcepts.value.filter(c => c.id !== concept.id).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <button class="btn" disabled={!mergeInto} onClick={async () => { await mergeConcepts(concept.id, mergeInto); toast('Fusionados.', 'success'); open('memory'); }}>Fusionar</button></div>
        <button class="btn danger ghost" onClick={async () => { if (confirm('¿Borrar «' + concept.name + '» y sus vistas? Podrás restaurarlo desde Versiones.')) { await deleteConcept(concept.id); open('memory'); } }}>Borrar concepto</button>
      </div>
    </Sheet>
  );
}
