function solve(rows) {
  for (let column=0;column<rows.length;column++) {
    let pivot=column;
    for (let i=column+1;i<rows.length;i++) {
      if (Math.abs(rows[i][column]) > Math.abs(rows[pivot][column])) pivot=i;
    }
    if (Math.abs(rows[pivot][column]) < 0.00001) throw Error('Las marcas no definen una perspectiva estable.');
    [rows[column],rows[pivot]]=[rows[pivot],rows[column]];
    const divisor=rows[column][column];
    rows[column]=rows[column].map(value=>value/divisor);
    for (let i=0;i<rows.length;i++) {
      if (i===column) continue;
      const factor=rows[i][column];
      rows[i]=rows[i].map((value,j)=>value-factor*rows[column][j]);
    }
  }
  return rows.map(row=>row.at(-1));
}
function cross(a,b,p) {
  return (b.x-a.x)*(p.y-a.y)-(b.y-a.y)*(p.x-a.x);
}
export function planarCalibration(corners,width,height,center) {
  if (corners.length!==4 || ![width,height].every(value=>Number.isFinite(value) && value>=0.05 && value<=30)) {
    throw Error('Indica las cuatro esquinas y unas dimensiones válidas.');
  }
  const turns=corners.map((a,i)=>cross(a,corners[(i+1)%4],corners[(i+2)%4]));
  if (!turns.every(turn=>turn>0.015) && !turns.every(turn=>turn< -0.015)) {
    throw Error('Enmarca una superficie mayor y marca las esquinas en orden.');
  }
  // Solve the unit-square transform so input scale does not condition the solve.
  const unit=[[0,0],[1,0],[1,1],[0,1]];
  const [a,b,c,d,e,f,g,h]=solve(corners.flatMap(({x:u,y:v},i)=>{
    const [x,y]=unit[i];
    return [[u,v,1,0,0,0,-u*x,-v*x,x],[0,0,0,u,v,1,-u*y,-v*y,y]];
  }));
  function rectify({x,y}) {
    const z=1+g*x+h*y;
    if (Math.abs(z)<0.0001) throw Error('La proyección no es estable.');
    return {x:width*(a*x+b*y+c)/z,y:height*(d*x+e*y+f)/z};
  }
  const scales=corners.map(({x,y})=>1+g*x+h*y);
  if (!scales.every(scale=>scale>0.001) && !scales.every(scale=>scale< -0.001) ||
      Math.max(...scales.map(Math.abs))/Math.min(...scales.map(Math.abs))>8) {
    throw Error('La perspectiva es demasiado oblicua para medir.');
  }
  const check=rectify(center);
  const residual=Math.hypot(check.x-width/2,check.y-height/2);
  if (residual>0.05*Math.min(width,height)) throw Error('La marca central difiere demasiado. Vuelve a calibrar.');
  return {rectify,residual, inside:point=>corners.every((a,i)=>cross(a,corners[(i+1)%4],point)*Math.sign(turns[0])>=0)};
}

export function estimateMotion(points,calibrationResidual) {
  if (points.length<6 || points.at(-1).time-points[0].time<0.7 ||
      points.some((point,index)=>index && (point.time<=points[index-1].time || point.time-points[index-1].time>0.55))) return null;
  const mean=key=>points.reduce((sum,point)=>sum+point[key],0)/points.length;
  const origin={x:mean('x'),y:mean('y'),time:mean('time')};
  const sumTime=points.reduce((sum,point)=>sum+(point.time-origin.time)**2,0);
  const slope=key=>points.reduce((sum,point)=>sum+(point.time-origin.time)*(point[key]-origin[key]),0)/sumTime;
  const vx=slope('x'), vy=slope('y');
  const error=points.reduce((sum,point)=>sum+(point.x-origin.x-vx*(point.time-origin.time))**2+
    (point.y-origin.y-vy*(point.time-origin.time))**2,0);
  const scatter=Math.sqrt(error/(points.length-2)/sumTime);
  const duration=points.at(-1).time-points[0].time;
  const path=points.slice(1).reduce((sum,point,i)=>sum+Math.hypot(point.x-points[i].x,point.y-points[i].y),0);
  return {speed:Math.hypot(vx,vy),variation:2*scatter+2*calibrationResidual/duration,duration,path,samples:points.length};
}

export function describeRelations(detections,width) {
  const [first,second]=detections;
  if (!first || !second) return '';
  const x=({boundingBox:box})=>box.originX+box.width/2;
  if (Math.abs(x(first)-x(second))<width*0.15) return '';
  const [left,right]=x(first)<x(second)?[first,second]:[second,first];
  const label=item=>item.learned?.label ?? item.categories[0].categoryName.replaceAll('_',' ');
  if (label(left) === label(right)) return '';
  return label(left)+' aparece a la izquierda de '+label(right)+' en la imagen.';
}
