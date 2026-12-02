import {test,expect} from '@playwright/test';
import {fileURLToPath} from 'node:url';
import {readFile} from 'node:fs/promises';

const file=name=>fileURLToPath(new URL('./fixtures/'+name,import.meta.url));
async function loadPicture(page,name) {
  await page.locator('#upload').setInputFiles(file(name));
  await expect(page.locator('#mode')).toHaveText('Imagen fija');
  await expect(page.locator('#latency')).toHaveText(/Worker|CPU/);
}

test('detects an actual cat, learns, corrects and restores the local backup offline',async({page,context},info)=>{
  await page.goto('./');
  await expect(page.locator('#offline')).toContainText('Disponible sin conexión');
  await page.reload();
  await loadPicture(page,'cat.jpg');
  await expect(page.locator('#detections')).toContainText('cat');
  await page.locator('#teach-box > summary').click();
  await page.locator('#label').fill('gato de prueba');
  await page.locator('#keep-image').check();
  await page.locator('#save').click();
  await expect(page.locator('#teach-status')).toContainText('Ejemplo guardado');
  await page.locator('#recognize').click();
  await expect(page.locator('#prediction')).toContainText('gato de prueba');
  await page.screenshot({path:info.outputPath('observacion.png'),fullPage:true});
  await page.getByRole('link',{name:'Memoria'}).click();
  await expect(page.locator('#count')).toHaveText('1 ejemplo');
  await expect(page.locator('#examples img')).toHaveCount(1);
  page.once('dialog',dialog=>dialog.accept('gato confirmado'));
  await page.getByRole('button',{name:'Corregir etiqueta de gato de prueba'}).click();
  await expect(page.locator('#memory-status')).toHaveText('Etiqueta corregida.');
  await page.locator('#fact-subject').fill('gato confirmado');
  await page.locator('#fact-object').fill('mamífero');
  await page.getByRole('button',{name:'Guardar relación'}).click();
  await expect(page.locator('#facts')).toContainText('mamífero');
  const saved=page.waitForEvent('download');
  await page.locator('#export').click();
  const backup=info.outputPath('backup.json');
  await (await saved).saveAs(backup);
  page.once('dialog',dialog=>dialog.accept());
  await page.locator('#facts').getByRole('button',{name:'Eliminar'}).click();
  await expect(page.locator('#facts')).toBeEmpty();
  page.once('dialog',dialog=>dialog.accept());
  await page.locator('#import').setInputFiles(backup);
  await expect(page.locator('#memory-status')).toHaveText('Copia restaurada.');
  await expect(page.locator('#facts')).toContainText('mamífero');
  await page.screenshot({path:info.outputPath('memoria.png'),fullPage:true});
  await context.setOffline(true);
  await page.goto('./');
  await loadPicture(page,'cat.jpg');
  await page.locator('#recognize').click();
  await expect(page.locator('#prediction')).toContainText('gato confirmado');
});

test('reads text with local OCR and retains resources for offline OCR',async({page,context},info)=>{
  await page.goto('./');
  await expect(page.locator('#offline')).toContainText('Disponible sin conexión');
  await page.reload();
  await loadPicture(page,'label.png');
  await page.locator('#ocr').click();
  await expect(page.locator('#ocr-result')).toContainText('AXIOM 204',{timeout:35000});
  await page.screenshot({path:info.outputPath('ocr.png'),fullPage:true});
  await context.setOffline(true);
  await page.reload();
  await loadPicture(page,'label.png');
  await page.locator('#ocr').click();
  await expect(page.locator('#ocr-result')).toContainText('AXIOM 204',{timeout:25000});
});

test('learned categories appear on live detector proposals',async({page,browserName},info)=>{
  test.skip(browserName!=='chromium','The synthetic camera stream is tested in Chromium.');
  const source=(await readFile(file('cat.jpg'))).toString('base64');
  await page.addInitScript(async base64=>{
    const canvas=document.createElement('canvas');
    const captureCanvas=canvas.getContext('2d');
    const cat=new Image();
    cat.src='data:image/jpeg;base64,'+base64;
    navigator.mediaDevices.getUserMedia=async()=>{
      await cat.decode();
      canvas.width=cat.width;canvas.height=cat.height;
      captureCanvas.drawImage(cat,0,0);
      const stream=canvas.captureStream(16);
      const interval=setInterval(()=>{
        if (stream.getVideoTracks()[0].readyState==='ended') clearInterval(interval);
        else captureCanvas.drawImage(cat,0,0);
      },65);
      return stream;
    };
  },source);
  await page.goto('./');
  await loadPicture(page,'cat.jpg');
  await page.locator('#detections').getByRole('button',{name:'cat',exact:true}).first().click();
  await page.locator('#teach-box > summary').click();
  await page.locator('#label').fill('objeto ensayado');
  await page.locator('#save').click();
  await expect(page.locator('#teach-status')).toContainText('Ejemplo guardado');
  await page.locator('#camera').click();
  await expect(page.locator('#mode')).toHaveText('En directo');
  await expect(page.locator('#detections')).toContainText('objeto ensayado · aprendido',{timeout:25000});
  await page.screenshot({path:info.outputPath('directo.png'),fullPage:true});
  await page.locator('#capture').click();
  await expect(page.locator('#mode')).toHaveText('Imagen fija');
  await expect(page.locator('#video')).toBeHidden();
});

test('interactive segmentation draws a real mask and tightens the crop',async({page},info)=>{
  await page.goto('./');
  await loadPicture(page,'cat.jpg');
  await page.locator('#segment').click();
  const stage=page.locator('#overlay');
  await stage.scrollIntoViewIfNeeded();
  const bounds=await stage.boundingBox();
  await stage.click({position:{x:bounds.width*0.52,y:bounds.height*0.43}});
  await expect(page.locator('#segment-status')).toContainText('Objeto delimitado',{timeout:35000});
  await expect(page.locator('#prediction')).toContainText('Recorte seleccionado');
  await page.screenshot({path:info.outputPath('segmentacion.png'),fullPage:true});
});
