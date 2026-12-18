// Average input samples into 16 kHz mono frames, preserving phase across quanta.
class VoiceCapture extends AudioWorkletProcessor {
  constructor(){
    super();
    this.phase=this.sum=this.count=this.energy=0;
    this.generation=0;
    this.index=0;
    this.port.onmessage=({data})=>{
      this.generation=data.generation;
      this.monitor=data.paused;
      this.ring=[];
      this.cursor=0;
      this.loud=0;
      this.phase=this.sum=this.count=this.energy=this.index=0;
      this.resumeAt=this.monitor?0:currentTime+0.2;
    };
    this.frame=new DataView(new ArrayBuffer(641));
  }
  process(inputs){
    const channels=inputs[0];
    if(currentTime<this.resumeAt||!channels.length)return true;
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
        let reuse;
        if(this.monitor){
          // 20 ms frames. Keep 120 ms before the sustained onset locally.
          reuse=this.ring[this.cursor];
          this.ring[this.cursor]=this.frame;
          this.cursor=(this.cursor+1)%18;
          this.loud=level>=0.055?this.loud+1:0;
          if(this.loud===12){
            const preRoll=this.ring.slice(this.cursor).concat(this.ring.slice(0,this.cursor)).map(view=>view.buffer);
            this.port.postMessage({preRoll,generation:this.generation},preRoll);
            this.ring=[];
            this.monitor=false;
            // Continue immediately without the manual stop's echo holdoff.
            this.generation++;
          }
        }else this.port.postMessage({pcm:this.frame.buffer,level,generation:this.generation},[this.frame.buffer]);
        this.frame=reuse??new DataView(new ArrayBuffer(641));
        this.energy=this.index=0;
      }
    }
    return true;
  }
}
registerProcessor('voice-capture',VoiceCapture);
