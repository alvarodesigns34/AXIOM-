import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {chromium} from '@playwright/test';
import {classify} from '../src/baseline.js';
import {compareEvaluation,trainClassifier} from '../src/classifier.js';

const [folder,modelPath,output='benchmark-output.json']=process.argv.slice(2);
if (!folder || !modelPath) throw Error('Uso: node experiments/benchmark.mjs <flower_photos> <mobilenet_large.tflite> [resultados.json]');
const base=process.env.AXIOM_BENCH_URL??'http://127.0.0.1:3100/';
const folderPath=resolve(folder);
const hash=value=>createHash('sha256').update(value).digest('hex');
const rows=(await readFile(resolve(folderPath,'LICENSE.txt'),'utf8')).split('\n').flatMap(line=>{
  const parts=line.match(/^(\S+\.jpg) CC-BY by (.+) - (https?:\/\/\S+)$/);
  if (!parts) return [];
  const [,file,author,source]=parts;
  const session=source.match(/flickr\.com\/photos\/([^/]+)/)?.[1]??author;
  const bucket=parseInt(hash('axiom-benchmark-1:'+session).slice(0,8),16)%10;
  return [{file,author,source,session,label:file.split('/')[0],partition:bucket<4?'train':bucket<7?'calibration':'test'}];
});
const known=['daisy','roses','sunflowers'];
const plan=[];
function take(label,split,count,negative=false) {
  const available=rows.filter(row=>row.label===label && row.partition===split)
    .sort((a,b)=>hash('axiom-rank-1:'+a.file).localeCompare(hash('axiom-rank-1:'+b.file),'en'));
  const authors=new Set();
  for (const row of available) {
    if (authors.has(row.session)) continue;
    authors.add(row.session);
    plan.push({...row,split,negative,id:row.file});
    if (authors.size===count) return;
  }
  throw Error('Faltan autores de '+label+' en '+split);
}
for (const label of known) {
  take(label,'train',8);
  take(label,'calibration',8);
  take(label,'test',12);
}
take('dandelion','calibration',16,true);
take('tulips','test',18,true);
const browser=await chromium.launch({executablePath:process.env.AXIOM_CHROMIUM||undefined,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const page=await browser.newPage({serviceWorkers:'block'});
await page.route('**/experiment-model.tflite',route=>route.fulfill({path:modelPath,contentType:'application/octet-stream'}));
await page.route('**/fixture/**',route=>{
  const path=new URL(route.request().url()).pathname.split('/fixture/')[1];
  if (!plan.some(row=>row.file===path)) return route.abort();
  return route.fulfill({path:resolve(folderPath,path),contentType:'image/jpeg'});
});
const report={method:'author-group split, fixed held-out protocol v1',plan,results:[]};
try {
  await page.goto(base);
  await page.addScriptTag({url:'./vendor/vision.js'});
  for (const model of ['small','large']) {
    const features=await page.evaluate(async ({model,plan})=>{
      const {FilesetResolver,ImageEmbedder}=globalThis.mediaPipe;
      const files=await FilesetResolver.forVisionTasks(new URL('./vendor/wasm',location.href).href);
      const modelAssetPath=model==='small'?'./models/embedder.tflite':'./experiment-model.tflite';
      const embedder=await ImageEmbedder.createFromOptions(files,{baseOptions:{modelAssetPath,delegate:'CPU'},l2Normalize:true});
      const canvas=document.createElement('canvas');
      const context=canvas.getContext('2d');
      const result=[];
      for (const row of plan) {
        const image=new Image();
        image.src='./fixture/'+row.file;
        await image.decode();
        const scale=Math.min(1,384/Math.max(image.width,image.height));
        canvas.width=Math.round(image.width*scale);
        canvas.height=Math.round(image.height*scale);
        context.drawImage(image,0,0,canvas.width,canvas.height);
        const start=performance.now();
        const vector=Array.from(embedder.embed(canvas).embeddings[0].floatEmbedding);
        result.push({vector,ms:performance.now()-start});
      }
      embedder.close();
      return result;
    },{model,plan});
    const ordered=features.map(row=>row.ms).sort((a,b)=>a-b);
    const all=plan.map((item,index)=>({...item,vector:features[index].vector}));
    for (const shots of [1,3,8]) {
      const byLabel=new Map();
      const examples=all.filter(item=>{
        if (item.split!=='train') return true;
        const count=(byLabel.get(item.label)??0)+1;
        byLabel.set(item.label,count);
        return count<=shots;
      });
      for (const methods of [['neighbors','centroid'],['ridge']]) {
        const learner=trainClassifier(examples,undefined,methods);
        const {totals,rows}=compareEvaluation(examples,learner,classify);
        report.results.push({model,dimension:features[0].vector.length,shots,policy:learner.policy,
          latencyP50:ordered[Math.floor(ordered.length/2)],latencyP95:ordered[Math.floor(ordered.length*.95)],totals,rows});
      }
    }
  }
  await writeFile(output,JSON.stringify(report,null,2)+'\n');
  console.table(report.results.map(({model,shots,policy,totals})=>({model,shots,method:policy.method,...totals})));
} finally {
  await browser.close();
}
