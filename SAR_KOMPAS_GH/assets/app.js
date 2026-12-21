"use strict";
const $ = id => document.getElementById(id);
let state, version=0, busy=false, queue=Promise.resolve(), pending=0;
let repeatTimer, repeatToken=0, lastPlaybackEnd=0;
function cancelRepeats(){clearTimeout(repeatTimer);repeatToken++;}
let expectedProfile=null,expectedNote=null;
let player, releasePlayback, reminderId=null;
const status = text => {
  $("status").textContent=text;
  $("stop").hidden=!state?.phase;
};
function showView(admin){
  $("homeView").hidden=admin;$("adminView").hidden=!admin;
  $("homeTab").ariaPressed=String(!admin);$("adminTab").ariaPressed=String(admin);
}
bind("homeTab",()=>showView(false));bind("adminTab",()=>{showView(true);if($("edit").value)$("edit").onchange();});
async function api(op,data={}) {
  const r=await fetch("/api/"+op,{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({ticket:state?.ticket,...data})});
  const result=await r.json();
  if(!r.ok) throw Error(result.error||"Verbindung prüfen und die Seite neu öffnen.");
  return result;
}
$("modelHistory").addEventListener("toggle", async () => {
  if (!$("modelHistory").open) return;
  const list = $("modelList");
  function add(text) {
    const item = document.createElement("li");
    item.textContent = text;
    list.appendChild(item);
  }
  try {
    const {models} = await api("modelHistory");
    list.replaceChildren();
    if (!models.length) add("Noch keine Textantwort erfasst.");
    for (const m of models) {
      const name = m.reported_model === m.alias ? "Nur Alias gemeldet" : m.reported_model || "Keine Kennung gemeldet";
      add(`${m.alias} → ${name}. Antworten: ${m.responses}. Erste: ${m.first_seen} UTC. Letzte: ${m.last_seen} UTC.`);
    }
  } catch {
    list.replaceChildren();
    add("Liste konnte nicht geladen werden. Bitte erneut öffnen.");
  }
});
function sequence(fn) {
  pending++;
  const task=queue.then(fn).finally(()=>pending--);
  queue=task.catch(()=>{});
  return task;
}
function halt() {
  cancelRepeats();
  version++; busy=false;
  if(player){player.pause();releasePlayback?.();player=null;}

}
function showAnswer(text) {
  const commands = /(?<![\p{L}\p{N}])(Gespräch beenden|Aktivität beenden|Auf Wiedersehen|Geh weiter|Zurück zur Auswahl|Meine Interessen|Interesse hinzufügen|Interesse entfernen|Meine Erinnerungen|Neue Erinnerung|Erinnere mich an|Duze mich|Sieze mich|Sprich langsamer|Sprich schneller|Vorlesen beenden|Basteln beenden|Wiederholen|Weiter|Zurück|Plaudern|Vorlesen|Basteln|Ja oder Nein)(?![\p{L}\p{N}])/giu;
  const parts = text.split(commands);
  $("answer").replaceChildren(...parts.map((part, i) => {
    if (i % 2 === 0) return part;
    const strong = document.createElement("strong");
    strong.textContent = part;
    return strong;
  }));
}
function clearPersonal() {
  stopVoice();
  $("answer").textContent="";
  $("draft").value=""; resetReminder(); $("admin").open=false; blankProfile();
}
function resetReminder(){ reminderId=null;expectedNote=null;$("remform").reset(); }
function blankProfile(){
  $("edit").value="";$("address").value="Sie";$("editRate").value="1";
  expectedProfile=null;
  for(const id of ["name","interests"]) $(id).value="";
}
function bind(id,fn){$(id).onclick=()=>Promise.resolve().then(fn).catch(e=>status(e.message));}
function options(id,profiles,empty){
  const el=$(id), old=el.value;
  el.replaceChildren(...(empty?[new Option(empty,"")]:[]),...profiles.map(p=>new Option(p.display_name+" · "+p.id.slice(0,8),p.id)));
  if([...el.options].some(o=>o.value===old))el.value=old;
}
function renderReading(){
  $("reading").hidden=state.phase!=="read";
  if($("reading").hidden)return;
  const r=state.reading;
  $("readingTitle").textContent=r?r.title:"Buch auswählen";
  $("readingPage").hidden=!r;
  $("bookChoices").textContent=r?"":"Zur Auswahl Prinz oder Klassenzimmer sagen.";
  if(!r){
    $("readingCover").hidden=true;
    return;
  }
  $("readingProgress").textContent=r.author+" · Abschnitt "+(r.index+1)+" von "+r.total;
  const cover=$("readingCover");
  cover.hidden=false;
  if(cover.getAttribute("src")!==r.cover){
    cover.hidden=false;
    cover.onerror=()=>{cover.hidden=true;};
    cover.alt="Buchcover von "+r.title;
    cover.src=r.cover;
  }
}
function render() {
  renderReading();
  const p=state.profile,a=state.activity;
  $("activeMode").textContent=({offer:"Erinnerungen",menu:"Aktivität auswählen",chat:"Plaudern",read:"Vorlesen",craft:"Basteln"})[state.phase]||"";
  $("active").hidden=!p;$("reminderHint").hidden=!!p;
  if(state.phase)$("offer").hidden=state.phase!=="offer"||state.interestPending;
  if(!p)$("offer").hidden=true;
  $("active").textContent=p?"Verbunden mit "+p.display_name:"Kein Profil verbunden";
  $("connected").hidden=!p; $("disconnect").disabled=!p;
  options("people",state.profiles); options("edit",state.profiles,"Neues Profil");

  $("activity").hidden=!a;
  if(a){
    $("title").textContent=a.title;
    $("progress").textContent="Schritt "+(a.index+1)+" von "+a.total;
    $("picture").src=a.image;$("picture").alt=a.alt;
  }
  $("reminders").replaceChildren();
  for(const r of state.reminders){
    const row=document.createElement("p");
    row.textContent=(state.reminders.indexOf(r)+1)+". "+r.body+" ";
    for(const [label,act] of [["Bearbeiten",()=>{reminderId=r.id;expectedNote=r.body;$("body").value=r.body;}],
      ["Löschen",async()=>{if(confirm(r.body+" löschen?")){await change("deleteReminder",{id:r.id,expected:r.body});resetReminder();}}]]){
      const b=document.createElement("button");b.textContent=label;b.onclick=()=>Promise.resolve(act()).catch(e=>status(e.message));row.append(b);
    }
    $("reminders").append(row);
  }
  if(!state.reminders.length)$("reminders").textContent="Keine Erinnerungen gespeichert.";
}
function change(op,data={},cancel=true) {
  if(cancel)halt();
  const expected=state?.profile?.id;
  return sequence(async()=>{
    if(expected!==state?.profile?.id && !["stop","disconnect"].includes(op))return;
    state=await api(op,data);render();if(cancel)status("Bereit");
  });
}
async function run(label,fn){
  if(busy||pending||(!state?.profile&&state?.phase!=="name"))return;
  const v=version;busy=true;status(label);
  try{await fn(v);if(v===version)status("Bereit");}
  catch(e){if(v===version)status(e.message||"Bitte erneut versuchen.");}
  finally{if(v===version){busy=false;$("stop").hidden=!state?.phase;}}
}
async function speak(text,v,question=null){
  if(!text||v!==version)return;
  cancelRepeats();const token=repeatToken;
  status("Vorlesen wird vorbereitet …");const data=await api("audio",{text});
  if(v!==version)return;
  if(handsFree.active){
    const gap=1500-(Date.now()-lastPlaybackEnd);
    if(gap>0)await new Promise(resolve=>setTimeout(resolve,gap));
  }
  if(v!==version||token!==repeatToken)return;
  await playSpeech(data,v);
  if(v===version&&token===repeatToken&&handsFree.active){
    if(question)scheduleRepeat(question===text?data:{question},v,token,3);
  }
}
function scheduleRepeat(data,v,token,left){
  if(!left)return;
  repeatTimer=setTimeout(async()=>{
    if(token!==repeatToken||v!==version||!handsFree.active)return;
    if(busy||pending||voiceOccupied()||$("draft").value.trim()){
      scheduleRepeat(data,v,token,left);return;
    }
    await run("Wiederholung",async()=>{
      if(data.question)data=await api("audio",{text:data.question});
      if(token===repeatToken)await playSpeech(data,v);
    });
    if(token===repeatToken&&v===version&&handsFree.active)scheduleRepeat(data,v,token,left-1);
  },20000);
}
async function playSpeech(data,v){
  if(v!==version)return;
  const audio=new Audio("data:audio/wav;base64,"+data.audio);player=audio;
  audio.playbackRate=state.settings.rate;status("Wiedergabe läuft");
  try{
    await new Promise((resolve,reject)=>{releasePlayback=resolve;audio.onended=resolve;
      audio.onerror=()=>reject(Error("Ton konnte nicht abgespielt werden. Lautsprecher prüfen und wiederholen."));
      audio.play().catch(()=>reject(Error("Wiedergabe blockiert. Tonfreigabe prüfen und wiederholen.")));});
  }finally{if(player===audio){lastPlaybackEnd=Date.now();player=null;releasePlayback=null;}}
}
bind("stop",endConversation);
async function beginChat(){
  $("answer").textContent=state.profile?.address==="Du"?"Möchtest du deine offenen Erinnerungen hören?":"Möchten Sie Ihre offenen Erinnerungen hören?";
  $("dialog").hidden=false;$("offer").hidden=false;
  await run("Gespräch beginnt",v=>speak($("answer").textContent,v));
}
async function replyOffer(yes){
  if(pending)return;
  if(busy)await change("stop");
  if(state.phase==="offer")return dispatchTurn(yes?"ja":"nein",yes?"ja":"nein",false,()=>true,handsFree.active);

}
bind("yesReminder",()=>replyOffer(true));bind("noReminder",()=>replyOffer(false));
bind("connect",async()=>{const id=$("people").value;if(!id)throw Error("Zuerst unter Profile verwalten ein Profil anlegen.");
  if(state.phase==="name"&&handsFree.active){
    await change("connect",{id});$("dialog").hidden=false;
    const greeting="Hallo "+state.profile.display_name+". "+(state.profile.address==="Du"?"Möchtest du deine offenen Erinnerungen hören?":"Möchten Sie Ihre offenen Erinnerungen hören?");
    showAnswer(greeting);return run("Begrüßung",v=>speak(greeting,v));
  }
  clearPersonal();await change("connect",{id});if(state.profile?.id===id)await beginChat();});
async function farewell(){
  clearPersonal();halt();
  const v=version,text="Auf Wiedersehen.";
  $("answer").textContent=text;status("Profil getrennt. Mikrofon aus.");
  try{await speak(text,v);}finally{if(v===version)status("Profil getrennt. Mikrofon aus.");}
}
async function endConversation(){stopVoice();await change("disconnect");await farewell();}
bind("disconnect",endConversation);
bind("send",async()=>{
  if(pending||!state)return;
  const text=$("draft").value.trim();
  if(!text)throw Error("Bitte eine Nachricht eingeben.");
  if((!state.profile&&!state.phase)){
    await change("assistantStart");
    $("dialog").hidden=false;
    if(/^(hallo|guten tag|guten morgen|guten abend)[.!?]*$/i.test(text)){
      showAnswer(state.greeting);$("draft").value="";return;
    }
  }
  await submitTranscript(text,busy||voiceDispatch,()=>true,handsFree.active);
});
function showReminders(){
  return run("Erinnerungen",async v=>{
    const result=await api("reminderList");if(v!==version)return;
    state=result.state;render();$("answer").textContent=result.reply;
    await speak(result.reply,v);
  });
}
bind("list",showReminders);
function encodeWav(samples,rate,peak){
  const size=samples.length*2, buffer=new ArrayBuffer(44+size), view=new DataView(buffer);
  const tag=(i,s)=>{for(const c of s)view.setUint8(i++,c.charCodeAt(0));};
  tag(0,"RIFF");view.setUint32(4,36+size,true);tag(8,"WAVE");tag(12,"fmt ");
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);
  view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);
  view.setUint16(32,2,true);view.setUint16(34,16,true);tag(36,"data");view.setUint32(40,size,true);
  const gain=Math.min(8,.95/peak);
  for(let i=0;i<samples.length;i++)view.setInt16(44+2*i,Math.round(samples[i]*gain*32767),true);
  return new Uint8Array(buffer);
}
$("edit").onchange=async()=>{
  const id=$("edit").value;blankProfile();$("edit").value=id;if(!id)return;
  try{const p=await api("inspect",{id});if($("edit").value!==id)return;
    expectedProfile=p;$("editRate").value=String(p.rate);
    $("address").value=p.address;$("name").value=p.display_name;$("interests").value=p.interests.join("\n");
  }catch(e){status(e.message);}
};
$("profileform").onsubmit=async e=>{
  e.preventDefault();const id=$("edit").value;
  const d={id,address:$("address").value||"Sie",display_name:$("name").value,interests:$("interests").value.split("\n")};
  d.expected=expectedProfile;d.rate=Number($("editRate").value);
  try{await change("profile",d);blankProfile();status("Profil gespeichert.");}catch(e){status(e.message);}
};
bind("deleteProfile",async()=>{const id=$("edit").value;if(!id)return;
  if(confirm("Profil mit allen Angaben und Erinnerungen dauerhaft löschen?")){
    if(id===state.profile?.id)clearPersonal();await change("deleteProfile",{id});blankProfile();
  }});
$("remform").onsubmit=async e=>{e.preventDefault();
  try{await change("saveReminder",{id:reminderId,body:$("body").value,expected:expectedNote});resetReminder();status("Erinnerung gespeichert.");}
  catch(err){status(err.message);}
};
bind("newReminder",resetReminder);
async function init(){
  if(!navigator.locks){status("Bitte diese lokale Seite in Edge oder Chrome öffnen.");return;}
  await navigator.locks.request("sar-local-console",{ifAvailable:true},async lock=>{
    if(!lock){document.querySelector("main").inert=true;status("Die Bedienung ist in einem anderen Tab geöffnet. Diesen schließen und hier neu laden.");return;}
    state=await api("open");render();status("Bereit");
    await new Promise(resolve=>window.addEventListener("pagehide",()=>{stopVoice();halt();resolve();},{once:true}));
  });
}
let voiceDispatch=false, voiceTask=0;
const handsFree=new HandsFree({
  mode:()=>pending?"wait":(busy||voiceDispatch)?"interrupt":"listen",
  pause:()=>Number($("voicePause").value||2000)/1000,
  fail:msg=>{stopVoice();status(msg);},
  turn:async(samples,rate,interrupt,alive)=>{
    const v=version;
    let peak=0;for(const x of samples)peak=Math.max(peak,Math.abs(x));
    const bytes=encodeWav(samples,rate,peak);
    let binary="";for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    if(!interrupt)status("Sprache wird erkannt …");
    const r=await api("transcribe",{audio:btoa(binary),mime:"audio/wav"});
    if(!alive()||v!==version)return;
    if(/^(?:\*\s*musik\s*\*|\[\s*musik\s*\])$/i.test(r.text.trim())){
      if(!interrupt)status("Bereit");
      return;
    }
    submitTranscript(r.text,interrupt,alive,true);
  }
});
function submitTranscript(text,interrupt,alive,spoken){
  const key=text.toLocaleLowerCase("de").replace(/[.!?,]/g,"").trim();
  if(interrupt&&!state.exitCommands?.includes(key.replace(/^bitte | bitte$/g,""))&&!state.switches?.includes(key.replace(/^bitte | bitte$/g,""))&&!/^(?:(?:bitte )?(?:stopp?|halt)(?: bitte)?|(?:das )?gespräch beenden|ich möchte (?:jetzt )?aufhören|profil trennen)$/.test(key)){
    return;
  }
  cancelRepeats();
  const task=++voiceTask;voiceDispatch=true;
  return dispatchTurn(text,key,interrupt,alive,spoken).catch(e=>{if(alive())status(e.message);})
    .finally(()=>{if(task===voiceTask){voiceDispatch=false;if(handsFree.active)$("voiceState").textContent="Sprachmodus aktiv";}});
}
function voiceOccupied(){return handsFree.active&&(voiceDispatch||handsFree.working||handsFree.detector.frames.length>0);}
function stopVoice(){
  cancelRepeats();
  handsFree.stop();$("assistantStart").textContent="Sprachchat starten";voiceTask++;voiceDispatch=false;$("voiceState").textContent="";

}
async function dispatchTurn(text,key,interrupt,alive,spoken){
  if(interrupt)halt();
  const v=version;
  $("draft").value=text;
  const result=await sequence(async()=>{
    if(!alive()||v!==version)return null;
    const outcome=await api("voiceTurn",{text});
    state=outcome.state;
    return outcome;
  });
  if(!result||!alive()||v!==version)return;
  render();if(result.effect!=="chat"||spoken)$("draft").value="";
  
  if(result.effect==="wait"){status("Bereit");return;}
  if(result.effect==="disconnect")return farewell();
  await run("Antwort wird vorbereitet …",async current=>{
    let model=null;
    const answer=result.reply??(await api("answer",{text}).then(r=>{model=r.model;return r.text;}));
    if(current!==version||!alive())return;
    if (result.reply && !state.reading && !state.activity) showAnswer(answer);
    else $("answer").textContent=answer;
    if(model)$("activeMode").textContent="Plaudern · Antwort von "+model;
    
    if($("draft").value.trim()===text)$("draft").value="";
    await speak(answer,current,result.repeatQuestion);
  });
}
async function startAssistant(){
  clearPersonal();const prepare=change("assistantStart"),v=version;
  await prepare;if(v!==version||state.phase!=="name")return;
  $("dialog").hidden=false;$("offer").hidden=true;
  const greeting=state.greeting;
  showAnswer(greeting);
  status("Mikrofon wird geöffnet …");
  try{await handsFree.start();}catch{stopVoice();throw Error("Bitte im Browser das Mikrofon freigeben, das Eingabegerät prüfen und den Sprachchat erneut starten.");}
  if(v!==version||!handsFree.active)return;
  $("assistantStart").textContent="Sprachchat beenden";

  await run("Begrüßung",current=>speak(greeting,current,greeting));
}
bind("assistantStart",async()=>{
  if(handsFree.active){stopVoice();await change("disconnect");return farewell();}
  if(!state?.phase)return startAssistant();
  try{await handsFree.start();}catch{stopVoice();throw Error("Bitte im Browser das Mikrofon freigeben, das Eingabegerät prüfen und den Sprachchat erneut starten.");}
  if(!handsFree.active)return;
  $("assistantStart").textContent="Sprachchat beenden";
  $("voiceState").textContent="Sprachmodus aktiv";status("Bereit");
});
$("draft").onkeydown=e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("send").click();}
};
try{
  $("voicePause").value=localStorage.getItem("sarVoicePause")||"2000";
  $("voicePause").onchange=()=>localStorage.setItem("sarVoicePause",$("voicePause").value);
}catch{}
init().catch(()=>status("Lokalen Server starten und Seite neu laden."));

