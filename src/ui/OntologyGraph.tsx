// Grafo ontológico interactivo de AXIOM (inspirado en Palantir, estética Apple claro minimalista).
// Muestra Escenas, Sesiones/Vídeos, Objetos, Fuentes CSV, Reglas e Hipótesis con sus relaciones verificables;
// tocar cualquier nodo expone su procedencia y permite saltar directamente a la evidencia.
import {useMemo, useState} from 'preact/hooks';
import type {KnowledgeGraph, KnowledgeNode, NodeKind} from '../intelligence/ontology.ts';

interface Props {
  graph: KnowledgeGraph;
  selectedSessionId?: string | null;
  onSelectSession: (sessionId: string) => void;
}

const KIND_META: Record<NodeKind, {label: string; color: string; bg: string; col: number}> = {
  scene: {label: 'Escenas', color: '#0071e3', bg: 'rgba(0, 113, 227, 0.12)', col: 0},
  session: {label: 'Sesiones', color: '#1d1d1f', bg: 'rgba(29, 29, 31, 0.08)', col: 1},
  object: {label: 'Objetos', color: '#248a3d', bg: 'rgba(36, 138, 61, 0.12)', col: 2},
  source: {label: 'Fuentes', color: '#8944ab', bg: 'rgba(137, 68, 171, 0.12)', col: 2},
  rule: {label: 'Reglas', color: '#b25000', bg: 'rgba(178, 80, 0, 0.12)', col: 3},
  hypothesis: {label: 'Hipótesis', color: '#d70015', bg: 'rgba(215, 0, 21, 0.10)', col: 3},
};

const REL_LABELS: Record<string, string> = {
  belongs_to_scene: 'pertenece a',
  observed_in: 'observado en',
  correlates_with: 'correlaciona con',
  triggered_in: 'se disparó en',
  evidenced_by: 'respaldada por',
  regime_shift_at: 'cambio de régimen',
};

export function OntologyGraph({graph, selectedSessionId, onSelectSession}: Props) {
  const [filterKind, setFilterKind] = useState<NodeKind | 'all'>('all');
  const [selectedId, setSelectedId] = useState<string | null>(
    selectedSessionId ? `session:${selectedSessionId}` : (graph.nodes[0]?.id ?? null),
  );

  const visibleNodes = useMemo(() => {
    const base = filterKind === 'all' ? graph.nodes : graph.nodes.filter(n => n.kind === filterKind || n.kind === 'session');
    return base.slice(0, 28);
  }, [graph.nodes, filterKind]);

  const layout = useMemo(() => {
    const W = 720;
    const cols: KnowledgeNode[][] = [[], [], [], []];
    for (const n of visibleNodes) cols[KIND_META[n.kind].col]!.push(n);
    const trimmedCols = cols.map(c => c.slice(0, 10));
    const maxRows = Math.max(1, ...trimmedCols.map(c => c.length));
    const H = Math.max(240, maxRows * 44 + 36);
    const colX = [88, 272, 460, 632];
    const pos = new Map<string, {x: number; y: number; node: KnowledgeNode}>();
    trimmedCols.forEach((list, ci) => {
      const gap = H / (list.length + 1);
      list.forEach((node, ri) => {
        pos.set(node.id, {x: colX[ci]!, y: Math.round(gap * (ri + 1)), node});
      });
    });
    const edges = graph.edges.filter(e => pos.has(e.from) && pos.has(e.to));
    return {W, H, pos, edges, omitted: visibleNodes.length - pos.size};
  }, [visibleNodes, graph.edges]);

  const selectedNode: KnowledgeNode | null = (selectedId ? layout.pos.get(selectedId)?.node : null) ?? visibleNodes[0] ?? null;
  const connectedEdges = useMemo(() => {
    if (!selectedNode) return [];
    return layout.edges.filter(e => e.from === selectedNode.id || e.to === selectedNode.id);
  }, [selectedNode, layout.edges]);

  if (!graph.nodes.length) {
    return <p class="faint">Todavía no hay entidades suficientes para construir el grafo ontológico.</p>;
  }

  return (
    <div class="ontology-wrap">
      <div class="ontology-filters" role="group" aria-label="Filtrar entidades del grafo">
        <button type="button" class="quick-chip" aria-pressed={filterKind === 'all'} onClick={() => setFilterKind('all')}>
          Todo ({graph.nodes.length})
        </button>
        {(['scene', 'session', 'object', 'source', 'rule', 'hypothesis'] as NodeKind[]).map(k => {
          const count = graph.nodes.filter(n => n.kind === k).length;
          if (!count) return null;
          return (
            <button key={k} type="button" class="quick-chip" aria-pressed={filterKind === k} onClick={() => setFilterKind(k)}>
              {KIND_META[k].label} ({count})
            </button>
          );
        })}
      </div>

      <div class="ontology-canvas-box">
        <svg viewBox={`0 0 ${layout.W} ${layout.H}`} class="ontology-svg" role="img" aria-label="Grafo ontológico interactivo de AXIOM">
          {layout.edges.map((e, i) => {
            const a = layout.pos.get(e.from)!;
            const b = layout.pos.get(e.to)!;
            const hi = selectedNode && (e.from === selectedNode.id || e.to === selectedNode.id);
            const mx = (a.x + b.x) / 2;
            const path = `M ${a.x} ${a.y} C ${mx} ${a.y}, ${mx} ${b.y}, ${b.x} ${b.y}`;
            return (
              <path
                key={i}
                d={path}
                fill="none"
                stroke={hi ? '#0071e3' : 'rgba(29, 29, 31, 0.14)'}
                stroke-width={hi ? 2.2 : 1.15}
                stroke-dasharray={e.relation === 'regime_shift_at' ? '5 3' : undefined}
              />
            );
          })}
          {[...layout.pos.values()].map(({x, y, node}) => {
            const meta = KIND_META[node.kind];
            const isSel = selectedNode?.id === node.id;
            const label = node.label.length > 20 ? node.label.slice(0, 19) + '…' : node.label;
            return (
              <g
                key={node.id}
                transform={`translate(${x}, ${y})`}
                class="ontology-node"
                role="button"
                tabIndex={0}
                aria-label={`${meta.label}: ${node.label}`}
                onClick={() => setSelectedId(node.id)}
                onKeyDown={ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); setSelectedId(node.id); } }}
              >
                <rect
                  x={-72}
                  y={-18}
                  width={144}
                  height={36}
                  rx={12}
                  fill={isSel ? meta.color : '#ffffff'}
                  stroke={isSel ? meta.color : 'rgba(29, 29, 31, 0.12)'}
                  stroke-width={isSel ? 2 : 1}
                />
                <circle cx={-56} cy={0} r={4.5} fill={isSel ? '#ffffff' : meta.color} />
                <text x={-45} y={4} font-size="11.5" font-weight={isSel ? '600' : '500'} fill={isSel ? '#ffffff' : '#1d1d1f'}>
                  {label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      {layout.omitted > 0 && (
        <p class="faint">+{layout.omitted} entidad(es) adicional(es) en este filtro. Selecciona una categoría arriba para explorarlas en detalle.</p>
      )}

      {selectedNode && (
        <div class="ontology-detail card">
          <div class="row-between">
            <div>
              <span class="pill-tag" style={{background: KIND_META[selectedNode.kind].bg, color: KIND_META[selectedNode.kind].color}}>
                {KIND_META[selectedNode.kind].label}
              </span>
              <strong style={{marginLeft: '8px'}}>{selectedNode.label}</strong>
            </div>
            {selectedNode.kind === 'session' && (
              <button type="button" class="btn small primary" onClick={() => onSelectSession(selectedNode.id.replace(/^session:/, ''))}>
                Abrir sesión
              </button>
            )}
          </div>
          {connectedEdges.length > 0 && (
            <ul class="bullets" style={{marginTop: '8px'}}>
              {connectedEdges.slice(0, 6).map((e, i) => (
                <li key={i}>
                  <span class="faint">[{REL_LABELS[e.relation] ?? e.relation}]</span> {e.summary}
                  {e.provenance.sessionIds[0] && selectedNode.kind !== 'session' && (
                    <button
                      type="button"
                      class="link-inline"
                      onClick={() => onSelectSession(e.provenance.sessionIds[0]!)}
                    >
                      Ver evidencia
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
