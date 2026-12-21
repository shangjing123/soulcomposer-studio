import {StudioAudio} from '../frontend/src/lib/studio-audio';
(window as unknown as {studioLifecycle:(urls:[string,string],scenario?:string)=>Promise<unknown>}).studioLifecycle=async (urls,scenario='all')=>{
  const check=(ok:boolean,message:string)=>{if(!ok)throw new Error(message);};
  const OriginalContext=window.AudioContext;const contexts:AudioContext[]=[];let releaseModule=()=>{},decoded=0;
  window.AudioContext=class extends OriginalContext {constructor(options?:AudioContextOptions){super(options);contexts.push(this);
    if(scenario==='delayed-module') {
      const add=this.audioWorklet.addModule.bind(this.audioWorklet);
      this.audioWorklet.addModule=(...args)=>new Promise((resolve,reject)=>{releaseModule=()=>{void add(...args).then(resolve,reject);};});
      const decode=this.decodeAudioData.bind(this);
      this.decodeAudioData=async data=>{const buffer=await decode(data);decoded++;return buffer;};
    }
}};
  try {
    if(scenario==='delayed-module') {
      const abort=new AbortController();let settled=false;
      const loading=StudioAudio.load(urls,abort.signal).then(()=>{throw new Error('Aborted load succeeded');},()=>{settled=true;});
      const deadline=performance.now()+30000;
      while(decoded<2&&performance.now()<deadline)await new Promise(r=>setTimeout(r,30));
      check(decoded===2,'Both WAVs must finish before the worklet-only stall');
      abort.abort();await new Promise(r=>setTimeout(r,100));
      check(contexts[0].state==='closed'&&settled,'Delayed worklet kept aborted context/load alive');
      releaseModule();await loading;return {delayedModuleContext:contexts[0].state,promptAbort:true};
    }
    const controller=new AbortController();const pending=StudioAudio.load(urls,controller.signal);controller.abort();
    try{await pending;throw new Error('Aborted load unexpectedly succeeded');}catch(error){check(error instanceof DOMException&&error.name==='AbortError','Expected abort');}
    check(contexts[0].state==='closed','Aborted load leaked AudioContext');
    const audio=await StudioAudio.load(urls,new AbortController().signal);
    await audio.play();await new Promise(r=>setTimeout(r,500));check(audio.position()>.15,'Clock did not progress');
    audio.seek(42);await new Promise(r=>setTimeout(r,450));check(audio.position()>42&&audio.position()<43,'Seek did not preserve shared clock');
    audio.seek(audio.duration);await new Promise(r=>setTimeout(r,50));
    check(!audio.playing&&audio.position()===audio.duration,'Seek to end restarted playback');
    audio.seek(42);await audio.play();await new Promise(r=>setTimeout(r,300));
    audio.pause();const paused=audio.position();await new Promise(r=>setTimeout(r,150));check(audio.position()===paused,'Pause continued clock');
    let resolve!:()=>void;
    audio.context.resume=()=>new Promise<void>(r=>{resolve=r;});
    const late=audio.play();audio.dispose();resolve();await late;
    check(!audio.playing&&audio.context.state==='closed','Late resume resurrected disposed player');
    return {abortedContext:contexts[0].state,disposedContext:audio.context.state,seekVerified:true,pauseVerified:true,lateResumeIgnored:true,endSeekStopped:true};
  }finally{releaseModule();window.AudioContext=OriginalContext;await Promise.all(contexts.filter(c=>c.state!=='closed').map(c=>c.close()));}
};
