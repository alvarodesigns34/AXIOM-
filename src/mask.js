export function chooseForeground(mask,seed) {
  const {pixels,width,height}=mask;
  if (!width || !height || pixels.length!==width*height) return null;
  const x0=Math.min(width-1,Math.floor(seed.x*width));
  const y0=Math.min(height-1,Math.floor(seed.y*height));
  const first=y0*width+x0;
  const value=pixels[first];
  const seen=new Uint8Array(pixels.length);
  const stack=[first];
  seen[first]=1;
  let left=x0,right=x0,top=y0,bottom=y0,count=0;
  function visit(index) {
    if (!seen[index] && pixels[index]===value) {
      seen[index]=1;
      stack.push(index);
    }
  }
  while (stack.length) {
    const index=stack.pop();
    const x=index%width;
    const y=Math.floor(index/width);
    left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y);
    count++;
    if (x>0) visit(index-1);
    if (x<width-1) visit(index+1);
    if (y>0) visit(index-width);
    if (y<height-1) visit(index+width);
  }
  if (count < pixels.length*0.006 || count > pixels.length*0.9 ||
      (left===0 && top===0 && right===width-1 && bottom===height-1)) return null;
  return {pixels:seen,width,height,region:{x:left/width,y:top/height,
    w:(right-left+1)/width,h:(bottom-top+1)/height}};
}

export function paintMask(mask) {
  const canvas=document.createElement('canvas');
  canvas.width=mask.width;
  canvas.height=mask.height;
  const ctx=canvas.getContext('2d');
  const data=ctx.createImageData(mask.width,mask.height);
  for (let i=0;i<mask.pixels.length;i++) {
    if (mask.pixels[i]) data.data.set([209,245,138,84],i*4);
  }
  ctx.putImageData(data,0,0);
  return canvas;
}
