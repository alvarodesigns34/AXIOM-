import {similarity} from './baseline.js';

// Dual ridge regression for small support sets. L2 regularization keeps the
// Gram matrix positive definite, including when observations are correlated.
export function fitRidge(groups,regularization=0.25) {
  const support=groups.flatMap(group=>group.vectors.map(vector=>({key:group.key,vector})));
  if (support.length<2 || support.length>80) return null;
  const n=support.length;
  const lower=Array.from({length:n},()=>new Float64Array(n));
  for (let i=0;i<n;i++) {
    for (let j=0;j<=i;j++) {
      let value=similarity(support[i].vector,support[j].vector);
      if (i===j) value+=regularization;
      for (let k=0;k<j;k++) value-=lower[i][k]*lower[j][k];
      lower[i][j]=i===j?Math.sqrt(value):value/lower[j][j];
    }
  }
  const weights=new Map();
  for (const {key} of groups) {
    const forward=new Float64Array(n);
    const dual=new Float64Array(n);
    for (let i=0;i<n;i++) {
      let value=Number(support[i].key===key);
      for (let j=0;j<i;j++) value-=lower[i][j]*forward[j];
      forward[i]=value/lower[i][i];
    }
    const weight=new Float32Array(support[0].vector.length);
    for (let i=n-1;i>=0;i--) {
      let value=forward[i];
      for (let j=i+1;j<n;j++) value-=lower[j][i]*dual[j];
      dual[i]=value/lower[i][i];
      const reference=support[i].vector;
      for (let k=0;k<weight.length;k++) weight[k]+=reference[k]*dual[i];
    }
    weights.set(key,weight);
  }
  return (key,vector)=>similarity(vector,weights.get(key));
}
