import { createMonitorBus, registerMonitor } from '../frontend/src/lib/studio-audio';

// Test fixture, bundled to output/playwright and injected only by the acceptance browser.
(window as unknown as { studioDspCheck: () => Promise<unknown> }).studioDspCheck = async () => {
  const results=[];
  for(const semitones of [-6,0,6]) {
    const context=new OfflineAudioContext(1,2*44100,44100);
    await registerMonitor(context);
    const bus=createMonitorBus(context);bus.setPitch(semitones);
    const osc=context.createOscillator();osc.frequency.value=220;osc.connect(bus.input);osc.start(0);osc.stop(2);
    const rendered=await context.startRendering();
    const samples=rendered.getChannelData(0);
    // Hann-windowed direct DFT of the settled 0.8–1.2s region. Independent physical expectation.
    const start=Math.floor(.8*44100),length=Math.floor(.4*44100);let best=0,frequency=0;
    for(let hz=130;hz<=340;hz+=.5) {
      let re=0,im=0;
      for(let i=0;i<length;i++){const v=samples[start+i]*(.5-.5*Math.cos(2*Math.PI*i/(length-1)));const phase=2*Math.PI*hz*i/44100;re+=v*Math.cos(phase);im-=v*Math.sin(phase);}
      const power=re*re+im*im;if(power>best){best=power;frequency=hz;}
    }
    const expected=220*Math.pow(2,semitones/12);
    if(Math.abs(frequency-expected)>4||rendered.duration!==2||best<1)throw new Error(`Pitch DSP failed: ${semitones} => ${frequency}, expected ${expected}`);
    results.push({semitones,measuredHz:frequency,expectedHz:expected,duration:rendered.duration});
    osc.disconnect();bus.dispose();
  }
  return results;
};
