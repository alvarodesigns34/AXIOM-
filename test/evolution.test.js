import test from 'node:test';
import assert from 'node:assert/strict';
import {trainClassifier,compareEvaluation} from '../src/classifier.js';
import {classify} from '../src/baseline.js';
import {estimateMotion,planarCalibration} from '../src/geometry.js';
import {LiveLearning} from '../src/live-learning.js';
const item=(id,label,vector,split='train',extra={})=>({id,session:id,label,vector,split,...extra});
const vector=(x,y)=>[x,y,Math.sqrt(Math.max(0,1-x*x-y*y))];

test('calibrates independently of held-out samples and improves known recall in a controlled case',()=>{
  const examples=[
    item('a','vaso',[1,0,0]),item('b','taza',[0,1,0]),
    ...[0.52,0.54,0.49].map((x,i)=>item('positive'+i,'vaso',vector(x,0),'calibration')),
    ...[0.08,0.12,0.1].map((x,i)=>item('negative'+i,'otro',vector(x,0),'calibration',{negative:true})),
    item('held-v','vaso',vector(0.55,0),'test'),item('held-x','otro',vector(0.05,0),'test',{negative:true})
  ];
  const learner=trainClassifier(examples);
  assert.equal(learner.policy.calibrated,true);
  assert.deepEqual(learner.policy,trainClassifier(examples.slice(0,-2)).policy);
  const {totals}=compareEvaluation(examples,learner,classify);
  assert.deepEqual([totals.recognized,totals.rejected,totals.baselineRecognized],[1,1,0]);
});

test('instance and category with the same name are competing classes',()=>{
  const learner=trainClassifier([
    item('a','taza',[1,0,0]),item('b','taza',[0,1,0],'train',{kind:'instance'})
  ],{method:'neighbors',threshold:0.5,margin:0.05});
  assert.equal(learner.predict([0,1,0]).key,'i:taza');
  assert.equal(learner.predict(vector(0,0.8)).key,null);
  assert.equal(learner.predict([1,0,0]).key,'c:taza');
});

test('live recognition requires consecutive evidence and expires when the view changes',()=>{
  const live=new LiveLearning();
  const box={originX:20,originY:30,width:40,height:40};
  assert.equal(live.target([{id:1,observations:1,boundingBox:box}],0,false,100,100,0.7),null);
  assert.equal(live.target([{id:1,observations:2,boundingBox:box}],0,false,100,100,0.7).id,1);
  live.observe(1,{key:'c:vaso'},0);
  assert.equal(live.get(1),null);
  live.observe(1,{key:'c:vaso'},0.8);
  assert.equal(live.get(1).key,'c:vaso');
  live.target([],5,false,100,100,0.7);
  assert.equal(live.get(1),null);
});

test('planar measurement uses metric references and real time intervals supplied by the caller',()=>{
  const corners=[{x:0.1,y:0.1},{x:0.9,y:0.1},{x:0.9,y:0.9},{x:0.1,y:0.9}];
  const calibration=planarCalibration(corners,2,1,{x:0.5,y:0.5});
  const times=[0,0.13,0.2,0.43,0.55,0.67,0.91];
  const points=times.map(time=>({...calibration.rectify({x:0.3+0.2*time,y:0.5}),time}));
  const estimation=estimateMotion(points,calibration.residual);
  assert.ok(Math.abs(estimation.speed-0.5)<1e-8);
  assert.equal(calibration.inside({x:0.05,y:0.05}),false);
  assert.equal(estimateMotion(points.slice(0,3),0),null);
  assert.throws(()=>planarCalibration(corners,2,1,{x:0.68,y:0.5}),/marca central/);
});

test('foreground connected component follows the user point even when the mask encodes it as zero',async()=>{
  const {chooseForeground}=await import('../src/mask.js');
  const width=10;
  const pixels=new Uint8Array(100).fill(255);
  for (let y=3;y<=6;y++) for (let x=2;x<=7;x++) pixels[y*width+x]=0;
  assert.deepEqual(chooseForeground({width,height:10,pixels},{x:0.5,y:0.5}).region,{x:0.2,y:0.3,w:0.6,h:0.4});
  assert.equal(chooseForeground({width,height:10,pixels},{x:0.1,y:0.1}),null);
});
