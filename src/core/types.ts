// Contratos centrales de AXIOM. Cada observación y cada conocimiento lleva su procedencia y su estado.

export type Provenance = 'user' | 'assistant' | 'local-model' | 'migration';
export type ConceptKind = 'category' | 'instance';

/** Algo que AXIOM sabe reconocer: una categoría (taza) o un objeto concreto (mi taza azul). */
export interface Concept {
  id: string;
  name: string;
  kind: ConceptKind;
  /** Para instancias: la categoría a la que pertenecen, si se conoce. */
  parentId?: string | null;
  description?: string;
  attributes?: {name: string; value: string; source: Provenance}[];
  createdAt: number;
  updatedAt: number;
  deleted?: boolean;
}

/** Una vista enseñada. Los vectores dependen del extractor; la miniatura permite regenerarlos. */
export interface Example {
  id: string;
  conceptId: string;
  /** Un ejemplo negativo enseña "esto NO es el concepto" (casos confundibles). */
  negative?: boolean;
  /** Agrupa vistas capturadas en la misma sesión: nunca se usan para validarse entre sí. */
  group: string;
  source: Provenance;
  createdAt: number;
  /** Vectores por extractor (base64 de Float32). Nunca se mezclan espacios distintos. */
  vectors: Record<string, string>;
  /** JPEG opcional (≤ 224 px) para regenerar vectores con un extractor nuevo. Solo si el usuario lo autoriza. */
  thumb?: string;
  deleted?: boolean;
}

export type FactStatus = 'confirmed' | 'hypothesis' | 'rejected';
export const relationKinds = ['es_un', 'parte_de', 'tiene_parte', 'se_usa_para', 'material', 'relacionado_con', 'se_confunde_con'] as const;
export type RelationKind = typeof relationKinds[number];

/** Conocimiento semántico con procedencia: lo propuesto por Mistral es hipótesis hasta que el usuario lo confirma. */
export interface Fact {
  id: string;
  subject: string; // id de concepto
  relation: RelationKind;
  object: string; // texto libre o id de concepto (prefijo c:)
  status: FactStatus;
  source: Provenance;
  evidence?: string;
  createdAt: number;
  updatedAt: number;
  deleted?: boolean;
}

/** Resultado de una evaluación objetiva de la memoria (validación cruzada por sesiones). */
export interface Evaluation {
  id: string;
  at: number;
  extractor: string;
  method: string;
  knowledgeHash: string;
  concepts: number;
  examples: number;
  /** Aciertos sobre vistas de sesiones no usadas para enseñar. */
  heldOutCorrect: number;
  heldOutTotal: number;
  /** Rechazo correcto del conjunto de fondo (objetos ajenos). */
  backgroundRejected: number;
  backgroundTotal: number;
  perConcept: {conceptId: string; correct: number; total: number}[];
  confusions: {expected: string; predicted: string; count: number}[];
}

/** Punto de restauración del conocimiento. */
export interface KnowledgeVersion {
  id: string;
  at: number;
  reason: string;
  conceptIds: string[];
  exampleIds: string[];
  factIds: string[];
  evaluationId?: string;
}

export interface Box {x: number; y: number; w: number; h: number} // normalizado 0-1

/** Observación estructurada de una escena, combinable por la memoria y por Mistral. */
export interface SceneObject {
  trackId: number;
  box: Box;
  detector?: {label: string; score: number};
  recognized?: {conceptId: string; name: string; score: number; margin: number; stable: boolean};
  depth?: {relative: number};
  source: 'detector' | 'guide' | 'selection';
}

export interface SceneObservation {
  at: number;
  width: number;
  height: number;
  objects: SceneObject[];
  ocr?: string;
  relations: string[];
  provenance: string[];
}

export interface AssistantAnswer {
  summary?: string;
  label?: string;
  category?: string;
  answer?: string;
  confidence: 'baja' | 'media' | 'alta';
  evidence?: string[];
  distinguishing?: string[];
  grounding?: string[];
  alternatives?: {label: string; reason: string}[];
  attributes?: {name: string; value: string}[];
  relations: {relation: RelationKind; object: string}[];
  follow_up: string;
  refusal: string;
}

/** Respuesta del usuario a una interpretación de AXIOM. Ver src/learning/feedback.ts. */
export type FeedbackVerdict = 'correct' | 'wrong' | 'corrected' | 'category-only' | 'unknown-ok' | 'unsure';
export type FeedbackOutcome = 'hit' | 'false-unknown' | 'confusion' | 'true-reject' | 'false-positive' | 'ambiguous';

/** Memoria episódica: una interpretación, la respuesta del usuario y lo que AXIOM hizo con ella. */
export interface ExperienceRecord {
  id: string;
  at: number;
  group: string;
  verdict: FeedbackVerdict;
  /** Lo que el usuario dice que es (id de concepto) o null si no es nada de lo aprendido. */
  truth: string | null;
  outcome: FeedbackOutcome;
  predicted: {conceptId: string | null; best: string | null; score: number; margin: number; threshold: number; reason: string; policy: string};
  /** Vector de la observación por extractor (para evaluar políticas con datos reales). */
  vectors: Record<string, string>;
  thumb?: string;
  /** Ejemplos creados a partir de esta experiencia. */
  learned: string[];
  explanation: string;
  contradictions?: {conceptId: string; exampleIds: string[]; similarity: number; kind: 'opposite-label' | 'indistinguishable'}[];
  resolved?: boolean;
  deleted?: boolean;
}

/** Memoria de evaluación y de políticas: cada intento de mejora, adopción y vuelta atrás. */
export interface PolicyEvent {
  id: string;
  at: number;
  /** «proposed»: superó los criterios, pero espera la confirmación del usuario (no cambia la política). */
  kind: 'adopted' | 'rejected' | 'rollback' | 'restored' | 'proposed';
  /** Política vigente tras el evento. */
  config: {method: 'proto' | 'multiproto'; accept: {category: number; instance: number}; fallbackThreshold: number; negativeMargin?: number};
  previous?: PolicyEvent['config'];
  reason: string;
  /** Utilidad en la partición de selección (antes → después) y en la de auditoría, que no decide. */
  select?: [number, number];
  audit?: [number | null, number | null];
  candidates?: number;
  rejectedReasons?: string[];
  deleted?: boolean;
}
