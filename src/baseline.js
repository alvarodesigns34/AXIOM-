export const model = 'mobilenet-v3-small-f32-1';
export const dimension = 1024;
export const maxSamples = 1000;

export function similarity(a, b) {
  return a.reduce((sum, value, index) => sum + value * b[index], 0);
}

export function classify(vector, examples) {
  const scores = new Map();
  for (const example of examples) {
    const score = similarity(vector, example.vector);
    const label = example.negative ? null : example.label;
    scores.set(label, Math.max(scores.get(label) ?? -1, score));
  }
  const ranked = [...scores].sort((a,b) => b[1] - a[1]);
  const [label, score] = ranked[0] ?? [null, -1];
  const margin = score - (ranked[1]?.[1] ?? -1);
  return {label:score >= 0.75 && margin >= 0.05 ? label : null, score};
}

export function evaluate(examples) {
  const train = examples.filter(example => example.split === 'train');
  const heldOut = examples.filter(example => example.split === 'test');
  const labels = new Set(train.filter(example => !example.negative).map(example => example.label));
  const groups = new Map();
  function bucket(label) {
    if (!groups.has(label)) groups.set(label,{label,correct:0,total:0,predicted:0});
    return groups.get(label);
  }
  for (const example of heldOut) {
    const expected = !example.negative && labels.has(example.label) ? example.label : null;
    const actual = classify(example.vector, train).label;
    const reference = bucket(expected);
    reference.total++;
    reference.correct += Number(expected === actual);
    bucket(actual).predicted++;
  }
  return [...groups.values()];
}

