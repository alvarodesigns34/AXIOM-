// Grafo de conocimiento y procedencia de AXIOM:
// representa de forma duradera escenas, objetos, sesiones, fuentes externas, reglas, hipótesis
// y las relaciones derivadas con su procedencia verificable.
import type {DataSourceRecord, HypothesisRecord, SessionRecord, WatchRule} from './types.ts';
import {correlateSourcesWithSessions, sessionPrimaryMetric} from './sources.ts';
import {detectChangePoint} from '../lab/physics.ts';
import {num} from './es.ts';

export type NodeKind = 'scene' | 'object' | 'session' | 'source' | 'rule' | 'hypothesis';

export interface KnowledgeNode {
  id: string;
  kind: NodeKind;
  label: string;
  meta: Record<string, string | number | boolean>;
}

export interface KnowledgeEdge {
  from: string;
  to: string;
  relation:
    | 'belongs_to_scene'
    | 'observed_in'
    | 'correlates_with'
    | 'triggered_in'
    | 'evidenced_by'
    | 'regime_shift_at';
  weight: number;
  summary: string;
  provenance: {
    derivedBy: 'camera' | 'physics' | 'rule' | 'csv' | 'mistral' | 'user';
    sessionIds: string[];
    atSec?: number;
  };
}

export interface KnowledgeGraph {
  builtAt: number;
  nodes: KnowledgeNode[];
  edges: KnowledgeEdge[];
  summary: {
    scenes: number;
    objects: number;
    sessions: number;
    sources: number;
    hypotheses: number;
    edges: number;
  };
}

/** Construye el grafo actualizado con entidades, medidas, relaciones y procedencia verificable. */
export function buildKnowledgeGraph(
  sessions: SessionRecord[],
  sources: DataSourceRecord[],
  rules: WatchRule[],
  hypotheses: HypothesisRecord[],
): KnowledgeGraph {
  const activeSessions = sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const activeSources = sources.filter(s => !s.deleted);
  const activeRules = rules.filter(r => !r.deleted);
  const activeHyps = hypotheses.filter(h => !h.deleted);

  const nodeMap = new Map<string, KnowledgeNode>();
  const edges: KnowledgeEdge[] = [];

  const ensureNode = (node: KnowledgeNode) => {
    if (!nodeMap.has(node.id)) nodeMap.set(node.id, node);
  };

  // Escenas, sesiones y objetos observados
  const byScene = new Map<string, SessionRecord[]>();
  for (const s of activeSessions) {
    const sceneId = `scene:${s.sceneTag}`;
    const list = byScene.get(s.sceneTag) ?? [];
    list.push(s);
    byScene.set(s.sceneTag, list);

    ensureNode({id: sceneId, kind: 'scene', label: s.sceneTag, meta: {sessions: 0}});
    const m = sessionPrimaryMetric(s);
    ensureNode({
      id: `session:${s.id}`,
      kind: 'session',
      label: s.title,
      meta: {
        sceneTag: s.sceneTag,
        durationSec: s.durationSec,
        objects: s.summary.objectCount,
        anomalies: s.summary.anomalyCount,
        ...(m ? {metric: `${num(m.value, 2)} ${m.unit}`} : {}),
      },
    });
    edges.push({
      from: `session:${s.id}`,
      to: sceneId,
      relation: 'belongs_to_scene',
      weight: 1,
      summary: `${s.title} pertenece a «${s.sceneTag}».`,
      provenance: {derivedBy: 'camera', sessionIds: [s.id]},
    });

    const seenLabels = new Map<string, number>();
    for (const tr of s.trajectories) {
      const lbl = tr.label.trim().toLowerCase() || 'objeto';
      seenLabels.set(lbl, (seenLabels.get(lbl) ?? 0) + 1);
    }
    for (const [lbl, count] of seenLabels) {
      const objId = `object:${lbl}`;
      const existing = nodeMap.get(objId);
      if (existing) {
        existing.meta.occurrences = Number(existing.meta.occurrences ?? 0) + count;
      } else {
        ensureNode({id: objId, kind: 'object', label: lbl, meta: {occurrences: count}});
      }
      edges.push({
        from: objId,
        to: `session:${s.id}`,
        relation: 'observed_in',
        weight: count,
        summary: `«${lbl}» observado ${count} vez/veces en ${s.title}.`,
        provenance: {derivedBy: 'camera', sessionIds: [s.id]},
      });
    }
  }

  // Actualizar recuento de sesiones por escena y detectar cambios de régimen
  for (const [tag, list] of byScene) {
    const node = nodeMap.get(`scene:${tag}`);
    if (node) node.meta.sessions = list.length;
    if (list.length >= 4) {
      const counts = list.map(s => s.summary.objectCount);
      const cp = detectChangePoint(counts);
      if (cp.found && list[cp.index]) {
        const pivot = list[cp.index]!;
        edges.push({
          from: `scene:${tag}`,
          to: `session:${pivot.id}`,
          relation: 'regime_shift_at',
          weight: Number(cp.effectSize.toFixed(2)),
          summary: `Cambio de régimen en recuento de «${tag}» desde ${pivot.title}: ${num(cp.beforeMean, 1)} → ${num(cp.afterMean, 1)}.`,
          provenance: {derivedBy: 'physics', sessionIds: [pivot.id]},
        });
      }
    }
  }

  // Fuentes externas y correlaciones derivadas
  for (const src of activeSources) {
    ensureNode({
      id: `source:${src.id}`,
      kind: 'source',
      label: src.name,
      meta: {rows: src.rows.length, columns: src.columns.join(', ')},
    });
  }
  const corrs = correlateSourcesWithSessions(activeSources, activeSessions);
  for (const c of corrs) {
    const src = activeSources.find(s => s.name === c.sourceName);
    const sceneTag = src?.linkedSceneTag ?? activeSessions[0]?.sceneTag;
    if (!src || !sceneTag) continue;
    ensureNode({id: `scene:${sceneTag}`, kind: 'scene', label: sceneTag, meta: {}});
    edges.push({
      from: `source:${src.id}`,
      to: `scene:${sceneTag}`,
      relation: 'correlates_with',
      weight: Math.abs(c.r),
      summary: c.summary,
      provenance: {derivedBy: 'csv', sessionIds: activeSessions.filter(s => !src.linkedSceneTag || s.sceneTag === src.linkedSceneTag).map(s => s.id)},
    });
  }

  // Reglas y disparos registrados
  for (const r of activeRules) {
    ensureNode({id: `rule:${r.id}`, kind: 'rule', label: r.name, meta: {enabled: r.enabled, baseline: r.baselineValues.length}});
    for (const s of activeSessions) {
      const fired = s.events.filter(e => e.ruleId === r.id);
      if (fired.length) {
        edges.push({
          from: `rule:${r.id}`,
          to: `session:${s.id}`,
          relation: 'triggered_in',
          weight: fired.length,
          summary: `Regla «${r.name}» disparada ${fired.length} vez/veces en ${s.title}.`,
          provenance: {derivedBy: 'rule', sessionIds: [s.id], atSec: fired[0]!.atSec},
        });
      }
    }
  }

  // Hipótesis y sesiones que las sostienen o refutan
  for (const h of activeHyps) {
    ensureNode({id: `hypothesis:${h.id}`, kind: 'hypothesis', label: h.title, meta: {status: h.status, source: h.source}});
    for (const sid of h.evidenceSessionIds) {
      if (!activeSessions.some(s => s.id === sid)) continue;
      edges.push({
        from: `hypothesis:${h.id}`,
        to: `session:${sid}`,
        relation: 'evidenced_by',
        weight: h.status === 'supported' ? 1 : 0.6,
        summary: `Hipótesis «${h.title}» (${h.status}) apoyada en ${sid}.`,
        provenance: {derivedBy: h.source === 'mistral' ? 'mistral' : h.source === 'user' ? 'user' : 'physics', sessionIds: [sid]},
      });
    }
  }

  const nodes = [...nodeMap.values()];
  return {
    builtAt: Date.now(),
    nodes,
    edges,
    summary: {
      scenes: nodes.filter(n => n.kind === 'scene').length,
      objects: nodes.filter(n => n.kind === 'object').length,
      sessions: nodes.filter(n => n.kind === 'session').length,
      sources: nodes.filter(n => n.kind === 'source').length,
      hypotheses: nodes.filter(n => n.kind === 'hypothesis').length,
      edges: edges.length,
    },
  };
}

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

/** Consulta el subgrafo relevante alrededor de uno o varios términos (escena, objeto, hipótesis o fuente). */
export function queryGraphNeighborhood(graph: KnowledgeGraph, query: string) {
  const terms = norm(query).split(/[^a-z0-9_-]+/).filter(w => w.length >= 3);
  const matchedNodes = terms.length
    ? graph.nodes.filter(n => terms.some(t => norm(n.label).includes(t) || norm(n.id).includes(t)))
    : graph.nodes.slice(0, 12);
  const ids = new Set(matchedNodes.map(n => n.id));
  const matchedEdges = graph.edges.filter(e =>
    ids.has(e.from) || ids.has(e.to) || terms.some(t => norm(e.summary).includes(t)),
  );
  return {
    nodes: matchedNodes.slice(0, 14),
    edges: matchedEdges.slice(0, 18),
  };
}
