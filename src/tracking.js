function overlap(a, b) {
  const horizontal = Math.min(a.originX + a.width, b.originX + b.width) - Math.max(a.originX,b.originX);
  const vertical = Math.min(a.originY + a.height, b.originY + b.height) - Math.max(a.originY,b.originY);
  const intersection = Math.max(0, horizontal) * Math.max(0, vertical);
  return intersection / (a.width * a.height + b.width * b.height - intersection);
}

export class Tracker {
  tracks = [];
  nextId = 1;

  update(detections, mediaTime) {
    const active = this.tracks.filter(track => mediaTime > track.time && mediaTime - track.time <= 1);
    const candidates = [];
    for (const [index, detection] of detections.entries()) {
      for (const track of active) {
        if (detection.categories[0].categoryName !== track.label) continue;
        const elapsed=mediaTime-track.time;
        const prediction={...track.box,originX:track.box.originX+track.vx*elapsed,
          originY:track.box.originY+track.vy*elapsed};
        const score=Math.max(overlap(detection.boundingBox,track.box)*0.82,overlap(detection.boundingBox,prediction));
        if (score >= 0.25) candidates.push({index, track, score});
      }
    }
    const matches = new Map();
    const used = new Set();
    for (const {index, track} of candidates.sort((a,b) => b.score - a.score)) {
      if (matches.has(index) || used.has(track.id)) continue;
      matches.set(index, track);
      used.add(track.id);
    }
    const current = detections.map((detection, index) => {
      const previous = matches.get(index);
      const dt=previous ? mediaTime-previous.time : 1;
      const dx=previous ? (detection.boundingBox.originX-previous.box.originX)/dt : 0;
      const dy=previous ? (detection.boundingBox.originY-previous.box.originY)/dt : 0;
      const vx=previous ? previous.vx*0.45+dx*0.55 : 0;
      const vy=previous ? previous.vy*0.45+dy*0.55 : 0;
      return {
        ...detection, vx, vy, id:previous?.id ?? this.nextId++, time:mediaTime,
        label:detection.categories[0].categoryName, box:detection.boundingBox,
        observations:(previous?.observations ?? 0) + 1
      };
    });
    this.tracks = [...active.filter(track => !used.has(track.id)), ...current];
    return current;
  }
}
