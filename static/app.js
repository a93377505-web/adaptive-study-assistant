"use strict";
const $=id=>document.getElementById(id);
let session=null, current=0, selected="paragraph", busy=false, target=null;
let renderedCard=null;
let activeJob=null, activeGenerationJob=null, cancelRequested=false, runningGeneration=false;
let generationChars=0;
let cameraStream=null, cameraLoop=0, recorder=null, micStream=null, modelsReady=false;
const status=message=>$("status").textContent=message;
function applyTheme(theme){
  document.documentElement.dataset.theme=theme;
  const toggle=$("theme");
  toggle.textContent=theme==="dark"?"Light mode":"Dark mode";
  toggle.setAttribute("aria-pressed",String(theme==="dark"));
  try{localStorage.setItem("study-theme",theme);}catch(e){}
}
$("theme").onclick=()=>applyTheme(document.documentElement.dataset.theme==="dark"?"light":"dark");
applyTheme(document.documentElement.dataset.theme||"dark");
async function request(path, body, raw=false){
  const options=body===undefined?{}:{method:"POST",body:raw?body:JSON.stringify(body),headers:{"Content-Type":raw?"application/octet-stream":"application/json"}};
  const response=await fetch(path,options), data=await response.json();
  if(!response.ok){const error=Error(data.error||"تعذر تنفيذ الطلب");error.status=response.status;throw error;}
  return data;
}
async function models(){
  $("connection").textContent="جارٍ الاتصال…";
  try{
    const data=await request("/api/status");
    if(!data.models.length) throw Error(data.error||"لا توجد نماذج مثبتة. نفّذ ollama pull qwen2.5:3b");
    $("model").replaceChildren(...data.models.map(name=>new Option(name,name)));
    if(data.models.includes(data.default)) $("model").value=data.default;
    $("connection").textContent="Ollama متصل";
  }catch(e){$("connection").textContent="Ollama غير جاهز";status(e.message);}
}
$("refresh").onclick=models;
function element(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(text,fn){const b=element("button",text);b.onclick=fn;return b;}
function select(kind){selected=kind;document.querySelectorAll(".card[data-kind]").forEach(card=>card.classList.toggle("active",card.dataset.kind===kind));$("suggestion").hidden=true;}
function sourceKeywords(source){
  const words=source.text.match(/[\p{L}\p{M}\p{N}]+/gu)||[];
  const filler=new Set("في من إلى على عن مع هذا هذه الذي التي هو هي ذلك تلك كان كانت يكون بين عند أن إن أو و ثم ما لا كل لما كما يعني مثلا طيب طبعا شوف احنا أنا انت أنت إحنا إنه انو هون هذي هاد كيف ليش هنا اليوم هلا شو بدنا بعد قبل the a an and to of in you is for it that".split(" "));
  const terms=new Map();
  for(const word of words){
    const key=word.toLowerCase().replace(/[\u064b-\u065f\u0670]/g,"");
    if(key.length<3||filler.has(key)||/^\p{N}+$/u.test(key))continue;
    const old=terms.get(key);if(old)old.count++;else terms.set(key,{word,count:1});
  }
  const ranked=[...terms.values()].sort((a,b)=>b.count-a.count);
  return ranked.slice(0,3).map(term=>term.word).join(" · ")||words.slice(0,5).join(" ")||"قسم من المصدر";
}
function sectionTitle(source,item){return item?.title||sourceKeywords(source);}
function shortLocation(source){return source.label.replace(/^التوقيت\s+/,"");}
function render(force=false){
  if(!session)return;
  $("study").hidden=false;$("title").textContent=session.title;
  $("retryAll").hidden=busy||!session.items.some(item=>!item);
  const nav=$("nav");nav.replaceChildren();
  session.sources.forEach((source,i)=>{
    const item=session.items[i];
    const b=button("",()=>{current=i;selected="paragraph";render();});
    b.append(element("strong",sectionTitle(source,item),"section-name"),element("small",shortLocation(source),"section-location"));
    if(!item)b.append(element("small",session.pending.has(i)?"جارٍ الإنشاء":session.failed.has(i)?"يحتاج إعادة المحاولة":"كلمات من المصدر","section-state"));
    else if(item.source_insufficient)b.append(element("small","نص غير كافٍ في المصدر","section-state"));
    else if(!item.question)b.append(element("small","الملخص متاح · السؤال غير مكتمل","section-state"));
    b.classList.toggle("active",i===current);nav.append(b);
  });
  const container=$("cards");
  const item=session.items[current], source=session.sources[current];
  $("position").textContent=(current+1)+" / "+session.sources.length;
  $("prev").disabled=current===0;$("next").disabled=current===session.sources.length-1;
  const cardState={session,index:current,item,pending:session.pending.has(current),failed:session.failed.has(current),waiting:!item&&busy};
  if(!force&&renderedCard&&Object.keys(cardState).every(key=>cardState[key]===renderedCard[key]))return;
  renderedCard=cardState;container.replaceChildren();
  if(!item){
    const placeholder=element("article",undefined,"card");
    const pending=session.pending.has(current), failed=session.failed.has(current);
    placeholder.append(element("h3",sectionTitle(source,item)),element("small",source.label),element("p",pending?"جارٍ إنشاء نقطة الملخص وسؤال المراجعة لهذا القسم…":failed?"تعذر إنشاء القسم. يمكنك إعادة المحاولة.":"هذا القسم بانتظار الإنشاء."));
    if(failed&&session.failureReasons?.get(current))placeholder.append(element("p",session.failureReasons.get(current),"quiz-error"));
    if(!pending){const retry=button("إنشاء / إعادة المحاولة",()=>generate(current));retry.disabled=busy;placeholder.append(retry);}
    container.append(placeholder);return;
  }
  for(const kind of ["paragraph","question"]){
    const card=element("article",undefined,"card");card.dataset.kind=kind;card.tabIndex=0;
    card.addEventListener("click",()=>select(kind));card.addEventListener("focus",()=>select(kind));
    card.append(element("div",kind==="paragraph"?"Summary Point":"Review Question","label"),element("h3",kind==="paragraph"?item.title:"Test Your Understanding"));
    if(kind==="question"&&!item.question){
      card.append(element("p",item.question_error||"لم يكتمل إنشاء السؤال.","muted"));
      if(!item.source_insufficient){const retry=button("إنشاء السؤال فقط",()=>retryQuestion(item,session,current));retry.disabled=Boolean(item.questionPending)||busy;card.append(retry);}
      container.append(card);continue;
    }
    card.append(element("p",item[kind],"content"));
    if(kind==="paragraph"&&item.summary_extractive)card.append(element("small","مقتطف من النص الأصلي؛ لم يتوفر ملخص مولد.","muted"));
    const citation=element("details",undefined,"citation");
    const location=kind==="paragraph"?item.paragraph_locator:item.question_locator;
    const quote=kind==="paragraph"?item.paragraph_evidence:item.evidence;
    const scope=kind==="paragraph"?item.paragraph_evidence_scope:item.question_evidence_scope;
    const referenceLabel=scope==="section"?"النص المرجعي للقسم":scope==="reference"?"المقطع المرجعي":"المصدر";
    citation.append(element("summary",referenceLabel+" · "+(location||source.label)),element("p",quote||source.text,"source"));card.append(citation);
    if(kind==="question")renderQuiz(card,item,session,current);
    if(!item.source_insufficient)card.append(button("مش عاجبتني · إعادة الصياغة",e=>{e.stopPropagation();openFeedback(kind);}));
    container.append(card);
  }
  const reference=element("details");reference.append(element("summary","النص الأصلي · "+source.label),element("p",source.text,"source"));container.append(reference);
  select(selected);
}
async function retryQuestion(item,own,index){
  if(item.questionPending||item.source_insufficient||busy)return;
  item.questionPending=true;item.question_error="جارٍ إنشاء السؤال…";render(true);
  try{
    const result=await request("/api/quiz/question",{source:own.sources[index],model:own.model});
    Object.assign(item,result);
    delete item.quiz;
  }catch(e){item.question_error=e.message;}
  finally{delete item.questionPending;if(session===own&&current===index)render(true);}
}function shuffle(values){
  const copy=[...values];
  for(let i=copy.length-1;i>0;i--){
    const j=Math.floor(Math.random()*(i+1));
    [copy[i],copy[j]]=[copy[j],copy[i]];
  }
  return copy;
}
function renderQuiz(card,item,own,index){
  const q=item.quiz??(item.quiz={mode:"text",draft:"",choice:null,options:null,score:null,busy:false,error:""});
  const area=element("div",undefined,"quiz");
  const redraw=()=>{if(session===own&&session.items[index]===item&&current===index)render(true);};
  function modeButton(mode,label){
    const b=button(label,()=>{if(q.mode!==mode){q.mode=mode;q.score=null;q.error="";redraw();}});
    b.setAttribute("aria-pressed",String(q.mode===mode));b.classList.toggle("active",q.mode===mode);b.disabled=q.busy;return b;
  }
  const modes=element("div",undefined,"quiz-modes");
  modes.append(modeButton("text","Text Answer"),modeButton("choice","Multiple Choice"));
  area.append(modes);
  if(q.mode==="text"){
    const label=element("label","اكتب إجابتك");
    const input=element("textarea");input.rows=3;input.value=q.draft;input.placeholder="اكتب إجابتك هنا…";
    input.disabled=q.busy;input.addEventListener("input",()=>{q.draft=input.value;q.score=null;q.error="";area.querySelector(".quiz-result")?.remove();area.querySelector(".quiz-error")?.remove();});
    label.append(input);area.append(label);
    const submit=button("تحقّق من الإجابة",async()=>{
      if(!q.draft.trim()){q.error="اكتب إجابة أولًا.";redraw();return;}
      q.busy=true;q.score=null;q.error="";redraw();
      try{
        const {quiz,...question}=item;
        const result=await request("/api/quiz/grade",{item:question,model:own.model,answer:q.draft});
        q.score=result.score;q.estimated=result.estimated;
      }catch(e){q.error=e.message;}finally{q.busy=false;redraw();}
    });
    submit.className="primary";submit.disabled=q.busy;area.append(submit);
  }else if(!q.options){
    const create=button("إنشاء خيارات السؤال",async()=>{
      q.busy=true;q.error="";redraw();
      try{
        const {quiz,...question}=item;
        const data=await request("/api/quiz/choices",{item:question,model:own.model});
        q.options=shuffle(data.options);q.choice=null;q.score=null;
      }catch(e){q.error=e.message;}finally{q.busy=false;redraw();}
    });
    create.className="primary";create.disabled=q.busy;area.append(create);
  }else{
    const choices=element("div",undefined,"quiz-options");
    q.options.forEach((option,i)=>{
      const b=button("",()=>{q.choice=option;q.score=null;redraw();});
      b.append(element("span",String.fromCharCode(65+i),"option-letter"),element("span",option));
      b.setAttribute("aria-pressed",String(q.choice===option));
      b.classList.toggle("active",q.choice===option);choices.append(b);
    });
    area.append(choices);
    const check=button("تحقّق من الإجابة",()=>{q.score=q.choice===item.answer?100:0;q.estimated=false;q.error="";redraw();});
    check.className="primary";check.disabled=q.choice===null;area.append(check);
  }
  if(q.busy)area.append(element("p",q.mode==="text"?"جارٍ التصحيح…":"جارٍ إعداد الخيارات…","muted"));
  if(q.error)area.append(element("p",q.error,"quiz-error"));
  if(Number.isFinite(q.score)){
    const result=element("div",undefined,"quiz-result");
    const verdict=q.score===100?"صحيحة":q.score===0?"غير صحيحة":"صحيحة جزئيًا";
    result.append(element("strong",q.score+"% · "+verdict,"quiz-score"));
    if(q.estimated)result.append(element("small","تقييم تقديري","muted"));
    result.append(element("h4","Source Evidence"),element("p",item.evidence,"source"),
      element("small",item.question_locator||item.source.label),element("h4","Model Answer"),element("p",item.answer));
    area.append(result);
  }else{
    const reveal=element("details");reveal.append(element("summary","إظهار الإجابة دون اختبار"),element("p",item.answer));area.append(reveal);
  }
  card.append(area);
}
async function generate(index){
  if(!session||session.items[index]||session.pending.size||session.pending.has(index))return;
  if(activeGenerationJob)return;
  const manual=!busy;
  if(manual){busy=true;cancelRequested=false;runningGeneration=true;$("start").disabled=true;$("cancel").disabled=false;$("studyCancel").disabled=false;$("studyProgress").hidden=false;$("studyProgressBar").removeAttribute("value");$("studyProgressText").textContent="جارٍ إعادة إنشاء القسم…";}
  const own=session;own.pending.add(index);own.failed.delete(index);own.failureReasons?.delete(index);if(session===own)render();
  try{
    const info=await request("/api/jobs/generate",{source:own.sources[index],model:own.model});
    activeGenerationJob=info.id;generationChars=0;
    if(cancelRequested)await request("/api/jobs/cancel",{id:activeGenerationJob});
    const result=await pollJob(info.id,false);
    if(!cancelRequested){own.items[index]=result.item;if(session===own)render();return true;}
  }catch(e){if(!cancelRequested){own.failed.add(index);own.failureReasons?.set(index,e.message);status("تعذر إنشاء "+sectionTitle(own.sources[index],null)+" — "+e.message);if(e.status===404||e.status>=500||e instanceof TypeError||/تعذر الاتصال بـ Ollama|تجاوز Ollama مهلة التوليد|انقطع اتصال Ollama/.test(e.message))return "fatal";return false;}}
  finally{activeGenerationJob=null;own.pending.delete(index);if(manual){const count=own.items.filter(Boolean).length;$("studyProgressBar").value=100*count/own.items.length;$("studyProgressText").textContent=cancelRequested?"تم إلغاء إنشاء القسم.":"تم إنشاء "+count+" من "+own.items.length+" قسم";finish();}if(session===own)render();}}
const JOB_KEY="adaptive-study-job";
function phaseText(job){
  const phrases={preparing:"جارٍ إعداد المصدر",downloading:"جارٍ تنزيل الصوت",pdf:"جارٍ قراءة صفحات PDF",
    loading_model:"جارٍ تحميل Whisper",transcribing:"جارٍ تفريغ الصوت محليًا",cancelling:"جارٍ إلغاء المعالجة وحذف الملفات المؤقتة"};
  if(job.state==="cancelling") return phrases.cancelling;
  return phrases[job.phase]||"جارٍ معالجة المصدر";
}
function progress(value,text){
  $("progressPanel").hidden=false;
  if(Number.isFinite(value)) $("progress").value=Math.max(0,Math.min(100,value));
  else $("progress").removeAttribute("value");
  $("progressText").textContent=text+(Number.isFinite(value)?" · "+Math.round(value)+"٪":"");
}
function clockText(seconds){
  const s=Math.floor(seconds), hours=Math.floor(s/3600), minutes=Math.floor(s/60)%60;
  return (hours?String(hours).padStart(2,"0")+":":"")+String(minutes).padStart(2,"0")+":"+String(s%60).padStart(2,"0");
}
function showJob(job){
  let text=phaseText(job);
  if(job.phase==="transcribing"&&job.total>0) text+=" · "+clockText(job.position)+" / "+clockText(job.total);
  if(job.phase==="pdf"&&job.total>0) text+=" · صفحة "+job.position+" من "+job.total;
  progress(job.percent,text);status(text+"…");
}
function saveJob(id,model){sessionStorage.setItem(JOB_KEY,JSON.stringify({id,model}));}
function clearJob(){sessionStorage.removeItem(JOB_KEY);}
async function pollJob(id,showProgress=true){
  while(true){
    const job=await request("/api/jobs/"+encodeURIComponent(id));
    if(job.state==="complete")return job.result;
    if(job.state==="cancelled")throw Error("تم إلغاء المعالجة وحذف الملفات المؤقتة.");
    if(job.state==="failed")throw Error(job.error||"تعذر استخراج المصدر.");
    if(showProgress)showJob(job);else if(job.phase==="generating"){generationChars=job.position||0;}
    await new Promise(resolve=>setTimeout(resolve,700));
  }
}
function begin(){
  busy=true;cancelRequested=false;$("start").disabled=true;$("cancel").disabled=false;
  progress(null,"جارٍ إعداد المصدر");status("جارٍ إعداد المصدر…");
}
function finish(){
  busy=false;runningGeneration=false;activeJob=null;clearJob();
  $("start").disabled=false;$("cancel").disabled=true;$("studyCancel").disabled=true;if(session)render();
}
async function buildSession(input,model){
  if(cancelRequested){status("تم إلغاء المعالجة.");return;}
  session={...input,model,items:Array(input.sources.length).fill(null),pending:new Set(),failed:new Set(),failureReasons:new Map()};current=0;selected="paragraph";render();
  $("study").scrollIntoView({behavior:"smooth"});
  await processSections(input.sources.map((_,index)=>index));
}
async function processSections(indices){
  if(!indices.length)return;
  runningGeneration=true;activeJob=null;clearJob();
  $("studyProgress").hidden=false;$("studyCancel").disabled=false;
  const total=indices.length, started=performance.now();
  let finished=0, successful=0, successfulSeconds=0, sectionStarted=started;
  const update=()=>{
    if(cancelRequested)return;
    const complete=session.items.filter(item=>item?.question).length, remaining=total-finished;
    const elapsed=(performance.now()-started)/1000;
    const text="القسم "+Math.min(finished+1,total)+" من "+total+" · ناجح "+complete+" · تمت محاولة "+finished+" · متبقي "+remaining;
    const timing=successful>0&&remaining>0?" · متبقٍ تقريبًا "+clockText(Math.max(0,successfulSeconds/successful*remaining-(performance.now()-sectionStarted)/1000)):"";
    const activity=generationChars>0?" · استُلِم "+generationChars+" حرفًا من النموذج":" · بانتظار استجابة النموذج";
    progress(100*finished/total,text+timing+activity);
    $("studyProgressBar").value=100*finished/total;
    $("studyProgressText").textContent=text+timing+activity+" · المنقضي "+clockText(elapsed);
  };
  const timer=setInterval(update,1000);
  try{
    for(let i=0;i<total&&!cancelRequested;i++){
      update();status("إنشاء الملخص والأسئلة · "+(i+1)+" من "+total+"…");
      generationChars=0;sectionStarted=performance.now();
      const outcome=await generate(indices[i]);
      if(outcome===true&&session.items[indices[i]]?.question){successful++;successfulSeconds+=(performance.now()-sectionStarted)/1000;}
      finished++;sectionStarted=performance.now();update();
      if(outcome==="fatal"){
        $("studyProgressText").textContent="توقف إنشاء الأقسام بسبب مشكلة في الاتصال أو نسخة الخادم. تحقق من رسالة الخطأ قبل إعادة المحاولة.";
        status("توقف الإنشاء بعد خطأ في الخادم. لم تُرسل بقية الأقسام.");return;
      }
    }
  }finally{clearInterval(timer);}
  const count=session.items.filter(Boolean).length;
  if(cancelRequested){$("studyProgressText").textContent="تم إيقاف الإنشاء. الأقسام المتاحة: "+count;status("تم إيقاف إنشاء الأقسام. الأقسام المنشأة متاحة للمراجعة.");return;}
  const ready=session.items.filter(item=>item?.question).length;
  const sparse=session.items.filter(item=>item?.source_insufficient).length;
  const partial=count-ready-sparse, incomplete=session.items.length-count;
  const outcome="ملخص وسؤال: "+ready+" · ملخص فقط: "+partial+" · نص غير كافٍ: "+sparse+" · متبقي: "+incomplete;
  $("studyProgressBar").value=100;$("studyProgressText").textContent=outcome;
  progress(100,"اكتملت محاولة الإنشاء");status(outcome);
}
$("retryAll").onclick=async()=>{
  if(busy||!session)return;
  const indices=session.items.flatMap((item,index)=>item?[]:[index]);
  if(!indices.length)return;
  begin();render();
  try{await processSections(indices);}catch(e){status(e.message);}
  finally{finish();}
};
async function runJob(info,model){
  activeJob=info.id;saveJob(activeJob,model);
  if(cancelRequested)await request("/api/jobs/cancel",{id:activeJob});
  const input=await pollJob(activeJob);
  await buildSession(input,model);
}
$("start").onclick=async()=>{
  if(busy)return;
  const file=$("file").files[0],url=$("url").value.trim(),model=$("model").value;
  if(Boolean(file)===Boolean(url)){status("اختر ملفا واحدا أو أدخل رابطا واحدا.");return;}
  begin();
  try{
    const info=file?await request("/api/jobs/extract?name="+encodeURIComponent(file.name),file,true):await request("/api/jobs/link",{url});
    await runJob(info,model);
  }catch(e){status(e.message);progress(null,e.message);}
  finally{finish();}
};
$("cancel").onclick=async()=>{
  if(!busy)return;
  cancelRequested=true;$("cancel").disabled=true;$("studyCancel").disabled=true;
  status("جارٍ إلغاء المعالجة…");progress(null,"جارٍ إلغاء المعالجة");
  if(activeJob||activeGenerationJob){
    try{await request("/api/jobs/cancel",{id:activeJob||activeGenerationJob});}
    catch(e){status(e.message);$("cancel").disabled=false;}
  }
  if(runningGeneration){$("studyProgressText").textContent="جارٍ إيقاف إنشاء القسم الحالي…";status("جارٍ إيقاف إنشاء القسم الحالي والأقسام التالية.");}
};
$("studyCancel").onclick=()=>$("cancel").click();
async function resumeJob(){
  let saved;
  try{saved=JSON.parse(sessionStorage.getItem(JOB_KEY));}catch(e){clearJob();}
  if(!saved?.id)return;
  begin();
  try{await runJob({id:saved.id},saved.model);}
  catch(e){status(e.message);progress(null,e.message);}
  finally{finish();}
}$("prev").onclick=()=>{if(current>0){current--;selected="paragraph";render();}};
$("next").onclick=()=>{if(current<session.sources.length-1){current++;selected="paragraph";render();}};
$("export").onclick=()=>{const {pending,failed,failureReasons,...data}=session;const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="study-session.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
function openFeedback(kind){
  if(!session?.items[current])return;select(kind);
  target={session,index:current,kind};$("target").textContent=kind==="paragraph"?"الفقرة المحددة":"السؤال المحدد وإجابته الحالية ستبقى كما هي";
  $("reason").value="";$("voiceStatus").textContent="الميكروفون متوقف";$("feedback").showModal();
}
$("regenerate").onclick=async()=>{
  if(!target||recorder)return;
  const saved=target,item=saved.session.items[saved.index],button=$("regenerate");
  button.disabled=true;$("voiceStatus").textContent="جارٍ إعادة الصياغة…";
  try{const data=await request("/api/regenerate",{item,kind:saved.kind,model:saved.session.model,reason:$("reason").value});
    item[saved.kind]=data.text;if(saved.kind==="paragraph")item.summary_extractive=false;if(saved.kind==="question")delete item.quiz;if(session===saved.session)render(true);$("feedback").close();status("تم تحديث العنصر المحدد.");
  }catch(e){$("voiceStatus").textContent=e.message;}finally{button.disabled=false;}
};
function stopMic(){if(recorder&&recorder.state==="recording")recorder.stop();micStream?.getTracks().forEach(t=>t.stop());micStream=null;}
$("feedback").addEventListener("close",()=>{target=null;stopMic();});
$("mic").onclick=async()=>{
  if(recorder){$("mic").disabled=true;stopMic();return;}
  const captured=target;
  try{micStream=await navigator.mediaDevices.getUserMedia({audio:true,video:false});if(target!==captured){stopMic();return;}
    const chunks=[], r=new MediaRecorder(micStream);recorder=r;
    r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
    r.onstop=async()=>{micStream?.getTracks().forEach(t=>t.stop());micStream=null;$("mic").textContent="🎙 بدء تسجيل السبب";
      try{if(target===captured){$("voiceStatus").textContent="جارٍ تفريغ التسجيل محليًا…";const data=await request("/api/voice",new Blob(chunks,{type:r.mimeType}),true);
        if(target===captured){$("reason").value+=($("reason").value?" ":"")+data.text;$("voiceStatus").textContent=data.text?"تم التفريغ. راجع النص ثم أكّد.":"لم يُلتقط كلام واضح.";}}
      }catch(e){if(target===captured)$("voiceStatus").textContent=e.message;}finally{recorder=null;$("mic").disabled=false;}};
    r.start();$("mic").textContent="إيقاف التسجيل";$("voiceStatus").textContent="الميكروفون يسجل الآن";
  }catch(e){stopMic();recorder=null;$("voiceStatus").textContent="تعذر تشغيل الميكروفون: "+e.message;}
};
function stopCamera(){
  cameraLoop++;cameraStream?.getTracks().forEach(t=>t.stop());cameraStream=null;$("video").srcObject=null;$("video").hidden=true;$("faceExpression").hidden=true;
  $("camera").textContent="تشغيل الكاميرا";$("camStatus").textContent="الكاميرا متوقفة";$("suggestion").hidden=true;
}
$("camera").onclick=async()=>{
  if(cameraStream){stopCamera();return;}
  $("camera").disabled=true;
  try{
    if(!modelsReady){await Promise.all([faceapi.nets.tinyFaceDetector.loadFromUri("/models"),faceapi.nets.faceExpressionNet.loadFromUri("/models")]);modelsReady=true;}
    cameraStream=await navigator.mediaDevices.getUserMedia({video:{facingMode:"user"},audio:false});
    $("video").srcObject=cameraStream;$("video").hidden=false;$("faceExpression").hidden=false;setFaceExpression("جارٍ تحليل الصورة…");await $("video").play();
    $("camera").textContent="إيقاف الكاميرا";$("camStatus").textContent="الكاميرا تعمل محليًا";scan(++cameraLoop);
  }catch(e){stopCamera();$("camStatus").textContent="تعذر تشغيل الكاميرا: "+e.message;}finally{$("camera").disabled=false;}
};
const visualExpressions={
  neutral:"تعبير محايد",
  happy:"ابتسامة أو ملامح منفرجة",
  sad:"ملامح تشبه الحزن",
  angry:"ملامح عبوس",
  surprised:"ملامح تشبه الدهشة",
  disgusted:"ملامح انقباض",
  fearful:"ملامح تشبه الخوف"
};
function visibleExpression(faces){
  if(!faces.length)return {kind:null,label:"لا يظهر وجه بوضوح",score:0};
  if(faces.length!==1)return {kind:null,label:"يظهر أكثر من وجه",score:0};
  const expressions=faces[0].expressions;
  if(!expressions)return {kind:null,label:"التعبير غير واضح",score:0};
  const ranked=Object.keys(visualExpressions).filter(key=>Number.isFinite(expressions[key])).sort((a,b)=>expressions[b]-expressions[a]);
  const kind=ranked[0],score=expressions[kind]||0;
  return score>=.55?{kind,label:visualExpressions[kind],score}:{kind:null,label:"التعبير غير واضح",score:0};
}
function setFaceExpression(label){
  const value=$("faceExpressionValue");
  if(value.textContent!==label)value.textContent=label;
}
async function scan(token){
  let streak=0,last="",suggested="",observed="";
  while(cameraStream&&token===cameraLoop){
    if(!document.hidden&&!$("feedback").open){
      const key=current+"/"+selected;
      if(key!==last){last=key;streak=0;suggested="";observed="";}
      try{
        const faces=await faceapi.detectAllFaces($("video"),new faceapi.TinyFaceDetectorOptions({inputSize:224,scoreThreshold:.6})).withFaceExpressions();
        if(token!==cameraLoop)return;
        if(document.hidden||$("feedback").open){streak=0;continue;}
        const observation=visibleExpression(faces);
        setFaceExpression(observation.label);
        $("camStatus").textContent="الكاميرا تعمل محليًا";
        if(current+"/"+selected!==key){streak=0;continue;}
        const eligible=Boolean(session?.items[current]?.[selected])&&["angry","sad","disgusted","surprised"].includes(observation.kind)&&observation.score>.75;
        if(eligible){streak=observation.kind===observed?streak+1:1;observed=observation.kind;}
        else{streak=0;observed="";}
        if(streak>=4&&suggested!==key){
          $("suggestionText").textContent="لوحظ تعبير متكرر: "+observation.label+". هل ترغب بمراجعة العنصر المحدد؟";
          $("suggestion").hidden=false;suggested=key;
        }
      }catch(e){$("camStatus").textContent="تعذر تحليل الصورة.";setFaceExpression("التعبير غير متاح");streak=0;observed="";}
    }else{streak=0;observed="";setFaceExpression("التحليل متوقف مؤقتًا");}
    await new Promise(resolve=>setTimeout(resolve,900));
  }
}$("review").onclick=()=>openFeedback(selected);$("dismiss").onclick=()=>$("suggestion").hidden=true;
window.addEventListener("pagehide",()=>{stopCamera();stopMic();});models();resumeJob();

















