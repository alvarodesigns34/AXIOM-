// Política activa de ejecución de AXIOM: traduce mejoras aprendidas y montajes reutilizables
// en cambios reales, acotados y reversibles SIN destruir mejoras activas de otros ciclos.
import {signal} from '@preact/signals';
import {getMeta, setMeta} from '../memory/db.ts';
import type {LearningCycleRecord, OutboundAuditEntry, SceneSetup, ZoneDef} from './types.ts';

export interface RuntimePolicy {
  version: number;
  /** Capacidad general · umbral de confianza suave para sugerencias T4 (acotado [0,60..0,85]). */
  priorSoftConfidence: number;
  /** Capacidad general · margen mínimo para sugerencias T4 suaves (acotado [0,60..1,80]). */
  priorSoftMargin: number;
  /** Capacidad general · penalización por clase ante confusiones repetidas (acotado [-1,20..0]). */
  priorClassPenalty: Record<string, number>;
  /** Capacidad general · ventana de reenganche tras oclusión corta en Tracker (acotado [0,8..2,0] s). */
  trackMaxAgeSec: number;
  /** Capacidad general · IoU mínimo para fusionar cajas duplicadas de la misma clase ([0,65..0,92]). */
  trackDuplicateIou: number;
  /** Capacidad general · sensibilidad de cambio de escena compensado por luz ([0,14..0,38]). */
  sceneChangeThreshold: number;
  /** Capacidad general · umbral de detección de sacudida de cámara ([0,55..0,85]). */
  cameraShakeThreshold: number;
  /** Conocimiento de escena · zonas personalizadas recordadas por etiqueta de escena. */
  sceneZones: Record<string, ZoneDef[]>;
  /** Montajes reutilizables por escena (zonas, líneas, modo de privacidad y calibración). */
  sceneSetups: Record<string, SceneSetup>;
  /** Escena actualmente seleccionada para observar. */
  activeSceneTag: string;
  /** Identificadores de ciclos actualmente aplicados (para trazabilidad y recomposición sin pérdida). */
  activeCycleIds: string[];
  updatedAt: number;
}

export type RuntimePolicyPatch = Partial<Omit<RuntimePolicy, 'version' | 'updatedAt' | 'activeCycleIds'>>;

export const DEFAULT_RUNTIME_POLICY: RuntimePolicy = {
  version: 1,
  priorSoftConfidence: 0.68,
  priorSoftMargin: 0.8,
  priorClassPenalty: {},
  trackMaxAgeSec: 1.0,
  trackDuplicateIou: 0.78,
  sceneChangeThreshold: 0.22,
  cameraShakeThreshold: 0.68,
  sceneZones: {},
  sceneSetups: {},
  activeSceneTag: 'escena',
  activeCycleIds: [],
  updatedAt: 0,
};

const clamp = (v: number, lo: number, hi: number, fallback: number) =>
  typeof v === 'number' && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : fallback;

/** Valida y acota cualquier política para que ninguna mejora automática pueda desestabilizar la app. */
export function clampRuntimePolicy(input: Partial<RuntimePolicy> | null | undefined): RuntimePolicy {
  const src = input ?? {};
  const penalties: Record<string, number> = {};
  if (src.priorClassPenalty && typeof src.priorClassPenalty === 'object') {
    for (const [k, val] of Object.entries(src.priorClassPenalty)) {
      const cleanKey = k.trim().slice(0, 60);
      if (cleanKey && typeof val === 'number' && Number.isFinite(val)) {
        const clamped = Math.min(0, Math.max(-1.2, val));
        if (clamped < -0.01) penalties[cleanKey] = Number(clamped.toFixed(3));
      }
    }
  }
  const sceneZones: Record<string, ZoneDef[]> = {};
  if (src.sceneZones && typeof src.sceneZones === 'object') {
    for (const [tag, list] of Object.entries(src.sceneZones)) {
      if (Array.isArray(list)) sceneZones[tag.slice(0, 48)] = list.slice(0, 6);
    }
  }
  const sceneSetups: Record<string, SceneSetup> = {};
  if (src.sceneSetups && typeof src.sceneSetups === 'object') {
    for (const [tag, setup] of Object.entries(src.sceneSetups)) {
      if (setup && typeof setup === 'object' && Array.isArray(setup.zones)) {
        const cleanTag = tag.slice(0, 48);
        sceneSetups[cleanTag] = {
          sceneTag: cleanTag,
          name: String(setup.name || cleanTag).slice(0, 60),
          zones: setup.zones.slice(0, 6),
          privacyMode: setup.privacyMode === 'aggregate' ? 'aggregate' : 'personal',
          calibrationRef: setup.calibrationRef,
          updatedAt: typeof setup.updatedAt === 'number' ? setup.updatedAt : Date.now(),
        };
        sceneZones[cleanTag] = setup.zones.slice(0, 6);
      }
    }
  }
  return {
    version: 1,
    priorSoftConfidence: Number(clamp(src.priorSoftConfidence ?? DEFAULT_RUNTIME_POLICY.priorSoftConfidence, 0.6, 0.85, 0.68).toFixed(3)),
    priorSoftMargin: Number(clamp(src.priorSoftMargin ?? DEFAULT_RUNTIME_POLICY.priorSoftMargin, 0.6, 1.8, 0.8).toFixed(3)),
    priorClassPenalty: penalties,
    trackMaxAgeSec: Number(clamp(src.trackMaxAgeSec ?? DEFAULT_RUNTIME_POLICY.trackMaxAgeSec, 0.8, 2.0, 1.0).toFixed(2)),
    trackDuplicateIou: Number(clamp(src.trackDuplicateIou ?? DEFAULT_RUNTIME_POLICY.trackDuplicateIou, 0.65, 0.92, 0.78).toFixed(2)),
    sceneChangeThreshold: Number(clamp(src.sceneChangeThreshold ?? DEFAULT_RUNTIME_POLICY.sceneChangeThreshold, 0.14, 0.38, 0.22).toFixed(3)),
    cameraShakeThreshold: Number(clamp(src.cameraShakeThreshold ?? DEFAULT_RUNTIME_POLICY.cameraShakeThreshold, 0.55, 0.85, 0.68).toFixed(3)),
    sceneZones,
    sceneSetups,
    activeSceneTag: typeof src.activeSceneTag === 'string' && src.activeSceneTag.trim() ? src.activeSceneTag.trim().slice(0, 48) : 'escena',
    activeCycleIds: Array.isArray(src.activeCycleIds) ? src.activeCycleIds.filter(x => typeof x === 'string').slice(-30) : [],
    updatedAt: typeof src.updatedAt === 'number' ? src.updatedAt : Date.now(),
  };
}

export const runtimePolicy = signal<RuntimePolicy>({...DEFAULT_RUNTIME_POLICY});
export const outboundLog = signal<OutboundAuditEntry[]>([]);

const META_KEY = 'axiom-runtime-policy';
const AUDIT_KEY = 'axiom-outbound-audit';

async function persistPolicy(policy: RuntimePolicy): Promise<void> {
  if (typeof indexedDB === 'undefined') return;
  await setMeta(META_KEY, policy).catch(() => {});
}

export async function loadRuntimePolicy(): Promise<RuntimePolicy> {
  if (typeof indexedDB === 'undefined') return runtimePolicy.value;
  const [saved, audit] = await Promise.all([
    getMeta<Partial<RuntimePolicy>>(META_KEY).catch(() => undefined),
    getMeta<OutboundAuditEntry[]>(AUDIT_KEY).catch(() => undefined),
  ]);
  const next = clampRuntimePolicy(saved);
  runtimePolicy.value = next;
  outboundLog.value = Array.isArray(audit) ? audit : [];
  return next;
}

/** Registra de forma auditable cada envío real a Mistral (qué salió, tamaño y coste). */
export async function recordOutboundAudit(entry: Omit<OutboundAuditEntry, 'id' | 'at'>): Promise<void> {
  const full: OutboundAuditEntry = {
    ...entry,
    id: `out:${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    at: Date.now(),
  };
  const next = [full, ...outboundLog.value].slice(0, 50);
  outboundLog.value = next;
  if (typeof indexedDB !== 'undefined') await setMeta(AUDIT_KEY, next).catch(() => {});
}

/** Aplica un parche real sobre la política activa, devolviendo la instantánea previa. */
export async function applyRuntimePatch(
  patch: RuntimePolicyPatch,
  cycleId?: string,
): Promise<{previous: RuntimePolicy; next: RuntimePolicy}> {
  const previous: RuntimePolicy = JSON.parse(JSON.stringify(runtimePolicy.value));
  const mergedPenalties = {
    ...previous.priorClassPenalty,
    ...(patch.priorClassPenalty ?? {}),
  };
  const mergedZones = {
    ...previous.sceneZones,
    ...(patch.sceneZones ?? {}),
  };
  const mergedSetups = {
    ...previous.sceneSetups,
    ...(patch.sceneSetups ?? {}),
  };
  const activeCycleIds = cycleId
    ? [...previous.activeCycleIds.filter(id => id !== cycleId), cycleId]
    : previous.activeCycleIds;
  const next = clampRuntimePolicy({
    ...previous,
    ...patch,
    priorClassPenalty: mergedPenalties,
    sceneZones: mergedZones,
    sceneSetups: mergedSetups,
    activeCycleIds,
    updatedAt: Date.now(),
  });
  runtimePolicy.value = next;
  await persistPolicy(next);
  return {previous, next};
}

/**
 * Recompone la política general aplicando únicamente los ciclos que siguen adoptados,
 * conservando montajes/zonas de escena y los efectos de todas las demás mejoras activas.
 */
export async function recomputeRuntimePolicy(adoptedCycles: LearningCycleRecord[]): Promise<RuntimePolicy> {
  const cur = runtimePolicy.value;
  const ordered = [...adoptedCycles]
    .filter(c => !c.deleted && c.status === 'adopted')
    .sort((a, b) => a.createdAt - b.createdAt);

  let acc: RuntimePolicy = clampRuntimePolicy({
    ...DEFAULT_RUNTIME_POLICY,
    sceneZones: cur.sceneZones,
    sceneSetups: cur.sceneSetups,
    activeSceneTag: cur.activeSceneTag,
    activeCycleIds: [],
    updatedAt: Date.now(),
  });

  for (const cycle of ordered) {
    const patch = cycle.policyPatch as RuntimePolicyPatch | undefined;
    if (patch && Object.keys(patch).length > 0) {
      acc = clampRuntimePolicy({
        ...acc,
        ...patch,
        priorClassPenalty: {...acc.priorClassPenalty, ...(patch.priorClassPenalty ?? {})},
        sceneZones: {...acc.sceneZones, ...(patch.sceneZones ?? {})},
        sceneSetups: {...acc.sceneSetups, ...(patch.sceneSetups ?? {})},
        activeCycleIds: [...acc.activeCycleIds, cycle.id],
        updatedAt: Date.now(),
      });
    } else {
      acc = {...acc, activeCycleIds: [...acc.activeCycleIds, cycle.id]};
    }
  }

  runtimePolicy.value = acc;
  await persistPolicy(acc);
  return acc;
}

/** Restaura exactamente una política anterior (usado solo si no hay lista de ciclos). */
export async function restoreRuntimePolicy(snapshot: Partial<RuntimePolicy>): Promise<RuntimePolicy> {
  const restored = clampRuntimePolicy({...snapshot, updatedAt: Date.now()});
  runtimePolicy.value = restored;
  await persistPolicy(restored);
  return restored;
}

/** Guarda un montaje reutilizable de escena (zonas, líneas y modo de privacidad) y lo activa. */
export async function saveSceneSetup(setup: Omit<SceneSetup, 'updatedAt'>): Promise<SceneSetup> {
  const cleanTag = setup.sceneTag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  const full: SceneSetup = {
    ...setup,
    sceneTag: cleanTag,
    name: setup.name.trim().slice(0, 60) || cleanTag,
    zones: setup.zones.slice(0, 6),
    privacyMode: setup.privacyMode === 'aggregate' ? 'aggregate' : 'personal',
    updatedAt: Date.now(),
  };
  await applyRuntimePatch({
    activeSceneTag: cleanTag,
    sceneZones: {[cleanTag]: full.zones},
    sceneSetups: {[cleanTag]: full},
  });
  return full;
}

export function getSceneSetup(sceneTag?: string): SceneSetup | null {
  const tag = (sceneTag ?? runtimePolicy.value.activeSceneTag).trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  return runtimePolicy.value.sceneSetups[tag] ?? null;
}

export async function saveSceneZones(sceneTag: string, zones: ZoneDef[], privacyMode?: 'personal' | 'aggregate'): Promise<void> {
  const cleanTag = sceneTag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  const prev = runtimePolicy.value.sceneSetups[cleanTag];
  await saveSceneSetup({
    sceneTag: cleanTag,
    name: prev?.name ?? cleanTag,
    zones,
    privacyMode: privacyMode ?? prev?.privacyMode ?? 'personal',
    calibrationRef: prev?.calibrationRef,
  });
}

export function getSceneZones(sceneTag: string): ZoneDef[] | null {
  const cleanTag = sceneTag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  const z = runtimePolicy.value.sceneSetups[cleanTag]?.zones ?? runtimePolicy.value.sceneZones[cleanTag];
  return z && z.length ? z : null;
}

/** Solo para pruebas unitarias: restablece la política por defecto en memoria. */
export function _resetRuntimePolicyForTest(): void {
  runtimePolicy.value = clampRuntimePolicy(DEFAULT_RUNTIME_POLICY);
  outboundLog.value = [];
}
