// Preferencias del usuario, guardadas en la memoria local (no se sincronizan).
import {signal, effect} from '@preact/signals';
import {getMeta, setMeta} from '../memory/db.ts';
import {saver} from '../perception/live.ts';
import {setAutoAdoptPolicy} from '../memory/knowledge.ts';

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
}

const defaults: Settings = {saveThumbs: true, shareMemoryContext: true, saver: false, showPerf: false, autoSync: true, autoPolicy: false};
export const settings = signal<Settings>(defaults);
let ready = false;

export async function loadSettings() {
  settings.value = {...defaults, ...(await getMeta<Partial<Settings>>('settings').catch(() => undefined))};
  ready = true;
}

export function setSetting<K extends keyof Settings>(key: K, value: Settings[K]) {
  settings.value = {...settings.value, [key]: value};
}

effect(() => {
  const value = settings.value;
  saver.value = value.saver;
  setAutoAdoptPolicy(value.autoPolicy);
  if (ready) void setMeta('settings', value).catch(() => {});
});
