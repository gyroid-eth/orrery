// Average input samples into 16 kHz mono frames, preserving phase across quanta.
class VoiceCapture extends AudioWorkletProcessor {
  constructor(){
    super();
    this.phase=this.sum=this.count=this.energy=0;
    this.generation=0;
    this.index=0;
    this.port.onmessage=({data})=>{
      this.generation=data.generation;
      this.paused=data.paused;
      this.phase=this.sum=this.count=this.energy=this.index=0;
      this.resumeAt=data.listening?currentTime:currentTime+0.2;
    };
    this.frame=new DataView(new ArrayBuffer(641));
  }
  process(inputs){
    const channels=inputs[0];
    if(this.paused||currentTime<this.resumeAt||!channels.length)return true;
    for(let i=0;i<channels[0].length;i++){
      for(const channel of channels)this.sum+=channel[i];
      this.count+=channels.length;
      this.phase+=16000;
      if(this.phase<sampleRate)continue;
      this.phase-=sampleRate;
      const x=Math.min(1,Math.max(-1,this.sum/this.count));
      this.sum=this.count=0;
      this.energy+=x*x;
      this.frame.setInt16(1+2*this.index++,Math.round(x*32767),true);
      if(this.index===320){
        const level=Math.sqrt(this.energy/320);
        this.frame.setUint8(0,level>0.018?1:0);
        this.port.postMessage({pcm:this.frame.buffer,level,generation:this.generation},[this.frame.buffer]);
        this.frame=new DataView(new ArrayBuffer(641));
        this.energy=this.index=0;
      }
    }
    return true;
  }
}
registerProcessor('voice-capture',VoiceCapture);
