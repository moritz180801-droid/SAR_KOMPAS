// Audio stays in RAM. Only completed, audible turns leave the browser and are sent to the external speech API for transcription.
class TurnDetector {
  constructor(){this.reset();this.floor=.002;}
  reset(){this.before=[];this.frames=[];this.quiet=0;this.length=0;this.voiced=0;}
  feed(block,rate,pause,interrupt){
    const seconds=block.length/rate;
    let power=0;for(const x of block)power+=x*x;
    const rms=Math.sqrt(power/block.length);
    const loud=rms>Math.max(interrupt ? .024 : .008,this.floor*3);
    if(!this.frames.length&&!loud){
      this.floor=Math.min(.015,.98*this.floor+.02*rms);
      this.before.push(block);
      if(this.before.length>Math.ceil(.36/seconds))this.before.shift();
      return;
    }
    if(!this.frames.length){this.frames=this.before;this.before=[];}
    this.frames.push(block);this.length+=seconds;
    if(loud){this.voiced+=seconds;this.quiet=0;}else this.quiet+=seconds;
    if(this.quiet<(interrupt ? .32 : pause)&&this.length<55)return;
    const frames=this.frames, valid=this.voiced>=.12;
    this.reset();
    if(valid)return frames;
  }
}

class HandsFree {
  constructor(options){this.o=options;this.generation=0;this.active=false;this.detector=new TurnDetector();}
  async start(){
    this.stop();const id=this.generation;this.active=true;
    try{
      const ctx=new AudioContext({sampleRate:16000});this.ctx=ctx;
      await ctx.resume();
      if(id!==this.generation)return;
      const media=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      if(id!==this.generation){media.getTracks().forEach(t=>t.stop());return;}
      this.media=media;await ctx.audioWorklet.addModule("/assets/pcm-worklet.js");
      if(id!==this.generation)return;
      const input=ctx.createMediaStreamSource(media);
      const node=new AudioWorkletNode(ctx,"pcm-input");input.connect(node);node.connect(ctx.destination);
      media.getAudioTracks()[0].onended=()=>{if(id===this.generation)this.o.fail("Mikrofon getrennt. Sprachmodus erneut starten.");};
      node.port.onmessage=e=>{if(id===this.generation)this.frame(e.data,ctx.sampleRate,id);};
      node.onprocessorerror=()=>{if(id===this.generation)this.o.fail("Mikrofonverarbeitung unterbrochen. Sprachmodus erneut starten.");};
    }catch(error){if(id===this.generation){this.stop();throw error;}}
  }
  stop(){
    this.active=false;this.generation++;this.working=false;this.mode=null;this.detector.reset();
    this.media?.getTracks().forEach(t=>t.stop());this.media=null;
    this.ctx?.close().catch(()=>{});this.ctx=null;
  }
  async frame(block,rate,id){
    const mode=this.o.mode();
    if(this.mode!==mode){this.mode=mode;this.detector.reset();}
    if(this.working||mode==="wait")return;
    const frames=this.detector.feed(block,rate,this.o.pause(),mode==="interrupt");
    if(!frames)return;
    this.working=true;
    try{
      const samples=new Float32Array(frames.reduce((sum,f)=>sum+f.length,0));
      let offset=0;for(const f of frames){samples.set(f,offset);offset+=f.length;}
      await this.o.turn(samples,rate,mode==="interrupt",()=>id===this.generation);
    }catch(e){if(id===this.generation)this.o.fail(e.message);}
    finally{if(id===this.generation)this.working=false;}
  }
}
