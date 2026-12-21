/* Offline-Prüfung der UI-Ereignisse mit simuliertem DOM, Netzwerk und Audio.
   Optional mit Node >= 20, im Ordner sar_textchat: node test_files/test_ui.cjs PYTHON */
const vm=require("node:vm"), fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const ROOT=path.join(__dirname,"..");
const delay=ms=>new Promise(r=>setTimeout(r,ms));
class Element {
  getAttribute(name){return this[name]??null;}
  constructor(){this.value=this.textContent="";this.options=[];}
  replaceChildren(...elements){this.options=elements;this.textContent=elements.map(e=>typeof e==="string"?e:e.textContent??"").join("");if(typeof elements[0]==="object")this.value=elements[0].value;}
  append(){} focus(){} reset(){} scrollIntoView(){} addEventListener(){}
  click(){(this.onclick||this.onchange)?.();}
  requestSubmit(){this.onsubmit({preventDefault(){}});}
}
const els=new Map();
const doc={createElement:()=>new Element(),getElementById(id){
  if(!els.has(id)){const e=new Element();e.id=id;els.set(id,e);}return els.get(id);
}};
const env={document:doc,navigator:{},Option:class{constructor(text,value){this.value=value;this.text=text;}},Blob,structuredClone,btoa,
  setTimeout,clearTimeout,setInterval:fn=>setInterval(fn,100).unref(),addEventListener(){},console};
env.window=env;
const ctx=vm.createContext(env),ev=s=>vm.runInContext(s,ctx);
const click=id=>ev('$("'+id+'").click()');
async function until(s){for(let i=0;i<180;i++){if(ev(s))return;await delay(35);}throw Error(s+" | "+ev('JSON.stringify([$("status").textContent,$("answer").textContent,$("draft").value,busy,voiceDispatch,handsFree.mode,handsFree.detector.length,$("voicePause").value])'));}
const python = require("node:child_process").spawn(process.argv[2]||"python",["-X","utf8","-B","-u","-c",`
import json,sys,time,threading
from concurrent.futures import ThreadPoolExecutor
import workflow
from test_local_http import LocalHttpTests
fixture=LocalHttpTests()
fixture.setUp()
workflow.request_answer=lambda *_: (time.sleep(.4) or ("Testantwort","simuliert"))
def inspect_wav(client,audio):
    import io,wave
    with wave.open(io.BytesIO(audio)) as wav:
        assert wav.getframerate()==16000
        assert wav.getsampwidth()==2 and wav.getnchannels()==1 and wav.getnframes()==4000
    return "Schritt vorwärts"
workflow.transcribe=inspect_wav
import io,wave,numpy,soundfile
wav_buffer=io.BytesIO()
with wave.open(wav_buffer,"wb") as w:
    w.setparams((1,2,16000,0,"NONE",""))
    w.writeframes(bytes(320))
workflow.synthesize=lambda *_: wav_buffer.getvalue()
output=threading.Lock()
def handle(job):
    code,body=fixture.request(job["path"],job["data"])
    with output:
        print(json.dumps([job["id"],code,json.loads(body)]),flush=True)
with ThreadPoolExecutor(4) as pool:
    for line in sys.stdin:
        pool.submit(handle,json.loads(line))
fixture.doCleanups()
`],{cwd:ROOT,env:{...process.env,PYTHONPATH:[ROOT,__dirname].join(path.delimiter)},windowsHide:true,stdio:["pipe","pipe","inherit"]});
let id=0;const calls=new Map();
require("node:readline").createInterface({input:python.stdout}).on("line",line=>{
  const [n,code,data]=JSON.parse(line);
  calls.get(n)({ok:code===200,json:async()=>data});calls.delete(n);
});
env.fetch=(url,options)=>new Promise(resolve=>{
  const n=++id;calls.set(n,resolve);
  python.stdin.write(JSON.stringify({id:n,path:url,data:JSON.parse(options.body)})+"\n");
});
ev(`
Object.defineProperty(navigator,"locks",{value:{request:(_n,_o,f)=>f({})}});
Object.defineProperty(navigator,"mediaDevices",{value:{getUserMedia:async()=>({getTracks:()=>[{stop(){}}]})}});
window.Audio=class{async play(){this.paused=false;this.timer=setTimeout(()=>{this.paused=true;this.onended()},3000)}pause(){clearTimeout(this.timer);this.paused=true}};
`);
ev(fs.readFileSync(path.join(ROOT,"assets/voice.js"),"utf8"));
ev(fs.readFileSync(path.join(ROOT,"assets/app.js"),"utf8"));
(async()=>{
 await until("typeof state!=='undefined' && state?.profiles.length===0");
 await ev('$("editRate").value="1";$("name").value="Testprofil";$("profileform").requestSubmit()');await until("state.profiles.length===1");
 await ev('$("draft").value="Ich bin Testprofil"');await click("send");await until('state.phase==="offer"&&state.profile.display_name==="Testprofil"');
 await click("adminTab");await until('$("homeView").hidden');await click("homeTab");await until('!$("homeView").hidden');
 assert.equal(ev("state.profile.display_name"),"Testprofil");assert.equal(ev("handsFree.active"),false);
 await click("disconnect");await until("!state.profile&&!pending");
 const http=env.fetch;let transcript="",uploads=0;
 env.fetch=(url,options)=>{
   if(url.endsWith("/transcribe")){
     uploads++;
     const wav=Buffer.from(JSON.parse(options.body).audio,"base64");
     assert.equal(wav.toString("ascii",0,4),"RIFF");assert.equal(wav.readUInt32LE(24),16000);
     return Promise.resolve({ok:true,json:async()=>({text:transcript})});
   }
   return http(url,options);
 };
 ev(`let released=false, microphoneNode;
   const track={stop(){released=true}};
   navigator.mediaDevices.getUserMedia=async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]});
   window.AudioContext=class{constructor(){this.sampleRate=16000;this.audioWorklet={addModule:async()=>{}}}async resume(){}async close(){}createMediaStreamSource(){return {connect(){}}}};
   window.AudioWorkletNode=class{constructor(){this.port={};microphoneNode=this}connect(){}};
   Audio.prototype.play=async function(){this.paused=false;this.timer=setTimeout(()=>{this.paused=true;this.onended()},3000)};
   function feed(value,count){for(let i=0;i<count;i++)microphoneNode.port.onmessage({data:new Float32Array(1024).fill(value)})}
 `);
 ev(`Audio.prototype.play=async function(){this.paused=false;this.timer=setTimeout(()=>{this.paused=true;this.onended()},40)}`);
 await click("assistantStart");await until('handsFree.active&&state.phase==="name"&&!busy&&!pending&&$("answer").textContent===state.greeting');
 // Use a controlled timer to check exactly three cached playbacks without waiting a minute.
 let scheduled=[],replays=0;
 const nativeTimeout=env.setTimeout;
 env.setTimeout=(fn,ms,...args)=>ms===20000?(scheduled.push(fn),-1):nativeTimeout(fn,ms,...args);
 ev('cancelRepeats();scheduleRepeat({audio:"test"},version,repeatToken,3)');
 while(scheduled.length){await scheduled.shift()();if(++replays>3)throw Error("Too many repeats");}
 assert.equal(replays,3);
 ev('scheduleRepeat({audio:"test"},version,repeatToken,3);cancelRepeats()');
 await scheduled.shift()();assert.equal(scheduled.length,0);
 env.setTimeout=nativeTimeout;
 async function sayGuided(line,condition){
   transcript=line;ev("feed(.08,6);feed(0,38)");await until(condition);await until("!busy&&!pending&&!voiceDispatch");
 }
 await sayGuided("Ich bin Testprofil",'state.phase==="offer"&&$("answer").textContent.includes("Erinnerungen")');
 await sayGuided("",'state.phase==="offer"&&$("answer").textContent.includes("nicht verstanden")&&handsFree.active');
 await sayGuided("Nein, danke",'state.phase==="menu"&&$("answer").textContent===state.menu');
 await sayGuided("Plaudern",'state.phase==="chat"&&$("answer").textContent.includes("sprechen")');
 await sayGuided("Kannst du mir eine neue Erinnerung erstellen?",'$("answer").textContent.includes("als Erinnerung merken")');
 await sayGuided("Enkel anrufen",'$("answer").textContent.includes("so speichern") && state.reminders.length===0');
 await sayGuided("Ja",'state.reminders.length===1 && state.reminders[0].body==="Enkel anrufen"');
 await sayGuided("Merke dir, dass ich gerne male",'state.interestPending&&$("answer").textContent.includes("Malen")');
 await sayGuided("Nein, lieber Aquarellmalerei",'state.interestPending&&$("answer").textContent.includes("Aquarellmalerei")');
 await sayGuided("Ja",'!state.interestPending&&state.profile.interests.includes("Aquarellmalerei")');
 await sayGuided("Entferne Aquarellmalerei aus meinen Interessen",'state.interestPending&&$("answer").textContent.includes("entfernen")');
 await sayGuided("Ja",'!state.interestPending&&!state.profile.interests.includes("Aquarellmalerei")&&state.phase==="chat"');
 await sayGuided("Vorlesen",'state.phase==="read"&&!state.reading');
 await sayGuided("Klassenzimmer",'state.reading?.index===0 && $("readingCover").src==="/assets/klassenzimmer.png"');
 await sayGuided("Weiter",'state.reading?.index===1 && $("answer").textContent.includes("Tennisschläger")');
 await sayGuided("Vorlesen beenden",'state.phase==="menu" && $("reading").hidden');
 ev(`Audio.prototype.play=async function(){this.paused=false;this.timer=setTimeout(()=>{this.paused=true;this.onended()},3000)}`);
 transcript="Lies mir etwas vor";ev("feed(.08,6);feed(0,38)");
 await until('state.phase==="read"&&player&&!player.paused&&$("answer").textContent.includes("Welches Buch")');
 transcript="Ich möchte basteln";ev("feed(.08,6);feed(0,8)");
 await until('state.phase==="craft"&&$("answer").textContent.includes("Schritt 1 von 8")&&player');
 transcript="Auf Wiedersehen";ev("feed(.08,5);feed(0,8)");
 await until('!state.profile&&!handsFree.active&&!player');
 console.log("UI, automatische Aufnahme, Sprecherwechsel und gesprochener Abbruch bestanden.");
})().catch(err=>{console.error(err);process.exitCode=1;}).finally(()=>python.stdin.end());


