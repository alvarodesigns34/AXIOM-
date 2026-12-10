// Candidatos de T6 para «Comprobar con Mistral»: lo que T6 afirma y lo que casi afirma, sin repetir nombres.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {vocabCandidates, _setVocabForTest} from '../../src/perception/experimental.ts';

test('sin vocabulario cargado no hay candidatos', () => {
  _setVocabForTest(null);
  assert.deepEqual(vocabCandidates(new Float32Array(4)), []);
});
