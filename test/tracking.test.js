import assert from 'node:assert/strict';
import test from 'node:test';
import {Tracker} from '../src/tracking.js';

function object(x, categoryName = 'sports ball') {
  return {boundingBox:{originX:x,originY:30,width:40,height:40},categories:[{categoryName}]};
}

test('conserva una pista coherente y expira una ausencia larga', () => {
  const tracker = new Tracker();
  const [first] = tracker.update([object(20)],1);
  const [second] = tracker.update([object(26)],1.2);
  assert.equal(first.id,second.id);
  assert.equal(second.observations,2);
  assert.equal(tracker.update([object(26)],2.3)[0].observations,1);
});

test('reserva cada pista para una caja del mismo tipo', () => {
  const tracker = new Tracker();
  const [first] = tracker.update([object(20)],1);
  const [closest, other, different] = tracker.update([object(20),object(23),object(20,'cup')],1.2);
  assert.equal(closest.id,first.id);
  assert.notEqual(other.id,first.id);
  assert.notEqual(different.id,first.id);
});
