// Almacén reactivo de inteligencia experimental de AXIOM (sesiones, reglas sin código,
// fuentes externas CSV/sensores, hipótesis verificables, casos difíciles, investigaciones vivas
// y ciclos de mejora con rollback no destructivo).
import {signal, computed} from '@preact/signals';
import {all, deleteMedia, getMeta, importAll, put, setMeta} from '../memory/db.ts';
import type {
  DataSourceRecord, HardCaseRecord, HypothesisRecord, LearningCycleRecord,
  SavedInvestigation, SessionEvent, SessionRecord, WatchRule, ZoneDef,
} from './types.ts';
import {compileNaturalRule, evaluateRuleOnSession} from './rules.ts';
import {evaluateHypothesesAgainstSession, discoverPatterns} from './hypotheses.ts';
import {proposeLearningCycle} from './learning.ts';
import {investigateLocally} from './query.ts';
import {buildDemoBundle} from './demo.ts';
import {parseCsv} from './sources.ts';
import {
  applyRuntimePatch, loadRuntimePolicy, recomputeRuntimePolicy, runtimePolicy,
  type RuntimePolicy, type RuntimePolicyPatch,
} from './runtime.ts';

export const sessions = signal<SessionRecord[]>([]);
export const rules = signal<WatchRule[]>([]);
export const hypotheses = signal<HypothesisRecord[]>([]);
export const sources = signal<DataSourceRecord[]>([]);
export const learnings = signal<LearningCycleRecord[]>([]);
export const hardCases = signal<HardCaseRecord[]>([]);
export const savedInvestigations = signal<SavedInvestigation[]>([]);

/** Estado persistente de foco en la mesa de trabajo (sobrevive giros, teclado, recargas y cierre de app). */
export interface InvestigateFocusState {
  tab: 'explore' | 'briefing' | 'compare' | 'ask' | 'rules' | 'data';
  sessionId: string | null;
  compareSessionId: string | null;
  eventId: string | null;
  sceneFilter: string;
}

const FOCUS_STORAGE_KEY = 'axiom-investigate-focus-v1';

function readPersistedFocus(): InvestigateFocusState {
  const fallback: InvestigateFocusState = {tab: 'explore', sessionId: null, compareSessionId: null, eventId: null, sceneFilter: 'all'};
  if (typeof localStorage === 'undefined') return fallback;
  try {
    const raw = localStorage.getItem(FOCUS_STORAGE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<InvestigateFocusState>;
    const validTab = ['explore', 'briefing', 'compare', 'ask', 'rules', 'data'].includes(String(parsed.tab))
      ? parsed.tab as InvestigateFocusState['tab']
      : 'explore';
    return {
      tab: validTab,
      sessionId: typeof parsed.sessionId === 'string' ? parsed.sessionId : null,
      compareSessionId: typeof parsed.compareSessionId === 'string' ? parsed.compareSessionId : null,
      eventId: typeof parsed.eventId === 'string' ? parsed.eventId : null,
      sceneFilter: typeof parsed.sceneFilter === 'string' && parsed.sceneFilter ? parsed.sceneFilter : 'all',
    };
  } catch {
    return fallback;
  }
}

export const investigateFocus = signal<InvestigateFocusState>(readPersistedFocus());

export function updateInvestigateFocus(patch: Partial<InvestigateFocusState>): void {
  const next = {...investigateFocus.value, ...patch};
  investigateFocus.value = next;
  if (typeof localStorage !== 'undefined') {
    try { localStorage.setItem(FOCUS_STORAGE_KEY, JSON.stringify(next)); } catch { /* cuota llena */ }
  }
}

export const liveSessions = computed(() =>
  sessions.value.filter(s => !s.deleted).sort((a, b) => b.startedAt - a.startedAt),
);
export const liveRules = computed(() =>
  rules.value.filter(r => !r.deleted).sort((a, b) => b.updatedAt - a.updatedAt),
);
export const liveHypotheses = computed(() =>
  hypotheses.value.filter(h => !h.deleted).sort((a, b) => b.updatedAt - a.updatedAt),
);
export const liveSources = computed(() =>
  sources.value.filter(s => !s.deleted).sort((a, b) => b.importedAt - a.importedAt),
);
export const liveLearnings = computed(() =>
  learnings.value.filter(l => !l.deleted).sort((a, b) => b.createdAt - a.createdAt),
);

const newId = (prefix: string) => `${prefix}:${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

/** Carga las colecciones de inteligencia, investigaciones vivas y política activa desde IndexedDB v4. */
export async function loadIntelligence(): Promise<void> {
  const [ses, rul, hyp, src, lrn, hc, saved] = await Promise.all([
    all('sessions').catch(() => [] as SessionRecord[]),
    all('rules').catch(() => [] as WatchRule[]),
    all('hypotheses').catch(() => [] as HypothesisRecord[]),
    all('sources').catch(() => [] as DataSourceRecord[]),
    all('learnings').catch(() => [] as LearningCycleRecord[]),
    getMeta<HardCaseRecord[]>('hardCases').catch(() => undefined),
    getMeta<SavedInvestigation[]>('saved-investigations').catch(() => undefined),
    loadRuntimePolicy().catch(() => runtimePolicy.value),
  ]);
  sessions.value = ses;
  rules.value = rul;
  hypotheses.value = hyp;
  sources.value = src;
  learnings.value = lrn;
  hardCases.value = Array.isArray(hc) ? hc : [];
  savedInvestigations.value = Array.isArray(saved) ? saved : [];
}

/** Recalcula las investigaciones guardadas vivas al entrar sesiones o tablas nuevas. */
export async function refreshSavedInvestigations(): Promise<SavedInvestigation[]> {
  if (!savedInvestigations.value.length) return [];
  const now = Date.now();
  const count = liveSessions.value.length;
  let anyChanged = false;
  const next = savedInvestigations.value.map(item => {
    const res = investigateLocally(item.question, liveSessions.value, liveSources.value, liveRules.value, liveHypotheses.value);
    const shifted = res.answer !== item.lastAnswer || count !== item.lastSessionCount;
    if (shifted) anyChanged = true;
    return {
      ...item,
      lastAnswer: res.answer,
      lastSessionCount: count,
      lastUpdatedAt: now,
      changedSinceSave: item.changedSinceSave || shifted,
    };
  });
  savedInvestigations.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta('saved-investigations', next).catch(() => {});
  return anyChanged ? next : savedInvestigations.value;
}

/** Guarda una pregunta como investigación viva que se actualiza al llegar nuevos datos. */
export async function saveInvestigation(question: string): Promise<SavedInvestigation> {
  const clean = question.trim();
  const res = investigateLocally(clean, liveSessions.value, liveSources.value, liveRules.value, liveHypotheses.value);
  const now = Date.now();
  const count = liveSessions.value.length;
  const existing = savedInvestigations.value.find(x => x.question.toLowerCase() === clean.toLowerCase());
  const record: SavedInvestigation = existing
    ? {...existing, lastAnswer: res.answer, lastSessionCount: count, lastUpdatedAt: now, changedSinceSave: false}
    : {
      id: newId('inv'),
      question: clean,
      lastAnswer: res.answer,
      lastSessionCount: count,
      lastUpdatedAt: now,
      changedSinceSave: false,
    };
  const next = [record, ...savedInvestigations.value.filter(x => x.id !== record.id)].slice(0, 20);
  savedInvestigations.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta('saved-investigations', next).catch(() => {});
  return record;
}

export async function acknowledgeSavedInvestigation(id: string): Promise<void> {
  const next = savedInvestigations.value.map(x => x.id === id ? {...x, changedSinceSave: false} : x);
  savedInvestigations.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta('saved-investigations', next).catch(() => {});
}

export async function removeSavedInvestigation(id: string): Promise<void> {
  const next = savedInvestigations.value.filter(x => x.id !== id);
  savedInvestigations.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta('saved-investigations', next).catch(() => {});
}

/** Importa una copia JSON portátil (p. ej. exportada desde iPhone al iPad) sin borrar datos existentes. */
export async function importBackupJson(payload: unknown): Promise<{imported: number; stores: Record<string, number>; excludedVideos: number}> {
  const report = await importAll(payload);
  await loadIntelligence();
  return report;
}

/** Actualiza los metadatos de vídeo local de una sesión (p. ej. al revincular o liberar copia local). */
export async function updateSessionVideoMeta(sessionId: string, videoMeta: SessionRecord['videoMeta']): Promise<void> {
  const existing = sessions.value.find(s => s.id === sessionId);
  if (!existing) return;
  const updated: SessionRecord = {...existing, videoMeta, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') await put('sessions', [updated]);
  sessions.value = sessions.value.map(s => s.id === sessionId ? updated : s);
}

/** Actualiza una sesión existente tras re-analizarla con nuevas zonas o parámetros. */
export async function updateSessionRecord(updated: SessionRecord): Promise<void> {
  if (typeof indexedDB !== 'undefined') await put('sessions', [updated]);
  sessions.value = sessions.value.map(s => s.id === updated.id ? updated : s);
  await refreshSavedInvestigations().catch(() => {});
}

/**
 * Guarda una sesión y dispara automáticamente la cadena de inteligencia:
 * 1) evalúa las reglas activas y actualiza sus líneas base («lo habitual»);
 * 2) contrasta hipótesis abiertas con predicciones pendientes;
 * 3) busca patrones nuevos al acumular sesiones o fuentes;
 * 4) actualiza las investigaciones guardadas vivas.
 */
export async function saveSession(input: SessionRecord): Promise<{
  session: SessionRecord;
  triggeredCount: number;
  evaluatedHypotheses: HypothesisRecord[];
  newPatterns: HypothesisRecord[];
}> {
  const activeRules = liveRules.value.filter(r => r.enabled);
  const extraEvents: SessionEvent[] = [];
  const updatedRules: WatchRule[] = [];

  for (const rule of activeRules) {
    const hits = evaluateRuleOnSession(rule, input, rule.baselineValues);
    if (!hits.length) continue;
    const nextBaseline = [...rule.baselineValues];
    for (const hit of hits) {
      if (Number.isFinite(hit.value)) nextBaseline.push(hit.value);
      if (hit.alert) {
        extraEvents.push({
          ...hit.event,
          id: newId('evr'),
          ruleId: rule.id,
        });
      }
    }
    updatedRules.push({...rule, baselineValues: nextBaseline.slice(-40), updatedAt: Date.now()});
  }

  const mergedEvents = [...input.events, ...extraEvents].sort((a, b) => a.atSec - b.atSec);
  const anomalyCount = mergedEvents.filter(e => e.severity === 'anomaly').length;
  const session: SessionRecord = {
    ...input,
    events: mergedEvents,
    summary: {
      ...input.summary,
      eventCount: mergedEvents.length,
      anomalyCount,
    },
    updatedAt: Date.now(),
  };

  if (typeof indexedDB !== 'undefined') await put('sessions', [session]);
  sessions.value = [...sessions.value.filter(s => s.id !== session.id), session];

  if (updatedRules.length) {
    if (typeof indexedDB !== 'undefined') await put('rules', updatedRules);
    const byId = new Map(updatedRules.map(r => [r.id, r]));
    rules.value = rules.value.map(r => byId.get(r.id) ?? r);
  }

  // Contrastar hipótesis con predicción abierta
  const evalResult = evaluateHypothesesAgainstSession(liveHypotheses.value, session);
  const evaluated = evalResult.evaluated.map(e => e.hypothesis);
  if (evaluated.length) {
    if (typeof indexedDB !== 'undefined') await put('hypotheses', evaluated);
    const byId = new Map(evaluated.map(h => [h.id, h]));
    hypotheses.value = hypotheses.value.map(h => byId.get(h.id) ?? h);
  }

  // Descubrir patrones nuevos por iniciativa propia
  const discovered = discoverPatterns(liveSessions.value, liveSources.value, liveHypotheses.value);
  const newPatterns: HypothesisRecord[] = [];
  if (discovered.length) {
    const now = Date.now();
    for (const d of discovered) {
      newPatterns.push({...d, id: newId('hyp'), createdAt: now, updatedAt: now});
    }
    if (typeof indexedDB !== 'undefined') await put('hypotheses', newPatterns);
    hypotheses.value = [...hypotheses.value, ...newPatterns];
  }

  // Actualizar investigaciones guardadas vivas
  await refreshSavedInvestigations().catch(() => {});

  return {session, triggeredCount: extraEvents.length, evaluatedHypotheses: evaluated, newPatterns};
}

export async function removeSession(id: string): Promise<void> {
  const existing = sessions.value.find(s => s.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') {
    await put('sessions', [deleted]);
    await deleteMedia(id).catch(() => {});
  }
  sessions.value = sessions.value.map(s => s.id === id ? deleted : s);
}

/** Compila y guarda una regla natural en español sin código. */
export async function addNaturalRule(text: string, zones: ZoneDef[] = []): Promise<WatchRule> {
  const compiled = compileNaturalRule(text, zones);
  const now = Date.now();
  const rule: WatchRule = {...compiled, id: newId('rul'), createdAt: now, updatedAt: now};
  if (typeof indexedDB !== 'undefined') await put('rules', [rule]);
  rules.value = [...rules.value, rule];
  return rule;
}

export async function toggleRule(id: string): Promise<void> {
  const existing = rules.value.find(r => r.id === id);
  if (!existing) return;
  const updated = {...existing, enabled: !existing.enabled, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') await put('rules', [updated]);
  rules.value = rules.value.map(r => r.id === id ? updated : r);
}

export async function removeRule(id: string): Promise<void> {
  const existing = rules.value.find(r => r.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') await put('rules', [deleted]);
  rules.value = rules.value.map(r => r.id === id ? deleted : r);
}

/** Importa una tabla CSV/TSV como fuente externa relacionable con sesiones. */
export async function addCsvSource(name: string, csvText: string, linkedSceneTag?: string): Promise<DataSourceRecord> {
  const parsed = parseCsv(csvText);
  if (!parsed.columns.length || !parsed.rows.length) {
    throw new Error('El CSV debe incluir cabecera y al menos una fila de datos.');
  }
  const now = Date.now();
  const record: DataSourceRecord = {
    id: newId('src'),
    name: name.trim().slice(0, 120) || 'tabla.csv',
    kind: 'csv',
    columns: parsed.columns,
    rows: parsed.rows.slice(0, 500),
    linkedSceneTag: linkedSceneTag?.trim() || undefined,
    importedAt: now,
    updatedAt: now,
  };
  if (typeof indexedDB !== 'undefined') await put('sources', [record]);
  sources.value = [...sources.value, record];

  // Buscar correlaciones y actualizar investigaciones vivas inmediatamente
  const discovered = discoverPatterns(liveSessions.value, liveSources.value, liveHypotheses.value);
  if (discovered.length) {
    const added = discovered.map(d => ({...d, id: newId('hyp'), createdAt: now, updatedAt: now}));
    if (typeof indexedDB !== 'undefined') await put('hypotheses', added);
    hypotheses.value = [...hypotheses.value, ...added];
  }
  await refreshSavedInvestigations().catch(() => {});
  return record;
}

export async function removeSource(id: string): Promise<void> {
  const existing = sources.value.find(s => s.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') await put('sources', [deleted]);
  sources.value = sources.value.map(s => s.id === id ? deleted : s);
}

export async function addHypothesis(
  input: Omit<HypothesisRecord, 'id' | 'createdAt' | 'updatedAt'>,
): Promise<HypothesisRecord> {
  const now = Date.now();
  const record: HypothesisRecord = {...input, id: newId('hyp'), createdAt: now, updatedAt: now};
  if (typeof indexedDB !== 'undefined') await put('hypotheses', [record]);
  hypotheses.value = [...hypotheses.value, record];
  return record;
}

export async function updateHypothesisStatus(id: string, status: HypothesisRecord['status']): Promise<void> {
  const existing = hypotheses.value.find(h => h.id === id);
  if (!existing) return;
  const updated = {...existing, status, updatedAt: Date.now()};
  if (typeof indexedDB !== 'undefined') await put('hypotheses', [updated]);
  hypotheses.value = hypotheses.value.map(h => h.id === id ? updated : h);
}

/** Busca patrones de forma proactiva sobre todas las sesiones y tablas actuales. */
export async function runPatternDiscovery(): Promise<HypothesisRecord[]> {
  const discovered = discoverPatterns(liveSessions.value, liveSources.value, liveHypotheses.value);
  if (!discovered.length) return [];
  const now = Date.now();
  const added = discovered.map(d => ({...d, id: newId('hyp'), createdAt: now, updatedAt: now}));
  if (typeof indexedDB !== 'undefined') await put('hypotheses', added);
  hypotheses.value = [...hypotheses.value, ...added];
  return added;
}

let lastHardCaseAt = 0;

/** Registra pasivamente casos dudosos de baja confianza sin molestar al usuario (máx. 1 cada 12 s). */
export async function recordHardCase(entry: Omit<HardCaseRecord, 'id' | 'at'>): Promise<void> {
  const now = Date.now();
  if (now - lastHardCaseAt < 12_000) return;
  lastHardCaseAt = now;
  const record: HardCaseRecord = {...entry, id: newId('hc'), at: now};
  const next = [...hardCases.value.slice(-79), record];
  hardCases.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta('hardCases', next).catch(() => {});
}

/** Genera una propuesta de ciclo de mejora auditada (casos difíciles, tracking, ruido o re-escaneo retroactivo). */
export async function runLearningCycle(): Promise<LearningCycleRecord | null> {
  const proposal = proposeLearningCycle(hardCases.value, liveSessions.value, liveRules.value, runtimePolicy.value);
  if (!proposal) return null;
  const now = Date.now();
  const record: LearningCycleRecord = {...proposal, id: newId('lrn'), createdAt: now, updatedAt: now};
  if (typeof indexedDB !== 'undefined') await put('learnings', [record]);
  learnings.value = [...learnings.value, record];
  return record;
}

/**
 * Adopta realmente un ciclo de mejora:
 * - Aplica su `policyPatch` sobre `runtimePolicy` (cambia el comportamiento real de T4, Tracker u Observer).
 * - Actualiza las líneas base de reglas si trae `ruleBaselineUpdates`.
 * - Anota hallazgos retroactivos en las sesiones afectadas (etiquetados con `addedByCycleId`).
 */
export async function adoptLearningCycle(id: string): Promise<LearningCycleRecord | null> {
  const existing = learnings.value.find(l => l.id === id);
  if (!existing || existing.status === 'adopted') return existing ?? null;
  const now = Date.now();

  const previousPolicy: RuntimePolicy = JSON.parse(JSON.stringify(runtimePolicy.value));
  const previousRuleBaselines: Record<string, number[]> = {};
  const injectedEventIds: {sessionId: string; eventId: string}[] = [];

  // 1. Aplicar parche real sobre RuntimePolicy
  if (existing.policyPatch && Object.keys(existing.policyPatch).length > 0) {
    await applyRuntimePatch(existing.policyPatch as RuntimePolicyPatch, existing.id);
  }

  // 2. Actualizar líneas base de reglas si procede
  if (existing.ruleBaselineUpdates) {
    const changedRules: WatchRule[] = [];
    for (const [ruleId, nextBase] of Object.entries(existing.ruleBaselineUpdates)) {
      const r = rules.value.find(x => x.id === ruleId);
      if (!r) continue;
      previousRuleBaselines[ruleId] = [...r.baselineValues];
      changedRules.push({...r, baselineValues: [...nextBase], updatedAt: now});
    }
    if (changedRules.length) {
      if (typeof indexedDB !== 'undefined') await put('rules', changedRules);
      const byId = new Map(changedRules.map(r => [r.id, r]));
      rules.value = rules.value.map(r => byId.get(r.id) ?? r);
    }
  }

  // 3. Inyectar hallazgos retroactivos reales en las sesiones afectadas (etiquetados para rollback)
  if (existing.retroactiveFindings.length > 0) {
    const bySession = new Map<string, typeof existing.retroactiveFindings>();
    for (const rf of existing.retroactiveFindings) {
      const list = bySession.get(rf.sessionId) ?? [];
      list.push(rf);
      bySession.set(rf.sessionId, list);
    }
    const changedSessions: SessionRecord[] = [];
    for (const [sid, list] of bySession) {
      const s = sessions.value.find(x => x.id === sid && !x.deleted);
      if (!s) continue;
      const newEvents: SessionEvent[] = list
        .filter(rf => !s.events.some(e => e.addedByCycleId === existing.id && Math.abs(e.atSec - rf.atSec) < 0.05))
        .map(rf => {
          const eid = newId('evc');
          injectedEventIds.push({sessionId: sid, eventId: eid});
          return {
            id: eid,
            atSec: Math.min(s.durationSec, Math.max(0, rf.atSec)),
            kind: 'anomaly',
            title: 'Hallazgo retroactivo (ciclo adoptado)',
            detail: rf.note,
            severity: 'notable',
            addedByCycleId: existing.id,
          };
        });
      if (!newEvents.length) continue;
      const merged = [...s.events, ...newEvents].sort((a, b) => a.atSec - b.atSec);
      changedSessions.push({
        ...s,
        events: merged,
        summary: {
          ...s.summary,
          eventCount: merged.length,
          anomalyCount: merged.filter(e => e.severity === 'anomaly').length,
        },
        updatedAt: now,
      });
    }
    if (changedSessions.length) {
      if (typeof indexedDB !== 'undefined') await put('sessions', changedSessions);
      const byId = new Map(changedSessions.map(s => [s.id, s]));
      sessions.value = sessions.value.map(s => byId.get(s.id) ?? s);
    }
  }

  const updated: LearningCycleRecord = {
    ...existing,
    status: 'adopted',
    rollbackSnapshot: {
      previousPolicy,
      previousRuleBaselines,
      injectedEventIds,
    },
    updatedAt: now,
  };
  if (typeof indexedDB !== 'undefined') await put('learnings', [updated]);
  learnings.value = learnings.value.map(l => l.id === id ? updated : l);
  return updated;
}

/**
 * Revierte un ciclo adoptado DE FORMA NO DESTRUCTIVA:
 * - Recalcula `runtimePolicy` desde cero reaplicando únicamente el resto de ciclos que siguen adoptados,
 *   de modo que revertir el ciclo A NUNCA borra el efecto del ciclo B.
 * - Restaura las líneas base de reglas tocadas por este ciclo.
 * - Retira únicamente los eventos retroactivos inyectados por este ciclo.
 */
export async function revertLearningCycle(id: string): Promise<LearningCycleRecord | null> {
  const existing = learnings.value.find(l => l.id === id);
  if (!existing) return null;
  const now = Date.now();
  const snap = existing.rollbackSnapshot as {
    previousPolicy?: Partial<RuntimePolicy>;
    previousRuleBaselines?: Record<string, number[]>;
    injectedEventIds?: {sessionId: string; eventId: string}[];
  } | undefined;

  const updated: LearningCycleRecord = {...existing, status: 'reverted', updatedAt: now};
  const nextLearnings = learnings.value.map(l => l.id === id ? updated : l);

  // 1. Recalcular RuntimePolicy de forma no destructiva conservando los demás ciclos adoptados
  const remainingAdopted = nextLearnings
    .filter(l => !l.deleted && l.status === 'adopted' && l.policyPatch)
    .sort((a, b) => a.createdAt - b.createdAt);
  await recomputeRuntimePolicy(remainingAdopted);

  // 2. Restaurar líneas base previas de reglas tocadas por este ciclo
  if (snap?.previousRuleBaselines && Object.keys(snap.previousRuleBaselines).length > 0) {
    const restoredRules: WatchRule[] = [];
    for (const [ruleId, prevBase] of Object.entries(snap.previousRuleBaselines)) {
      const r = rules.value.find(x => x.id === ruleId);
      if (!r) continue;
      restoredRules.push({...r, baselineValues: [...prevBase], updatedAt: now});
    }
    if (restoredRules.length) {
      if (typeof indexedDB !== 'undefined') await put('rules', restoredRules);
      const byId = new Map(restoredRules.map(r => [r.id, r]));
      rules.value = rules.value.map(r => byId.get(r.id) ?? r);
    }
  }

  // 3. Retirar únicamente los eventos inyectados por este ciclo
  const injectedBySession = new Map<string, Set<string>>();
  for (const item of snap?.injectedEventIds ?? []) {
    const set = injectedBySession.get(item.sessionId) ?? new Set<string>();
    set.add(item.eventId);
    injectedBySession.set(item.sessionId, set);
  }
  const restoredSessions: SessionRecord[] = [];
  for (const s of sessions.value) {
    const ids = injectedBySession.get(s.id);
    const hasTag = s.events.some(e => e.addedByCycleId === existing.id || (ids && ids.has(e.id)));
    if (!hasTag) continue;
    const filtered = s.events.filter(e => e.addedByCycleId !== existing.id && !(ids && ids.has(e.id)));
    restoredSessions.push({
      ...s,
      events: filtered,
      summary: {
        ...s.summary,
        eventCount: filtered.length,
        anomalyCount: filtered.filter(e => e.severity === 'anomaly').length,
      },
      updatedAt: now,
    });
  }
  if (restoredSessions.length) {
    if (typeof indexedDB !== 'undefined') await put('sessions', restoredSessions);
    const byId = new Map(restoredSessions.map(s => [s.id, s]));
    sessions.value = sessions.value.map(s => byId.get(s.id) ?? s);
  }

  if (typeof indexedDB !== 'undefined') await put('learnings', [updated]);
  learnings.value = nextLearnings;
  return updated;
}

/** Carga el conjunto interactivo de demostración (claramente marcado con prefijo demo-). */
export async function loadDemoData(): Promise<{sessions: number; rules: number; sources: number; hypotheses: number}> {
  const bundle = buildDemoBundle();
  await Promise.all([
    put('sessions', bundle.sessions),
    put('rules', bundle.rules),
    put('sources', bundle.sources),
    put('hypotheses', bundle.hypotheses),
  ]);
  const merge = <T extends {id: string}>(cur: T[], incoming: T[]) => {
    const ids = new Set(incoming.map(x => x.id));
    return [...cur.filter(x => !ids.has(x.id)), ...incoming];
  };
  sessions.value = merge(sessions.value, bundle.sessions);
  rules.value = merge(rules.value, bundle.rules);
  sources.value = merge(sources.value, bundle.sources);
  hypotheses.value = merge(hypotheses.value, bundle.hypotheses);
  await refreshSavedInvestigations().catch(() => {});
  return {
    sessions: bundle.sessions.length,
    rules: bundle.rules.length,
    sources: bundle.sources.length,
    hypotheses: bundle.hypotheses.length,
  };
}

/** Elimina únicamente los registros del conjunto interactivo de demostración. */
export async function clearDemoData(): Promise<void> {
  const now = Date.now();
  const markDeleted = <T extends {id: string; deleted?: boolean; updatedAt: number}>(list: T[]) =>
    list.filter(x => x.id.startsWith('demo-') && !x.deleted).map(x => ({...x, deleted: true, updatedAt: now}));
  const dSes = markDeleted(sessions.value);
  const dRul = markDeleted(rules.value);
  const dSrc = markDeleted(sources.value);
  const dHyp = markDeleted(hypotheses.value);
  await Promise.all([
    put('sessions', dSes),
    put('rules', dRul),
    put('sources', dSrc),
    put('hypotheses', dHyp),
  ]);
  const apply = <T extends {id: string}>(list: T[], changed: T[]) => {
    const byId = new Map(changed.map(x => [x.id, x]));
    return list.map(x => byId.get(x.id) ?? x);
  };
  sessions.value = apply(sessions.value, dSes);
  rules.value = apply(rules.value, dRul);
  sources.value = apply(sources.value, dSrc);
  hypotheses.value = apply(hypotheses.value, dHyp);
}
