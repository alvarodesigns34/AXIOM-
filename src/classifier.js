import {similarity} from './baseline.js';
import {fitRidge} from './ridge.js';

export const classifierVersion = 'adaptive-1';
const settings = {threshold:0.75, margin:0.05, method:'neighbors'};
const keyOf = example => example.negative ? null : (example.kind === 'instance' ? 'i:' : 'c:') + example.label;

function normalized(values) {
  const scale = Math.sqrt(similarity(values,values)) || 1;
  return values.map(value => value / scale);
}

function looseClasses(examples) {
  const groups = new Map();
  for (const example of examples) {
    if (example.split !== 'train') continue;
    const key = keyOf(example);
    if (!groups.has(key)) groups.set(key,{key,label:key === null ? null : example.label,kind:example.kind ?? 'category',vectors:[]});
    groups.get(key).vectors.push(example.vector);
  }
  return [...groups.values()].map(group => {
    const center = new Float32Array(group.vectors[0].length);
    for (const vector of group.vectors) {
      for (let i=0;i<center.length;i++) center[i] += vector[i];
    }
    return {...group,center:normalized(center)};
  });
}

function neighbors(vector, vectors) {
  let first = -1;
  let second = -1;
  let third = -1;
  for (const reference of vectors) {
    const score = similarity(vector,reference);
    if (score > first) [first,second,third] = [score,first,second];
    else if (score > second) [second,third] = [score,second];
    else if (score > third) third = score;
  }
  if (vectors.length === 1) return first;
  if (vectors.length === 2) return 0.75*first + 0.25*second;
  return 0.65*first + 0.25*second + 0.10*third;
}

function rank(groups,vector,method,ridge) {
  const scores = groups.map(group => {
    const neighbor = neighbors(vector,group.vectors);
    let score=neighbor;
    if (group.key!==null && group.kind!=='instance' && method==='centroid') score=similarity(vector,group.center);
    if (method==='ridge' && ridge) score=ridge(group.key,vector);
    return {key:group.key,label:group.label,kind:group.kind,score};
  });
  const known = scores.filter(item => item.key !== null).sort((a,b) => b.score - a.score);
  const best = known[0] ?? {key:null,label:null,kind:null,score:-1};
  const competitor = Math.max(known[1]?.score ?? -1,scores.find(item => item.key === null)?.score ?? -1);
  return {...best,margin:best.score - competitor};
}

function accept(result,policy) {
  const threshold = result.kind === 'instance' ? Math.max(0.82,policy.threshold) : policy.threshold;
  return result.score >= threshold && result.margin >= policy.margin ? result.key : null;
}

function calibrate(groups,examples,ridge,methods) {
  const known = new Set(groups.filter(group => group.key !== null).map(group => group.key));
  const calibration = examples.filter(item => item.split === 'calibration').map(item => {
    const key = keyOf(item);
    return {item,expected:known.has(key) ? key : null};
  });
  const positives = calibration.filter(entry => entry.expected !== null);
  const negatives = calibration.filter(entry => entry.expected === null);
  if (new Set(positives.map(({item}) => item.session)).size < 3 ||
      new Set(negatives.map(({item}) => item.session)).size < 3) {
    return {...settings,calibrated:false};
  }
  let best;
  for (const method of methods) {
    const rows = calibration.map(({item,expected}) => ({candidate:rank(groups,item.vector,method,ridge),expected}));
    for (const threshold of [0.85,0.75,0.65,0.55,0.45,0.35,0.25,0.15,0.05]) {
      for (const margin of [0.15,0.1,0.05,0.025]) {
        const policy = {threshold,margin,method,calibrated:true};
        let correct = 0;
        let falseAccept = 0;
        for (const row of rows) {
          const actual = accept(row.candidate,policy);
          if (row.expected === null) falseAccept += Number(actual !== null);
          else correct += Number(actual === row.expected);
        }
        const objective = (correct/positives.length + 1 - falseAccept/negatives.length)/2;
        if (!best || objective > best.objective ||
            (objective === best.objective && falseAccept < best.falseAccept)) {
          best = {...policy,objective,falseAccept};
        }
      }
    }
  }
  return best;
}

export function trainClassifier(examples,manualPolicy,experimentMethods) {
  const groups = looseClasses(examples);
  const methods=experimentMethods ?? ['neighbors','centroid'];
  const ridge=methods.includes('ridge') ? fitRidge(groups) : null;
  const candidates=methods.filter(method=>method!=='ridge' || ridge);
  const policy=manualPolicy ?? calibrate(groups,examples,ridge,candidates);
  return {
    policy, classes:groups.filter(group => group.key !== null).length,
    predict(vector) {
      const match = rank(groups,vector,policy.method,ridge);
      const accepted = accept(match,policy);
      return {...match,key:accepted,label:accepted ? match.label : null};
    }
  };
}

export function compareEvaluation(examples,learner,baseline) {
  const train = examples.filter(item => item.split === 'train');
  const keys = new Set(train.map(keyOf));
  const heldOut = examples.filter(item => item.split === 'test');
  const rows = new Map();
  const totals = {known:0,unknown:0,recognized:0,rejected:0,baselineRecognized:0,baselineRejected:0,accepted:0,correct:0};
  const groupFor = key => {
    if (!rows.has(key)) rows.set(key,{key,label:key?.slice(2) ?? null,correct:0,total:0,predicted:0});
    return rows.get(key);
  };
  for (const item of heldOut) {
    const key = keyOf(item);
    const expected = keys.has(key) ? key : null;
    const result = learner.predict(item.vector).key;
    const old = baseline(item.vector,train).label;
    const bucket = groupFor(expected);
    bucket.total++;
    bucket.correct += Number(expected === result);
    groupFor(result).predicted++;
    totals.correct += Number(expected === result);
    totals.accepted += Number(result !== null);
    if (expected !== null) {
      totals.known++;
      totals.recognized += Number(expected === result);
      totals.baselineRecognized += Number(old === item.label);
    } else {
      totals.unknown++;
      totals.rejected += Number(result === null);
      totals.baselineRejected += Number(old === null);
    }
  }
  return {rows:[...rows.values()],totals};
}

export function exampleGuidance(examples,vector,label,kind,negative) {
  const match = examples.find(example => similarity(example.vector,vector) >= 0.995);
  if (match) {
    const same = match.label === label && (match.kind ?? 'category') === kind && Boolean(match.negative) === negative;
    return same ? 'Ya hay una vista casi idéntica en la memoria.' :
      'Una vista casi idéntica tiene otra etiqueta. Revisa el ejemplo guardado.';
  }
  return null;
}
