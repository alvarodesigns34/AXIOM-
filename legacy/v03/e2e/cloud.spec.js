import {test,expect} from '@playwright/test';

test('private sync moves verified examples between devices and preserves edits when offline',async({browser,browserName,baseURL})=>{
  test.skip(browserName!=='chromium','Protocol integration runs once.');
  const uid=crypto.randomUUID();
  let revision=0;
  let unavailable=false;
  const records=new Map();
  const operations=new Set();
  const contexts=[];
  async function device() {
    const context=await browser.newContext({baseURL,serviceWorkers:'block'});
    contexts.push(context);
    await context.route('**/cloud-config.json',route=>route.fulfill({json:{url:'https://axiom-mock.supabase.co',publishableKey:'public-test'}}));
    await context.route('https://axiom-mock.supabase.co/**',async route=>{
      const request=route.request();
      const url=new URL(request.url());
      const headers={'Access-Control-Allow-Origin':baseURL,'Access-Control-Allow-Headers':'authorization, apikey, content-type',
        'Access-Control-Allow-Methods':'GET, POST, OPTIONS'};
      const reply=(json,status=200)=>route.fulfill({status,headers,json});
      if (request.method()==='OPTIONS') return route.fulfill({status:204,headers});
      if (url.pathname==='/auth/v1/token') return reply({access_token:'test',expires_in:3600,refresh_token:'refresh',user:{id:uid}});
      if (request.headers().authorization!=='Bearer test') return reply({message:'Invalid token'},401);
      if (url.pathname.endsWith('/axiom_members')) return reply([{user_id:uid}]);
      if (url.pathname.endsWith('/axiom_push')) {
        if (unavailable) return reply({message:'Conexión interrumpida.'},503);
        const {items}=request.postDataJSON();
        for (const item of items) {
          if (operations.has(item.operation)) continue;
          if ((records.get(item.id)?.revision??0)!==item.base) return reply({code:'40001'},409);
        }
        for (const item of items) {
          if (operations.has(item.operation)) continue;
          operations.add(item.operation);
          records.set(item.id,{id:item.id,data:item.data,revision:++revision});
        }
        return reply(revision);
      }
      if (url.pathname.endsWith('/axiom_records')) {
        const after=Number(url.searchParams.get('revision').slice(3));
        return reply([...records.values()].filter(item=>item.revision>after).sort((a,b)=>a.revision-b.revision));
      }
      return reply({error:'not found'},404);
    });
    const page=await context.newPage();
    await page.goto('./#ajustes');
    await page.locator('#email').fill('owner@example.invalid');
    await page.locator('#password').fill('fixture-password');
    await page.getByRole('button',{name:'Iniciar sesión'}).click();
    await expect(page.locator('#cloud-status')).toContainText('Sesión privada iniciada');
    page.on('dialog',dialog=>dialog.accept());
    return page;
  }
  async function local(page,operation) {
    return page.evaluate(async operation=>{
      const storage=await import('./memory.js');
      if (operation==='read') return storage.read();
      if (operation==='seed') return storage.update(()=>[{
        id:'example-1',label:'taza',session:'first-session',split:'train',vector:[1,...Array(1023).fill(0)]
      }]);
      return storage.update(items=>items.map(item=>({...item,label:operation})));
    },operation);
  }
  try {
    const first=await device();
    await local(first,'seed');
    await first.locator('#sync').click();
    await expect(first.locator('#cloud-status')).toContainText('Memoria sincronizada');
    const second=await device();
    await second.locator('#sync').click();
    await expect(second.locator('#cloud-status')).toContainText('Memoria sincronizada');
    expect((await local(second,'read'))[0].label).toBe('taza');

    unavailable=true;
    await local(first,'taza corregida');
    await first.locator('#sync').click();
    await expect(first.locator('#cloud-status')).toContainText('Los cambios siguen en el dispositivo');
    expect((await local(first,'read'))[0].label).toBe('taza corregida');

    unavailable=false;
    await local(second,'taza de viaje');
    await second.locator('#sync').click();
    await expect(second.locator('#cloud-status')).toContainText('Memoria sincronizada');
    await first.locator('#sync').click();
    await expect(first.locator('#cloud-status')).toContainText('1 conflictos archivados');
    expect((await local(first,'read'))[0].label).toBe('taza de viaje');
    expect(await first.locator('#conflicts').isVisible()).toBe(true);
  } finally {await Promise.all(contexts.map(context=>context.close()));}
});
