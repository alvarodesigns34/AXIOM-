/// <reference types="node" />
// Modo Grabar: formato de grabación, fotogramas clave para la IA y calidad de captura nocturna.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pickRecordingType, extensionFor} from '../../src/intelligence/recorder.ts';
import {pickKeyframeTimes} from '../../src/intelligence/video.ts';
import {assessCaptureQuality} from '../../src/intelligence/observer.ts';
import type {SessionRecord} from '../../src/intelligence/types.ts';

test('elige MP4 (Safari iOS) antes que WebM y devuelve null si no se puede grabar', () => {
  assert.equal(pickRecordingType(t => t.startsWith('video/mp4')), 'video/mp4;codecs=avc1.42E01E');
  assert.equal(pickRecordingType(t => t === 'video/webm'), 'video/webm');
  assert.equal(pickRecordingType(() => false), null);
  assert.equal(extensionFor('video/mp4;codecs=avc1'), 'mp4');
  assert.equal(extensionFor('video/webm;codecs=vp9'), 'webm');
});

test('los fotogramas clave para la IA priorizan anomalías y no se repiten', () => {
  const session = {durationSec: 60, events: [
    {atSec: 5, severity: 'info'}, {atSec: 40.2, severity: 'anomaly'}, {atSec: 40.6, severity: 'notable'}, {atSec: 12, severity: 'notable'},
  ]} as unknown as SessionRecord;
  assert.deepEqual(pickKeyframeTimes(session), [12, 40.2]);
  const quiet = {durationSec: 30, events: []} as unknown as SessionRecord;
  assert.deepEqual(pickKeyframeTimes(quiet), [10.5, 21]);
});

test('la calidad de captura declara la poca luz y baja de «alta» a «media» si domina', () => {
  const base = {shakeEvents: 0, lightShifts: 0, referenceReliable: true};
  assert.equal(assessCaptureQuality({...base, lowLightFraction: 0.1}).grade, 'alta');
  const night = assessCaptureQuality({...base, lowLightFraction: 0.8});
  assert.equal(night.grade, 'media');
  assert.match(night.note, /poca luz: realce nocturno en el 80 %/);
});
