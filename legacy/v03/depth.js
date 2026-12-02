const maxSide=252;
const patch=14;

export function estimateDepth(source) {
  const scale=maxSide/Math.max(source.width,source.height);
  const align=size=>Math.max(28,Math.round(size*scale/patch)*patch);
  const canvas=document.createElement('canvas');
  canvas.width=align(source.width);
  canvas.height=align(source.height);
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  ctx.drawImage(source,0,0,canvas.width,canvas.height);
  const {data:pixels,width,height}=ctx.getImageData(0,0,canvas.width,canvas.height);
  return new Promise((resolve,reject)=>{
    const worker=new Worker(new URL('./depth-worker.js',import.meta.url),{type:'module'});
    function done(error,result) {
      clearTimeout(timeout);
      worker.terminate();
      if (error) reject(Error(error));
      else resolve(result);
    }
    const timeout=setTimeout(()=>done('El modelo de profundidad no respondió a tiempo.'),40000);
    worker.onmessage=({data})=>done(data.error,data);
    worker.onerror=()=>done('No se pudo iniciar el modelo de profundidad.');
    try {worker.postMessage({pixels,width,height},[pixels.buffer]);}
    catch {done('No se pudo enviar el recorte al modelo de profundidad.');}
  });
}

export function paintDepth(canvas,{values,width,height}) {
  const sorted=values.filter(Number.isFinite).sort();
  if (sorted.length!==values.length) return false;
  const low=sorted[Math.floor(sorted.length*0.02)];
  const high=sorted[Math.floor(sorted.length*0.98)];
  if (high-low<=1e-6) return false;
  canvas.width=width;
  canvas.height=height;
  const ctx=canvas.getContext('2d');
  const data=ctx.createImageData(width,height);
  for (let i=0;i<values.length;i++) {
    const value=Math.min(1,Math.max(0,(values[i]-low)/(high-low)));
    data.data[i*4]=Math.round(30+179*value);
    data.data[i*4+1]=Math.round(55+190*value);
    data.data[i*4+2]=Math.round(103+35*value);
    data.data[i*4+3]=255;
  }
  ctx.putImageData(data,0,0);
  return true;
}
