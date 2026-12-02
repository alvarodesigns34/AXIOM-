import assert from 'node:assert/strict';

// Exact four-point prototype. Coordinates are normalized and correspond in corner order.
function solve(rows) {
  for (let column = 0; column < rows.length; column++) {
    let pivot = column;
    for (let i = column + 1; i < rows.length; i++) {
      if (Math.abs(rows[i][column]) > Math.abs(rows[pivot][column])) pivot = i;
    }
    if (Math.abs(rows[pivot][column]) < 1e-8) throw Error('Calibración degenerada');
    [rows[column],rows[pivot]] = [rows[pivot],rows[column]];
    const divisor = rows[column][column];
    rows[column] = rows[column].map(value => value / divisor);
    for (let i = 0; i < rows.length; i++) {
      if (i === column) continue;
      const factor = rows[i][column];
      rows[i] = rows[i].map((value,j) => value - factor * rows[column][j]);
    }
  }
  return rows.map(row => row.at(-1));
}

function calibrate(image, world) {
  const turns = image.map(([x,y],i) => {
    const [u,v] = image[(i+1)%4];
    const [p,q] = image[(i+2)%4];
    return (u-x)*(q-v) - (v-y)*(p-u);
  });
  if (!turns.every(turn => turn > 0.01) && !turns.every(turn => turn < -0.01)) {
    throw Error('Calibración degenerada');
  }
  const parameters = solve(image.flatMap(([u,v],i) => {
    const [x,y] = world[i];
    return [
      [u,v,1,0,0,0,-u*x,-v*x,x],
      [0,0,0,u,v,1,-u*y,-v*y,y]
    ];
  }));
  return point => project(parameters,point);
}

function project([a,b,c,d,e,f,g,h],[x,y]) {
  const scale = 1 + g*x + h*y;
  if (Math.abs(scale) < 1e-8) throw Error('Proyección al infinito');
  return [(a*x+b*y+c)/scale,(d*x+e*y+f)/scale];
}

function axisSpeed(values, times) {
  const mean = times.reduce((a,b) => a+b,0)/times.length;
  const centered = times.map(time => time - mean);
  const moment = centered.reduce((sum,t,i) => sum + t*values[i],0);
  return moment / centered.reduce((sum,t) => sum+t*t,0);
}

const world = [[0,0],[1,0],[1,1],[0,1]];
const simulatedCamera = [0.7,0.12,0.12,0.05,0.6,0.1,0.3,0.25];
const frameTimes = [0,0.12,0.27,0.40,0.57,0.72,0.85,1];
const speed = Math.hypot(0.55,0.2);
const points = frameTimes.map(t => [0.2+t*0.55,0.3+t*0.2]);
const image = world.map(point => project(simulatedCamera,point));
const clean = calibrate(image,world);
const delta = ([a,b],[x,y]) => Math.hypot(a-x,b-y);
assert.ok(delta(clean(project(simulatedCamera,[0.44,0.78])),[0.44,0.78]) < 1e-9);
assert.throws(() => calibrate([[0,0],[0.2,0],[0.4,0],[0.8,0]],world),/degenerada/);

// Seeded uniform annotation noise of up to two pixels per axis in a 768px image.
let state = 31;
function noisy(point) {
  return point.map(coordinate => {
    state = (Math.imul(state,1664525) + 1013904223) >>> 0;
    return coordinate + (2*state/2**32-1)*2/768;
  });
}
const estimated = [];
const validationError = [];
for (let run = 0; run < 500; run++) {
  const rectify = calibrate(image.map(noisy),world);
  const restored = points.map(point => rectify(noisy(project(simulatedCamera,point))));
  const independent = [0.44,0.78];
  validationError.push(delta(rectify(noisy(project(simulatedCamera,independent))),independent));
  const [vx,vy] = [0,1].map(axis => axisSpeed(restored.map(point => point[axis]),frameTimes));
  estimated.push(Math.hypot(vx,vy));
}
const rms = values => Math.sqrt(values.reduce((sum,value) => sum + value**2,0)/values.length);
const errors = estimated.map(value => value-speed);
estimated.sort((a,b) => a-b);
console.log(JSON.stringify({
  source:'simulation',
  trials:estimated.length,
  speedMetresPerSecond:speed,
  validationPointRmseMetres:rms(validationError),
  velocityRmseMetresPerSecond:rms(errors),
  simulated95PercentIntervalMetresPerSecond:[estimated[12],estimated[487]]
},null,2));
