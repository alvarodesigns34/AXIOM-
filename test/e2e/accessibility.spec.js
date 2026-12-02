import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('navigation and mobile/desktop views expose usable semantics',async({page},info)=>{
  await page.goto('./');
  for (const [label,title] of [['Visión','Visión'],['Memoria','Memoria'],['Laboratorio','Laboratorio'],['Ajustes','Ajustes']]) {
    await page.getByRole('link',{name:label,exact:true}).click();
    await expect(page.getByRole('heading',{name:title,level:1,exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(()=>innerWidth));
    const {violations}=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
    expect(violations.map(item=>({id:item.id,nodes:item.nodes.map(node=>node.target)}))).toEqual([]);
    await page.screenshot({path:info.outputPath('pantalla-'+label+'.png'),fullPage:true});
  }
});
