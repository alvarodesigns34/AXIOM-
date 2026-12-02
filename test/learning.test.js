import assert from 'node:assert/strict';
import test from 'node:test';
import {classify, dimension, evaluate, validateExamples} from '../src/learning.js';

function vector(...values) {
  return [...values, ...Array(dimension - values.length).fill(0)];
}
function sample(id,label,embedding,fields = {}) {
  return {id,label,vector:embedding,session:id,split:'train',...fields};
}

test('reconoce una clase cercana y rechaza insuficiencia y ambigüedad', () => {
  const mug = sample('m','taza',vector(1,0,0));
  const pen = sample('p','lápiz',vector(0,1,0));
  const similar = sample('s','vaso',vector(0.98,Math.sqrt(1 - 0.98 ** 2),0));
  assert.equal(classify(vector(0.8,0.6,0),[mug,pen]).label,'taza');
  assert.equal(classify(vector(0,0,1),[mug,pen]).label,null);
  assert.equal(classify(vector(1,0,0),[mug,similar]).label,null);
});

test('acepta un negativo difícil como evidencia de rechazo', () => {
  const embeddings = [
    sample('m','taza',vector(0.8,0.6)),
    sample('n','juguete',vector(0.85,Math.sqrt(1 - 0.85 ** 2)),{negative:true})
  ];
  assert.equal(classify(vector(1,0),embeddings).label,null);
});

test('evalúa ejemplos retenidos y cuenta desconocidos por separado', () => {
  const examples = [
    sample('train-a','taza',vector(1,0,0)),
    sample('test-a','taza',vector(0.8,0.6,0),{split:'test'}),
    sample('test-b','nueva',vector(0,0,1),{split:'test'}),
    sample('test-c','taza',vector(0.6,0.8,0),{split:'test'})
  ];
  validateExamples(examples);
  assert.deepEqual(evaluate(examples),[
    {label:'taza',correct:1,total:2,predicted:1},{label:null,correct:1,total:1,predicted:2}
  ]);
});

test('rechaza una sesión compartida entre evaluación y entrenamiento', () => {
  const train = sample('m','taza',vector(1,0));
  const heldOut = sample('n','juguete',vector(0,1),{split:'test',session:'m'});
  assert.throws(() => validateExamples([train,heldOut]),/Una sesión/);
});

test('rechaza ejemplos duplicados, vectores dañados y metadatos inválidos', () => {
  const valid = sample('m','taza',vector(1,0));
  assert.throws(() => validateExamples([valid,valid]),/inválido/);
  assert.throws(() => validateExamples([{...valid,photo:'data:image/png;base64,abc'}]),/inválido/);
  assert.throws(() => validateExamples([sample('m','taza',vector(NaN))]),/inválido/);
  assert.throws(() => validateExamples([sample('m','taza',vector(2))]),/inválido/);
  assert.throws(() => validateExamples([sample('m','taza',vector(1),{negative:'true'})]),/inválido/);
});
