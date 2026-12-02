importScripts('./vendor/vision.js', './inference.js');
const run = self.createVision(self.location.href);
self.onmessage = async ({data:{frame, task}}) => {
  try {
    self.postMessage(await run(task, frame));
  } catch (error) {
    self.postMessage({error:String(error)});
  } finally {
    frame.close();
  }
};
