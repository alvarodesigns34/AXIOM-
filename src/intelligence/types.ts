import type {ProvisionalObservation} from './progressive.ts';
// Contratos de la plataforma de inteligencia experimental de AXIOM:
// sesiones de observación, trayectorias crudas re-interrogables, reglas sin código,
// fuentes externas (CSV/sensores), hipótesis verificables y ciclos de mejora auditados.
import type {Box} from '../core/types.ts';

export interface ZoneDef {
  id: string;
  name: string;
  kind: 'zone' | 'line';
  box: Box;
}

export interface TrajectoryPoint {
  /** Segundos desde el inicio de la sesión. */
  t: number;
  /** Coordenadas normalizadas en el fotograma (0..1). */
  x: number;
  y: number;
  /** Coordenadas métricas en el plano calibrado (metros), si hubo calibración. */
  mx?: number;
  my?: number;
}

export interface RampAnalysis {
  valid: boolean;
  reason?: string;
  samples: number;
  durationSec: number;
  path: number;
  unit: 'm' | 'norm';
  /** Método 1: velocidad media OLS (m/s o u/s). */
  speedOls: number;
  /** Método 2: velocidad mediana robusta Theil-Sen para contraste cruzado. */
  speedRobust: number;
  /** Incertidumbre 95 % de la velocidad media. */
  speedIc95: [number, number];
  /** Acuerdo entre ambos estimadores. */
  methodAgreement: 'coinciden' | 'difieren';
  methodDeltaPct: number;
  /** Aceleración media estimada por ajuste cuadrático (m/s² o u/s²). */
  accel: number;
  accelIc95: [number, number];
  /** Desviación lateral respecto al rumbo inicial: tramo inicial [0..60 %] vs final [60..100 %]. */
  lateralEarlyMax: number;
  lateralEndMax: number;
  lateralEndSigned: number;
  lateralDirection: 'izquierda' | 'derecha' | 'recto';
  driftedBeforeEnd: boolean;
}

export interface PendulumAnalysis {
  valid: boolean;
  reason?: string;
  samples: number;
  durationSec: number;
  cycles: number;
  /** Método 1: período por cruces por equilibrio interpolados (s). */
  periodZeroCross: number;
  /** Método 2: período por picos extremos (s). */
  periodPeaks: number | null;
  periodIc95: [number, number];
  frequencyHz: number;
  methodAgreement: 'coinciden' | 'difieren' | 'unico';
  methodDeltaPct: number | null;
  /** Longitud equivalente L = g·(T/2π)² (m), solo si la incertidumbre del período <= 15 %. */
  equivalentLengthM: number | null;
  /** Tendencia de amplitud: negativa = amortiguación. */
  dampingRatio: number;
}

export interface TrajectoryRecord {
  id: string;
  trackId: number;
  label: string;
  conceptId: string | null;
  startSec: number;
  endSec: number;
  dwellSec: number;
  points: TrajectoryPoint[];
  ramp?: RampAnalysis;
  pendulum?: PendulumAnalysis;
}

export type SessionEventKind =
  | 'appeared'
  | 'disappeared'
  | 'moved'
  | 'stopped'
  | 'zone_enter'
  | 'zone_exit'
  | 'line_cross'
  | 'scene_change'
  | 'camera_moved'
  | 'session_gap'
  | 'rule_trigger'
  | 'anomaly'
  | 'measurement';

export interface SessionEvent {
  id: string;
  atSec: number;
  kind: SessionEventKind;
  title: string;
  detail: string;
  severity: 'info' | 'notable' | 'anomaly';
  trackId?: number;
  zoneId?: string;
  ruleId?: string;
  metricValue?: number;
  metricUnit?: string;
  zScore?: number;
  box?: Box;
  /** Miniatura JPEG compacta de evidencia (<= 20 KB, sin EXIF). */
  thumb?: string;
  /** Si el evento fue añadido al adoptar un ciclo de aprendizaje retroactivo (permite revertirlo exactamente). */
  addedByCycleId?: string;
}

export interface AggregateMetrics {
  /** Recuento agregado por intervalo de tiempo (p. ej. bloques de 10 s). */
  bins: {tSec: number; count: number}[];
  /** Entradas agregadas por zona sin identificar trayectorias individuales. */
  zoneEntries: Record<string, number>;
  /** Cruces agregados por línea o zona. */
  lineCrossings: Record<string, number>;
  /** Permanencia media agregada en segundos. */
  meanDwellSec: number;
}

export interface SceneSetup {
  sceneTag: string;
  name: string;
  zones: ZoneDef[];
  privacyMode: 'personal' | 'aggregate';
  calibrationRef?: {width: number; height: number};
  updatedAt: number;
}

export interface SavedInvestigation {
  id: string;
  question: string;
  lastAnswer: string;
  lastSessionCount: number;
  lastUpdatedAt: number;
  changedSinceSave: boolean;
}

export interface OutboundAuditEntry {
  id: string;
  at: number;
  mode: string;
  model: string;
  bytesSent: number;
  summary: string;
  toolsIncluded?: string[];
  costMicroUsd: number | null;
  cached: boolean;
}

export interface SessionRecord {
  id: string;
  title: string;
  /** Etiqueta de escena/experimento para comparar sesiones entre sí (p. ej. "rampa-1", "pendulo", "mesa"). */
  sceneTag: string;
  mode: 'observe' | 'ramp' | 'pendulum' | 'zones' | 'demo' | 'video';
  /** Modo de privacidad: 'aggregate' omite miniaturas y trayectorias individuales, conservando solo métricas agregadas. */
  privacyMode?: 'personal' | 'aggregate';
  /** Métricas estrictamente agregadas cuando privacyMode === 'aggregate'. */
  aggregate?: AggregateMetrics;
  /** Referencia opcional al nombre del vídeo local importado (el archivo permanece solo en el dispositivo). */
  videoName?: string;
  /** Metadatos auditables del vídeo local (tamaño, tipo y si está persistido en este dispositivo). */
  videoMeta?: {
    sizeBytes: number;
    mimeType: string;
    totalDurationSec?: number;
    persistedLocally: boolean;
  };
  /** Calidad y fiabilidad técnica de la captura para contextualizar conclusiones e incertidumbre. */
  captureQuality?: {
    fps?: number;
    shakeEvents: number;
    lightShifts: number;
    referenceReliable: boolean;
    grade: 'alta' | 'media' | 'baja';
    note: string;
  };
  /** Tramo analizado cuando procede de un vídeo importado o re-análisis parcial. */
  trimRange?: [number, number];
  startedAt: number;
  endedAt: number;
  durationSec: number;
  calibrated: boolean;
  calibration?: {width: number; height: number; residual: number};
  sensor?: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number};
  zones: ZoneDef[];
  trajectories: TrajectoryRecord[];
  events: SessionEvent[];
  summary: {
    objectCount: number;
    eventCount: number;
    anomalyCount: number;
    changeScore: number;
    headline: string;
  };
  /** Cronología local de la grabación (luz, movimiento y objetos por instante), calculada en el dispositivo. */
  videoScan?: VideoScan;
  /** Observaciones provisionales acumuladas durante la grabación (locales, sin confirmar; el informe las contrasta). */
  provisional?: ProvisionalObservation[];
  /**
   * Presencia humana agregada y anónima por tramos (mandato §5.2): cuántas personas, densidad y reparto por tercios.
   * Nunca contiene posiciones, cajas, trayectorias ni identificadores.
   */
  people?: import('../perception/people.ts').PeopleBucket[];
  /** Revisión temporal exhaustiva por Mistral (tramos, memoria y cobertura medible), reanudable por fases. */
  review?: import('./review.ts').ReviewState;
  updatedAt: number;
  deleted?: boolean;
}

/**
 * Una muestra de la cronología de vídeo: instante, luz media (0–1), movimiento (0–1), objetos detectados [etiqueta, número]
 * y, si el motor de precisión está activo, conceptos de escena del vocabulario abierto (hipótesis sobre el fotograma entero).
 */
export interface VideoScanSample {
  t: number; luma: number; motion: number; objects: [string, number][]; cut?: boolean; scene?: string[];
  /** Personas visibles en el instante (estimación local y anónima; sin cajas ni identidades). */
  people?: number;
  /** Relaciones espaciales locales en ese instante («taza encima de mesa (probable)»). */
  rel?: string[];
  /** Muestra añadida por el refinamiento adaptativo (entre dos muestras uniformes con corte, actividad o cambio de objetos). */
  refined?: boolean;
}

export interface VideoScan {
  version: 1;
  createdAt: number;
  durationSec: number;
  stepSec: number;
  detector: string;
  /** Vocabulario abierto usado para `scene`, si lo hubo. */
  tagger?: string;
  /** Muestras añadidas por el refinamiento adaptativo (las demás son uniformes, cada `stepSec`). */
  refinedCount?: number;
  samples: VideoScanSample[];
  inventory: {label: string; firstSec: number; lastSec: number; frames: number; maxCount: number; presence: number}[];
  segments: {startSec: number; endSec: number; kind: 'actividad' | 'calma' | 'oscuro' | 'corte'}[];
}

export interface WatchRule {
  id: string;
  name: string;
  /** Frase original del usuario en español natural. */
  naturalText: string;
  enabled: boolean;
  trigger: 'zone_enter' | 'zone_exit' | 'line_cross' | 'dwell_gt' | 'speed_gt' | 'object_appears' | 'scene_change';
  sourceZone?: string;
  targetZone?: string;
  objectFilter?: string;
  measure: 'transit_time' | 'dwell_time' | 'speed' | 'count' | 'lateral_drift' | 'crossings';
  condition: 'anomaly_zscore' | 'gt' | 'lt';
  threshold: number;
  /** Histórico medido para aprender automáticamente «lo habitual». */
  baselineValues: number[];
  createdAt: number;
  updatedAt: number;
  deleted?: boolean;
}

export interface HypothesisRecord {
  id: string;
  title: string;
  statement: string;
  source: 'axiom' | 'mistral' | 'user';
  status: 'open' | 'supported' | 'refuted' | 'inconclusive';
  /**
   * Naturaleza de la afirmación: rango esperado a partir de lo medido (predicción estadística), asociación entre dos
   * variables (correlación, no causa) o explicación de un mecanismo que solo una intervención controlada confirmaría.
   */
  kind?: 'prediccion' | 'correlacion' | 'causal';
  evidenceSessionIds: string[];
  prediction?: {
    metric: 'speed' | 'period' | 'transit_time' | 'anomaly_count' | 'lateral_drift';
    expectedRange: [number, number];
    unit: string;
    sceneTag?: string;
    evaluatedSessionId?: string;
    actualValue?: number;
    matched?: boolean;
  };
  createdAt: number;
  updatedAt: number;
  deleted?: boolean;
}

export interface DataSourceRecord {
  id: string;
  name: string;
  kind: 'csv' | 'sensor';
  columns: string[];
  rows: Record<string, string | number>[];
  linkedSceneTag?: string;
  importedAt: number;
  updatedAt: number;
  deleted?: boolean;
}

export interface HardCaseRecord {
  id: string;
  at: number;
  sessionId?: string;
  sceneTag?: string;
  kind: 'low_margin' | 'oscillating_label' | 'detector_disagreement' | 'unrecognized_recurring';
  detectorLabel: string | null;
  priorBest: string | null;
  priorScore: number;
  priorMargin: number;
  thumb?: string;
}

export interface LearningCycleRecord {
  id: string;
  createdAt: number;
  kind: 'hard_case_cluster' | 'rule_baseline' | 'pattern_discovery' | 'mistral_hypothesis' | 'tracking_stability' | 'scene_noise_calibration';
  /** Distingue entre acumular conocimiento sobre una escena concreta o mejorar una capacidad general del sistema. */
  scope?: 'scene' | 'general';
  status: 'proposed' | 'adopted' | 'reverted';
  title: string;
  explanation: string;
  source: 'local' | 'mistral';
  casesCount: number;
  beforeMetric: string;
  afterMetric: string;
  /** Parche real y acotado que se aplica sobre RuntimePolicy al adoptar. */
  policyPatch?: Record<string, unknown>;
  /** Actualizaciones reales de línea base sobre reglas existentes al adoptar. */
  ruleBaselineUpdates?: Record<string, number[]>;
  /** Informe de evaluación previa diferenciando prueba real en holdout frente a proyección. */
  validationReport?: {
    kind?: 'measured_holdout' | 'projection';
    evaluatedOn: string;
    beforeScore: string;
    afterScore: string;
    tradeoff?: string;
    regressionCheck: 'ok' | 'aviso';
    passed: boolean;
  };
  retroactiveFindings: {sessionId: string; sessionTitle: string; atSec: number; note: string}[];
  rollbackSnapshot?: Record<string, unknown>;
  updatedAt: number;
  deleted?: boolean;
}

export interface EvidenceRef {
  sessionId: string;
  sessionTitle: string;
  eventId?: string;
  atSec?: number;
  metric?: string;
  note: string;
}

export interface InvestigationResult {
  question: string;
  answer: string;
  findings: string[];
  evidence: EvidenceRef[];
  /** Declaración explícita de lo que sigue siendo incierto o requiere más observaciones. */
  uncertainty?: string;
  /** Si faltaba la escena o una medida concreta solicitada. */
  missingData?: string;
  /** Traza transparente de las herramientas ejecutadas para sostener la respuesta. */
  toolsUsed?: {name: string; summary: string}[];
  suggestedHypothesis?: {title: string; statement: string; prediction?: HypothesisRecord['prediction']};
  nextObservation?: string;
  source: 'local' | 'mistral';
  costMicroUsd?: number;
  steps?: number;
  /** Verificación local de cifras y citas de la respuesta de IA (0 USD). */
  verification?: {score: number; label: string; unsupported: string[]; corrected: boolean};
}
