import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

test('marks a plane and measures an animated camera fixture with video timestamps',async({page,browserName},info)=>{
  test.skip(browserName!=='chromium','Camera fixture uses Chromium captureStream.');
  const source=(await readFile(new URL('./fixtures/cat.jpg',import.meta.url))).toString('base64');
  await page.addInitScript(base64=>{
    const canvas=document.createElement('canvas');
    canvas.width=640;
    canvas.height=480;
    const context=canvas.getContext('2d');
    const cat=new Image();
    cat.src='data:image/jpeg;base64,'+base64;
    let moving=Infinity;
    window.moveFixture=()=>{moving=performance.now();};
    function paint() {
      context.fillStyle='#efece5';
      context.fillRect(0,0,640,480);
      context.fillStyle='#0c100e';
      for (const [x,y] of [[48,48],[592,48],[592,432],[48,432],[320,240]]) {
        context.fillRect(x-9,y-2,18,4);
        context.fillRect(x-2,y-9,4,18);
      }
      const elapsed=Math.max(0,performance.now()-moving)/1000;
      context.drawImage(cat,125+Math.min(elapsed,4)*38,76,200,200);
    }
    navigator.mediaDevices.getUserMedia=async()=>{
      await cat.decode();
      paint();
      const stream=canvas.captureStream(24);
      const interval=setInterval(()=>{
        if (stream.getVideoTracks()[0].readyState==='ended') clearInterval(interval);
        else paint();
      },42);
      return stream;
    };
  },source);
  await page.goto('./#laboratorio');
  await page.locator('#camera').click();
  await expect(page.locator('#latency')).toHaveText(/Worker|CPU/);
  // Inspect the exact box through the detector on an independently captured frame.
  const box=await page.evaluate(async()=>{
    const video=document.querySelector('video');
    const canvas=document.createElement('canvas');
    canvas.width=video.videoWidth;canvas.height=video.videoHeight;
    canvas.getContext('2d').drawImage(video,0,0);
    // Keep a separate Worker from the production pipeline for this setup measurement.
    const worker=new Worker(new URL('./vision-worker.js',location.href));
    try {
      const frame=await createImageBitmap(canvas);
      const data=await new Promise((resolve,reject)=>{
        worker.onmessage=event=>resolve(event.data);
        worker.onerror=reject;
        worker.postMessage({task:'detect',frame},[frame]);
      });
      return data.result.find(row=>row.categories[0].categoryName==='cat').boundingBox;
    } finally {worker.terminate();}
  });
  const canvas=page.locator('#overlay');
  const bounds=await canvas.boundingBox();
  const tap=(x,y)=>canvas.click({position:{x:x/640*bounds.width,y:y/480*bounds.height}});
  await page.locator('#lab-start').click();
  for (const [x,y] of [[48,48],[592,48],[592,432],[48,432],[320,240]]) await tap(x,y);
  await expect(page.locator('#lab-status')).toContainText('Elige la pista');
  await tap(box.originX+box.width/2,box.originY+box.height/2);
  await expect(page.locator('#lab-status')).toContainText('Registrando pista');
  await page.evaluate(()=>window.moveFixture());
  await expect(page.locator('#lab-status')).toContainText(/(?:[9]|[1-9]\d) muestras/);
  await page.locator('#lab-stop').click();
  await expect(page.locator('#lab-result')).toContainText('m/s');
  const download=page.waitForEvent('download');
  await page.getByRole('button',{name:'Exportar ensayo'}).click();
  const path=info.outputPath('motion.json');
  await (await download).saveAs(path);
  const measure=JSON.parse(await readFile(path,'utf8'));
  expect(measure.estimate.samples).toBeGreaterThanOrEqual(6);
  expect(measure.estimate.speed).toBeGreaterThan(0.01);
  expect(measure.estimate.speed).toBeLessThan(0.25);
  await page.screenshot({path:info.outputPath('ensayo.png'),fullPage:true});
});
