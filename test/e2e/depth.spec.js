import {test,expect} from '@playwright/test';
import {fileURLToPath} from 'node:url';

const picture=fileURLToPath(new URL('./fixtures/cat.jpg',import.meta.url));
test('relative depth runs on demand and works from its downloaded assets offline',async({page,context},info)=>{
  test.setTimeout(110000);
  const optional=[];
  page.on('request',request=>{if(request.url().includes('/depth/')) optional.push(request.url());});
  await page.goto('./');
  await expect(page.locator('#offline')).toContainText('Disponible sin conexión');
  await page.reload();
  await page.locator('#upload').setInputFiles(picture);
  await expect(page.locator('#latency')).toHaveText(/Worker|CPU/);
  expect(optional).toHaveLength(0);
  await page.locator('#depth').click();
  await expect(page.locator('#depth-status')).toContainText('no expresan metros',{timeout:44000});
  await expect(page.getByRole('img',{name:'Mapa de profundidad relativa estimada'})).toBeVisible();
  expect(await page.locator('#depth-map').evaluate(canvas=>{
    const {data}=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height);
    return new Set(Array.from(data).filter((_,i)=>i%4===0)).size;
  })).toBeGreaterThan(30);
  await page.screenshot({path:info.outputPath('profundidad.png'),fullPage:true});
  await context.setOffline(true);
  await page.reload();
  await page.locator('#upload').setInputFiles(picture);
  await expect(page.locator('#latency')).toHaveText(/Worker|CPU/);
  await page.locator('#depth').click();
  await expect(page.locator('#depth-status')).toContainText('no expresan metros',{timeout:44000});
});
