export {classify, dimension, evaluate, maxSamples, model, similarity} from './baseline.js';
import {dimension,maxSamples,similarity} from './baseline.js';

export function validateExamples(examples) {
  if (!Array.isArray(examples) || examples.length > maxSamples) throw Error('Tamaño de memoria inválido.');
  if (examples.filter(item => item?.image).length > 150) throw Error('Máximo de 150 recortes guardados.');
  const sessions = new Map();
  const ids = new Set();
  const fields = new Set(['id','label','session','split','negative','vector','kind','image','createdAt']);
  for (const example of examples) {
    if (!example || Object.keys(example).some(key => !fields.has(key)) || typeof example.id !== 'string' || !example.id || example.id.length > 80 ||
        typeof example.label !== 'string' || !example.label.trim() || example.label.length > 60 ||
        typeof example.session !== 'string' || !example.session || example.session.length > 80 ||
        (example.negative !== undefined && typeof example.negative !== 'boolean') ||
        (example.kind !== undefined && !['category','instance'].includes(example.kind)) ||
        (example.createdAt !== undefined && (!Number.isSafeInteger(example.createdAt) || example.createdAt < 0)) ||
        (example.image !== undefined && (typeof example.image !== 'string' || example.image.length > 42000 ||
          !/^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(example.image))) ||
        !['train','calibration','test'].includes(example.split) || ids.has(example.id) ||
        !Array.isArray(example.vector) || example.vector.length !== dimension ||
        !example.vector.every(Number.isFinite) ||
        Math.abs(similarity(example.vector, example.vector) - 1) > 0.01) {
      throw Error('Hay un ejemplo inválido o repetido.');
    }
    if (sessions.has(example.session) && sessions.get(example.session) !== example.split) {
      throw Error('Una sesión aparece tanto en entrenamiento como en evaluación.');
    }
    ids.add(example.id);
    sessions.set(example.session, example.split);
  }
}
