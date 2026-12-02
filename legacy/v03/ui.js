export const byId=id=>document.getElementById(id);
export const text=(id,value)=>{byId(id).textContent=value;};
export function attachNavigation(change) {
  const routes=new Set(['vision','memoria','laboratorio','ajustes']);
  const navigate=()=>{
    const hash=location.hash.slice(1);
    const route=routes.has(hash)?hash:'vision';
    const lab=route==='laboratorio';
    byId('vision-view').hidden=!lab && route!=='vision';
    byId('memory-view').hidden=route!=='memoria';
    byId('settings-view').hidden=route!=='ajustes';
    byId('lab-panel').hidden=!lab;
    byId('observation-panel').hidden=lab;
    text('vision-title',lab?'Laboratorio':'Visión');
    for (const link of document.querySelectorAll('.dock a')) {
      if (link.hash==='#'+route) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
    change(route);
  };
  window.addEventListener('hashchange',()=>{
    if (location.hash==='#content') return;
    navigate();
    window.scrollTo(0,0);
  });
  navigate();
}
