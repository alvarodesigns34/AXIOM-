// Preferencias del usuario, guardadas en la memoria local (no se sincronizan).
import {signal, effect} from '@preact/signals';
import {getMeta, setMeta} from '../memory/db.ts';
import {saver, lowLightMode} from '../perception/live.ts';
import {setAutoAdoptPolicy} from '../memory/knowledge.ts';
import {setPriorEnabled, setPriorEngine, type VisionEngine} from '../perception/experimental.ts';

export interface Settings {
  /** Guardar una miniatura (≤ 160 px) de cada vista enseñada: permite cambiar de motor sin volver a enseñar. */
  saveThumbs: boolean;
  /** Incluir hechos confirmados del concepto en las preguntas a Mistral (se muestran antes de enviar). */
  shareMemoryContext: boolean;
  saver: boolean;
  showPerf: boolean;
  autoSync: boolean;
  /** Adoptar sin preguntar las políticas que superen la evaluación (por defecto, solo se proponen). */
  autoPolicy: boolean;
  /** Reconocimiento visual ampliado de categorías cotidianas (AXIOM 3.0). Activado por defecto con carga perezosa al abrir cámara o foto. */
  experimentalModels: boolean;
  /** Motor visual local: 'fast' (T4 v3 · 23 MB · ~0,9 s) o 'precision' (SigLIP 2 B/16 Q4 · 63 MB · ~2,5 s, 3× más acierto real). */
  visionEngine: VisionEngine;
  /** Guardar el vídeo de cada grabación en este dispositivo (solo en modo personal; nunca en Calle agregada). */
  recordVideo: boolean;
  /** Realce automático con poca luz (noche, farolas): ganancia, gamma y balance de blancos antes de detectar y reconocer. */
  lowLight: 'auto' | 'off';
  /** Lectura provisional de Mistral durante la grabación (hasta 2 consultas por grabación; desactivada por defecto). */
  liveMistral?: boolean;
  /** Versión de migración de preferencias locales. */
  settingsVersion?: number;
}

const defaults: Settings = {saveThumbs: true, shareMemoryContext: true, saver: false, showPerf: false, autoSync: true, autoPolicy: false, experimentalModels: true, visionEngine: 'fast', recordVideo: true, lowLight: 'auto', liveMistral: false, settingsVersion: 2};
export const settings = signal<Settings>(defaults);
let ready = false;
let lastExperimental = defaults.experimentalModels;
let lastEngine: VisionEngine = defaults.visionEngine;

export async function loadSettings() {
  const saved = await getMeta<Partial<Settings>>('settings').catch(() => undefined);
  const migrated = saved && (saved.settingsVersion ?? 1) < 2
    ? {...defaults, ...saved, experimentalModels: true, settingsVersion: 2}
    : {...defaults, ...saved};
  settings.value = migrated;
  lastExperimental = settings.value.experimentalModels;
  lastEngine = settings.value.visionEngine;
  ready = true;
  if (saved && (saved.settingsVersion ?? 1) < 2) void setMeta('settings', migrated).catch(() => {});
}

export function setSetting<K extends keyof Settings>(key: K, value: Settings[K]) {
  settings.value = {...settings.value, [key]: value};
}

effect(() => {
  const value = settings.value;
  saver.value = value.saver;
  lowLightMode.value = value.lowLight ?? 'auto';
  setAutoAdoptPolicy(value.autoPolicy);
  if (ready) {
    if (value.visionEngine !== lastEngine) {
      lastEngine = value.visionEngine;
      lastExperimental = value.experimentalModels;
      void setPriorEngine(value.visionEngine, value.experimentalModels);
    } else if (value.experimentalModels !== lastExperimental) {
      lastExperimental = value.experimentalModels;
      void setPriorEnabled(value.experimentalModels);
    }
    void setMeta('settings', value).catch(() => {});
  }
});
