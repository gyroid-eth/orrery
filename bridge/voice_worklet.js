// Average input samples into 16 kHz mono frames, preserving phase across quanta.
class VoiceCapture extends AudioWorkletProcessor {
  constructor(){
    super();
    this.phase=this.sum=this.count=this.energy=0;
    this.generation=0;
    this.index=0;
    this.voiceStart=null;
    this.quietFrames=0;
    this.port.onmessage=({data})=>{
      // A dictation stop must follow all queued PCM, including a short last frame.
      if(data.mode==='finish' && this.mode==='dictate'){
        this.mode='pause';
        if(this.index){
          this.frame.setUint8(0, Math.sqrt(this.energy/this.index)>0.018?1:0);
          this.port.postMessage({pcm:this.frame.buffer},[this.frame.buffer]);
        }
        this.port.postMessage({drained:true});
        return;
      }
      // An older UI can resend monitor while detection is in flight.
      if(this.mode==='pending'&&data.mode==='monitor'&&data.generation===this.generation&&data.clip===this.clip)return;
      if(data.mode==='confirm'&&this.mode!=='pending')return;
      if(data.mode==='pause'&&['peak','monitor','pending'].includes(this.mode)){
        this.port.postMessage({peak:this.peak});
      }
      this.generation=data.generation;
      // Start decay timing on a fresh frame, preserving only complete PCM.
      this.phase=this.sum=this.count=this.energy=this.index=0;
      if(data.mode==='confirm'){
        // Both timestamps use the same AudioContext clock.
        const latency=Math.round(1000*(data.stoppedAt-this.onset));
        this.port.postMessage({peak:this.peak,latency:Math.max(0,Math.min(60000,latency))});
        this.mode='confirm';
        this.after=0;
        this.loud=0;
        return;
      }
      this.peak=0;
      this.mode=data.mode;
      this.clip=data.clip;
      this.threshold=data.sensitivity==='high'?0.028:data.sensitivity==='low'?0.045:0.035;
      this.ring=[];
      this.waitFrames=0;
      this.expired=false;
      this.cursor=0;
      this.windowBits=0;
      this.loud=0;
      this.voiceStart=null;
      this.quietFrames=0;
      this.resumeAt=this.mode==='listen'?currentTime+0.2:0;
    };
    this.frame=new DataView(new ArrayBuffer(641));
  }
  process(inputs){
    const channels=inputs[0];
    if(this.mode==='pause'||currentTime<this.resumeAt||!channels.length)return true;
    for(let i=0;i<channels[0].length;i++){
      for(const channel of channels)this.sum+=channel[i];
      this.count+=channels.length;
      this.phase+=16000;
      if(this.phase<sampleRate)continue;
      this.phase-=sampleRate;
      const x=Math.min(1,Math.max(-1,this.sum/this.count));
      this.sum=this.count=0;
      this.energy+=x*x;
      if(this.mode!=='peak')this.frame.setInt16(1+2*this.index,Math.round(x*32767),true);
      if(++this.index===320){
        const level=Math.sqrt(this.energy/320);
        if(this.mode==='peak'||this.mode==='monitor'||this.mode==='pending'){
          this.peak=Math.max(this.peak,level);
          if(this.mode==='peak'){
            this.energy=this.index=0;
            continue;
          }
        }
        const frameEnd=currentTime+(i+1)/sampleRate;
        const vad=level>0.018;
        this.frame.setUint8(0,vad?1:0);
        let reuse;
        if(this.mode==='monitor'){
          // 20 ms frames. Keep 120 ms before the sustained onset locally.
          reuse=this.ring[this.cursor];
          this.ring[this.cursor]=this.frame;
          this.cursor=(this.cursor+1)%18;
          if(vad){
            if(this.voiceStart===null)this.voiceStart=frameEnd-0.020;
            this.quietFrames=0;
          }else if(++this.quietFrames>=4){
            // Ignore isolated earlier clicks separated by >= 80 ms of silence.
            this.voiceStart=null;
          }
          // 10 of 12 frames, with sound at both ends of the 240 ms span.
          // Keep a rolling count without rescanning the audio ring.
          const voiced=Number(level>=this.threshold);
          this.loud+=voiced-(this.windowBits>>11);
          this.windowBits=((this.windowBits<<1)|voiced)&0xfff;
          if(voiced&&this.loud>=10&&(this.windowBits&0x800)){
            this.ring=this.ring.slice(this.cursor).concat(this.ring.slice(0,this.cursor));
            // Anchor onset at the first frame above the VAD floor (0.018) in this utterance.
            this.onset=this.voiceStart??frameEnd-0.240;
            this.mode='pending';
            this.port.postMessage({detected:true,generation:this.generation,clip:this.clip});
          }
        }else if(this.mode==='pending'){
          // Bound UI scheduling delay to 200 ms. Reject discontinuous audio.
          if(++this.waitFrames<=10)this.ring.push(this.frame);
          else this.expired=true;
        }else if(this.mode==='confirm'){
          this.ring.push(this.frame);
          // Ignore 100 ms of speaker decay, then require 4 of 6 frames above the VAD floor.
          if(++this.after>5&&level>=0.024)this.loud++;
          if(this.after===11){
            const preRoll=!this.expired&&this.loud>=4?this.ring.map(view=>view.buffer):[];
            this.port.postMessage({preRoll,generation:this.generation},preRoll);
            this.ring=[];
            this.mode='listen';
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
