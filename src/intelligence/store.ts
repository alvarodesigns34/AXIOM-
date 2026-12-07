// Almacén reactivo de inteligencia experimental de AXIOM (sesiones, reglas sin código,
// fuentes externas CSV/sensores, hipótesis verificables, casos difíciles y ciclos de mejora).
import {signal, computed} from '@preact/signals';
import {all, getMeta, put, setMeta} from '../memory/db.ts';
import type {
  DataSourceRecord, HardCaseRecord, HypothesisRecord, LearningCycleRecord,
  SessionEvent, SessionRecord, WatchRule, ZoneDef,
} from './types.ts';
import {compileNaturalRule, evaluateRuleOnSession} from './rules.ts';
import {evaluateHypothesesAgainstSession, discoverPatterns} from './hypotheses.ts';
import {proposeLearningCycle} from './learning.ts';
import {buildDemoBundle} from './demo.ts';
import {parseCsv} from './sources.ts';
import {
  applyRuntimePatch, loadRuntimePolicy, restoreRuntimePolicy, runtimePolicy,
  type RuntimePolicy, type RuntimePolicyPatch,
} from './runtime.ts';

export const sessions = signal<SessionRecord[]>([]);
export const rules = signal<WatchRule[]>([]);
export const hypotheses = signal<HypothesisRecord[]>([]);
export const sources = signal<DataSourceRecord[]>([]);
export const learnings = signal<LearningCycleRecord[]>([]);
export const hardCases = signal<HardCaseRecord[]>([]);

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

/** Carga las colecciones de inteligencia y la política activa desde IndexedDB v3. */
export async function loadIntelligence(): Promise<void> {
  const [ses, rul, hyp, src, lrn, hc] = await Promise.all([
    all('sessions').catch(() => [] as SessionRecord[]),
    all('rules').catch(() => [] as WatchRule[]),
    all('hypotheses').catch(() => [] as HypothesisRecord[]),
    all('sources').catch(() => [] as DataSourceRecord[]),
    all('learnings').catch(() => [] as LearningCycleRecord[]),
    getMeta<HardCaseRecord[]>('hardCases').catch(() => undefined),
    loadRuntimePolicy().catch(() => runtimePolicy.value),
  ]);
  sessions.value = ses;
  rules.value = rul;
  hypotheses.value = hyp;
  sources.value = src;
  learnings.value = lrn;
  hardCases.value = Array.isArray(hc) ? hc : [];
}

/**
 * Guarda una sesión y dispara automáticamente la cadena de inteligencia:
 * 1) evalúa las reglas activas y actualiza sus líneas base («lo habitual»);
 * 2) contrasta hipótesis abiertas con predicciones pendientes;
 * 3) busca patrones nuevos al acumular sesiones o fuentes.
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

  await put('sessions', [session]);
  sessions.value = [...sessions.value.filter(s => s.id !== session.id), session];

  if (updatedRules.length) {
    await put('rules', updatedRules);
    const byId = new Map(updatedRules.map(r => [r.id, r]));
    rules.value = rules.value.map(r => byId.get(r.id) ?? r);
  }

  // Contrastar hipótesis con predicción abierta
  const evalResult = evaluateHypothesesAgainstSession(liveHypotheses.value, session);
  const evaluated = evalResult.evaluated.map(e => e.hypothesis);
  if (evaluated.length) {
    await put('hypotheses', evaluated);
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
    await put('hypotheses', newPatterns);
    hypotheses.value = [...hypotheses.value, ...newPatterns];
  }

  return {session, triggeredCount: extraEvents.length, evaluatedHypotheses: evaluated, newPatterns};
}

export async function removeSession(id: string): Promise<void> {
  const existing = sessions.value.find(s => s.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  await put('sessions', [deleted]);
  sessions.value = sessions.value.map(s => s.id === id ? deleted : s);
}

/** Compila y guarda una regla natural en español sin código. */
export async function addNaturalRule(text: string, zones: ZoneDef[] = []): Promise<WatchRule> {
  const compiled = compileNaturalRule(text, zones);
  const now = Date.now();
  const rule: WatchRule = {...compiled, id: newId('rul'), createdAt: now, updatedAt: now};
  await put('rules', [rule]);
  rules.value = [...rules.value, rule];
  return rule;
}

export async function toggleRule(id: string): Promise<void> {
  const existing = rules.value.find(r => r.id === id);
  if (!existing) return;
  const updated = {...existing, enabled: !existing.enabled, updatedAt: Date.now()};
  await put('rules', [updated]);
  rules.value = rules.value.map(r => r.id === id ? updated : r);
}

export async function removeRule(id: string): Promise<void> {
  const existing = rules.value.find(r => r.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  await put('rules', [deleted]);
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
  await put('sources', [record]);
  sources.value = [...sources.value, record];

  // Buscar correlaciones inmediatamente al importar la fuente
  const discovered = discoverPatterns(liveSessions.value, liveSources.value, liveHypotheses.value);
  if (discovered.length) {
    const added = discovered.map(d => ({...d, id: newId('hyp'), createdAt: now, updatedAt: now}));
    await put('hypotheses', added);
    hypotheses.value = [...hypotheses.value, ...added];
  }
  return record;
}

export async function removeSource(id: string): Promise<void> {
  const existing = sources.value.find(s => s.id === id);
  if (!existing) return;
  const deleted = {...existing, deleted: true, updatedAt: Date.now()};
  await put('sources', [deleted]);
  sources.value = sources.value.map(s => s.id === id ? deleted : s);
}

export async function addHypothesis(
  input: Omit<HypothesisRecord, 'id' | 'createdAt' | 'updatedAt'>,
): Promise<HypothesisRecord> {
  const now = Date.now();
  const record: HypothesisRecord = {...input, id: newId('hyp'), createdAt: now, updatedAt: now};
  await put('hypotheses', [record]);
  hypotheses.value = [...hypotheses.value, record];
  return record;
}

export async function updateHypothesisStatus(id: string, status: HypothesisRecord['status']): Promise<void> {
  const existing = hypotheses.value.find(h => h.id === id);
  if (!existing) return;
  const updated = {...existing, status, updatedAt: Date.now()};
  await put('hypotheses', [updated]);
  hypotheses.value = hypotheses.value.map(h => h.id === id ? updated : h);
}

/** Busca patrones de forma proactiva sobre todas las sesiones y tablas actuales. */
export async function runPatternDiscovery(): Promise<HypothesisRecord[]> {
  const discovered = discoverPatterns(liveSessions.value, liveSources.value, liveHypotheses.value);
  if (!discovered.length) return [];
  const now = Date.now();
  const added = discovered.map(d => ({...d, id: newId('hyp'), createdAt: now, updatedAt: now}));
  await put('hypotheses', added);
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
  await setMeta('hardCases', next).catch(() => {});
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
 * - Guarda en `rollbackSnapshot` el estado previo exacto para revertir sin pérdida.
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
            atSec: rf.atSec,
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
 * Revierte realmente un ciclo adoptado restaurando la política previa, las líneas base de reglas
 * y retirando los eventos retroactivos añadidos por ese ciclo.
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

  // 1. Restaurar RuntimePolicy exacta anterior
  if (snap?.previousPolicy) {
    await restoreRuntimePolicy(snap.previousPolicy);
  }

  // 2. Restaurar líneas base previas de reglas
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

  // 3. Retirar eventos inyectados por este ciclo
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

  const updated: LearningCycleRecord = {...existing, status: 'reverted', updatedAt: now};
  if (typeof indexedDB !== 'undefined') await put('learnings', [updated]);
  learnings.value = learnings.value.map(l => l.id === id ? updated : l);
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
