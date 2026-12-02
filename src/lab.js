import {estimateMotion,planarCalibration} from './geometry.js';
import {download} from './diagnostics.js';
const $ = id=>document.getElementById(id);
const messages=['Toca la esquina superior izquierda.','Toca la esquina superior derecha.',
  'Toca la esquina inferior derecha.','Toca la esquina inferior izquierda.','Toca la marca central independiente.'];
const patch=document.createElement('canvas');
patch.width=12;
patch.height=12;
const context=patch.getContext('2d',{willReadFrequently:true});

function marker(source,point) {
  const x=point.x*source.width;
  const y=point.y*source.height;
  if (x<8 || y<8 || x>source.width-8 || y>source.height-8) return null;
  context.drawImage(source,x-8,y-8,16,16,0,0,12,12);
  const rgba=context.getImageData(0,0,12,12).data;
  const luma=Array.from({length:144},(_,i)=>(rgba[4*i]+rgba[4*i+1]+rgba[4*i+2])/3);
  const mean=luma.reduce((a,b)=>a+b)/luma.length;
  const norm=Math.hypot(...luma.map(value=>value-mean));
  return norm<110 ? null : luma.map(value=>(value-mean)/norm);
}

export class Lab {
  marks=[];
  points=[];
  mode='idle';

  constructor(redraw) {
    this.redraw=redraw;
    $('lab-start').addEventListener('click',()=>this.start());
    $('lab-stop').addEventListener('click',()=>this.finish());
  }

  availability(active) {
    $('lab-start').disabled=!active;
    if (!active && ['marking','armed','recording'].includes(this.mode)) this.reset('Cámara detenida. Calibra de nuevo para medir.');
  }

  start() {
    this.mode='marking';
    this.track=null;
    this.marks=[];
    this.points=[];
    this.anchors=[];
    $('lab-result').replaceChildren();
    $('lab-stop').disabled=false;
    $('lab-status').textContent=messages[0];
    this.redraw();
  }

  reset(message) {
    this.mode='idle';
    this.track=null;
    this.marks=[];
    this.points=[];
    $('lab-stop').disabled=true;
    $('lab-status').textContent=message;
  }

  click(point,latest) {
    if (this.mode!=='marking') return false;
    this.marks.push(point);
    if (this.marks.length<5) $('lab-status').textContent=messages[this.marks.length];
    else {
      try {
        this.lastSize=[Number($('lab-width').value),Number($('lab-height').value)];
        this.calibration=planarCalibration(this.marks.slice(0,4),...this.lastSize,point);
        this.anchors=this.marks.slice(0,4).map(mark=>marker(latest,mark));
        if (this.anchors.some(anchor=>!anchor)) throw Error('Usa marcas de alto contraste, alejadas del borde de la imagen.');
        this.dimensions=[latest.width,latest.height];
        this.mode='armed';
        $('lab-status').textContent='Elige la pista del objeto en el visor. Se medirá su contacto inferior estimado.';
      } catch (error) { this.reset(error.message); }
    }
    this.redraw();
    return true;
  }

  choose(id) {
    if (this.mode!=='armed' || !Number.isInteger(id)) return;
    this.track=id;
    this.mode='recording';
    $('lab-status').textContent='Registrando pista '+id+'. Mantén el teléfono fijo y el objeto dentro del plano.';
  }

  observe(source,tracks,time) {
    if (!['armed','recording'].includes(this.mode)) return;
    const valid=this.dimensions[0]===source.width && this.dimensions[1]===source.height &&
      this.anchors.every((anchor,index)=>{
        const current=marker(source,this.marks[index]);
        return current && anchor.reduce((sum,value,j)=>sum+value*current[j],0)>=0.8;
      });
    if (!valid) {
      this.reset('Las marcas cambiaron o quedaron ocultas. Medición descartada.');
      return;
    }
    if (this.mode!=='recording') return;
    const track=tracks.find(item=>item.id===this.track);
    if (!track) {
      if (this.points.length && time-this.points.at(-1).time>0.55) this.finish();
      return;
    }
    const box=track.boundingBox;
    const point={x:(box.originX+box.width/2)/source.width,y:(box.originY+box.height)/source.height};
    if (!this.calibration.inside(point)) {
      if (this.points.length) this.finish();
      return;
    }
    this.points.push({...this.calibration.rectify(point),time});
    $('lab-status').textContent='Registrando pista '+this.track+' · '+this.points.length+' muestras.';
    if (this.points.length>=180) this.finish();
  }

  finish() {
    const estimate=this.calibration && estimateMotion(this.points,this.calibration.residual);
    if (!estimate) {
      this.reset('Muestras insuficientes o demasiado separadas. Asegura un encuadre fijo y una pista continua.');
      this.redraw();
      return;
    }
    const points=this.points;
    const residual=this.calibration.residual;
    this.reset('Ensayo terminado. Movimiento aproximado en el plano calibrado.');
    this.redraw();
    const result=document.createElement('p');
    const format=new Intl.NumberFormat('es',{maximumFractionDigits:3});
    const resolution=0.001;
    const dispersion=estimate.variation<resolution ? '< '+format.format(resolution) : '±'+format.format(estimate.variation);
    result.textContent='Velocidad media '+format.format(estimate.speed)+' m/s · variación estimada '+dispersion+
      ' m/s · recorrido '+format.format(estimate.path)+' m · '+estimate.samples+' observaciones. Error en la marca de control '+
      format.format(residual*100)+' cm. La variación no es un intervalo metrológico validado.';
    const canvas=document.createElement('canvas');
    canvas.width=400; canvas.height=220;
    canvas.setAttribute('aria-label','Trayectoria aproximada en el plano');
    canvas.setAttribute('role','img');
    const ctx=canvas.getContext('2d');
    ctx.fillStyle='#0b100f';
    ctx.fillRect(0,0,400,220);
    const [w,h]=this.lastSize ?? [Number($('lab-width').value),Number($('lab-height').value)];
    ctx.strokeStyle='#d1f58a';
    ctx.lineWidth=2;
    ctx.beginPath();
    points.forEach(({x,y},i)=>ctx[i===0?'moveTo':'lineTo'](16+x/w*368,16+y/h*188));
    ctx.stroke();
    const button=document.createElement('button');
    button.type='button';
    button.textContent='Exportar ensayo';
    button.onclick=()=>download('axiom-ensayo.json',{estimate,residual,points});
    $('lab-result').replaceChildren(result,canvas,button);
  }

  paint(ctx,width,height) {
    ctx.fillStyle='#ffcb73';
    this.marks.forEach(({x,y},i)=>{
      ctx.beginPath();
      ctx.arc(x*width,y*height,5,0,Math.PI*2);
      ctx.fill();
      ctx.fillText(String(i+1),x*width+8,y*height+4);
    });
  }
}
