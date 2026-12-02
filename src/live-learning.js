export class LiveLearning {
  lastRun=-Infinity;
  records=new Map();

  reset() {
    this.lastRun=-Infinity;
    this.records.clear();
  }

  target(detections,time,guide,width,height,cadence) {
    for (const [id,entry] of this.records) if (time-entry.time>3) this.records.delete(id);
    if (time-this.lastRun<cadence) return null;
    const center=guide ? {id:'center',boundingBox:{originX:width*0.25,originY:height*0.25,width:width*0.5,height:height*0.5}} : null;
    const candidates=[...detections.filter(item=>item.observations>=2 && item.boundingBox.width>=30 && item.boundingBox.height>=30),center].filter(Boolean);
    candidates.sort((a,b)=>(this.records.get(a.id)?.time??-Infinity)-(this.records.get(b.id)?.time??-Infinity));
    const choice=candidates[0];
    if (choice) this.lastRun=time;
    return choice ?? null;
  }

  observe(id,guess,time) {
    const previous=this.records.get(id);
    const count=guess.key && previous?.guess.key===guess.key ? previous.count+1 : 1;
    this.records.set(id,{guess,count,time});
  }

  get(id) {
    const value=this.records.get(id);
    return value?.count>=2 && value.guess.key ? value.guess : null;
  }
}
