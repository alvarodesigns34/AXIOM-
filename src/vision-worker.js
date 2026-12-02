importScripts('./vendor/vision.js', './inference.js');
const run = self.createVision(self.location.href);
self.onmessage = async ({data:{frame, task, point}}) => {
  try {
    self.postMessage(await run(task, frame, point));
  } catch (error) {
    self.postMessage({error:String(error)});
  } finally {
    frame.close();
  }
};
