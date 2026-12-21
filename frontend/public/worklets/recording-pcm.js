// The silent output keeps the processor in the render graph. Microphone
// samples leave the audio thread only over the MessagePort.
class RecordingPCM extends AudioWorkletProcessor {
  constructor({processorOptions:{startFrame,endFrame}}){
    super();this.start=startFrame;this.end=endFrame;this.sent=0;this.done=false;
    this.buffer=new Float32Array(4096);this.used=0;this.peak=0;
  }
  flush(){
    if(!this.used)return;
    const pcm=this.buffer.slice(0,this.used);this.port.postMessage({pcm,peak:this.peak},[pcm.buffer]);this.used=0;this.peak=0;
  }
  process(inputs,outputs){
    if(this.done)return false;
    const channels=inputs[0]||[],size=outputs[0]?.[0]?.length||128;
    const from=Math.max(0,this.start-currentFrame),to=Math.min(size,this.end-currentFrame);
    for(let i=from;i<to;i++){
      let sample=0;for(const c of channels)sample+=c[i]||0;
      sample/=channels.length||1;this.buffer[this.used++]=sample;this.peak=Math.max(this.peak,Math.abs(sample));this.sent++;
      if(this.used===this.buffer.length)this.flush();
    }
    if(currentFrame+size>=this.end){this.flush();this.done=true;this.port.postMessage({done:true,frames:this.sent});return false;}
    return true;
  }
}
registerProcessor('recording-pcm',RecordingPCM);
