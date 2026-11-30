import {app,$,head,esc,btn,icon,call} from './ui.mjs';

const prompts=['What is blocking delivery?','How many person-days remain?','Which use cases are in negotiation?'];
let thread=[], busy=false, draft='', chatError='';
const setupButton=()=>app.role==='Manager'?btn('AI connection','nav','ai-connection','','settings'):'';
const main=()=>$('#main');

export function assistantView(){
  const connected=app.model;
  main().innerHTML=head('AI assistant','Ask about use cases, delivery dependencies and team capacity.',setupButton(),'Corporate Lakehouse')+
    '<section class="card aichat"><div class="aibar"><span class="aiavatar">'+icon('spark')+'</span><div><strong>Lakehouse assistant</strong><small>'+esc(connected?'Configured model · Registry access is read-only':'Workspace lookup · No model configured')+'</small></div>'+
    (thread.length?'<button id="newchat" class="btn sm" '+(busy?'disabled':'')+'>New chat</button>':'')+'</div>'+
    '<div class="aibody" id="aibody" role="log" aria-live="polite">'+(thread.length?thread.map(m=>'<div class="aiturn '+(m.role==='user'?'aiuser':'')+'"><b>'+esc(m.role==='user'?'You':m.mode)+'</b><div>'+esc(m.content)+'</div></div>').join(''):
    '<div class="aiempty"><div class="eyebrow">Registry questions</div><h2>What needs your attention?</h2><p>'+esc(connected?'Ask about a specific use case or start with one of these questions.':'Use workspace lookup for these questions. Connect a model for open-ended analysis and follow-ups.')+'</p><div class="aiprompts">'+prompts.map((p,i)=>'<button type="button" class="btn" data-prompt="'+i+'">'+esc(p)+'</button>').join('')+'</div></div>')+
    (busy?'<p class="muted" role="status">Preparing a reply…</p>':'')+'</div><div class="aicomposer"><form id="askform"><label for="question">Your question</label><textarea id="question" name="question" rows="2" maxlength="4000" required placeholder="Ask about the use case registry…">'+esc(draft)+'</textarea><div class="spread"><small>'+esc(connected?'Your question and relevant workspace records are sent to the configured endpoint.':'Workspace lookup uses records in this workspace.')+'</small><button class="btn primary" type="submit" '+(busy?'disabled':'')+'>Send</button></div></form><div class="formerror" role="alert">'+esc(chatError)+'</div></div></section>';
  const question=$('#question');
  question.oninput=()=>{draft=question.value};
  $('#askform').onsubmit=e=>{e.preventDefault();void send(question.value)};
  question.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();if(question.value.trim())void send(question.value)}};
  for(const button of main().querySelectorAll('[data-prompt]'))button.onclick=()=>void send(prompts[Number(button.dataset.prompt)]);
  if($('#newchat'))$('#newchat').onclick=()=>{thread=[];draft='';chatError='';assistantView()};
  const body=$('#aibody');if(thread.length)body.scrollTop=body.scrollHeight;
}
async function send(value){
  const question=value.trim();if(busy||!question)return;
  const history=thread.slice(-8).map(({role,content})=>({role,content}));
  busy=true;draft='';chatError='';thread.push({role:'user',content:question});assistantView();
  try{
    const reply=await call('/api/chat',{question,history});
    thread.push({role:'assistant',content:reply.text,mode:reply.mode});
  }catch(error){thread.pop();draft=question;chatError=error.message}
  finally{busy=false;if(app.route==='assistant'){assistantView();$('#question').focus()}}
}

let connectionLoad=0;
export async function aiConnectionView(){
  main().innerHTML=head('AI connection','Choose the model for registry analysis, optimization, reusable data products, standups and chat.',btn('Open AI assistant','nav','assistant','','spark'),'Workspace settings');
  if(app.role!=='Manager'){main().insertAdjacentHTML('beforeend','<p class="card pad">A workspace manager can configure the AI connection.</p>');return}
  const load=++connectionLoad;
  main().insertAdjacentHTML('beforeend','<section id="connpanel" class="card pad aiconfig" aria-live="polite">Loading connection…</section>');
  const panel=$('#connpanel');
  try{
    const info=await call('/api/ai-connection');
    if(load!==connectionLoad||!panel.isConnected)return;
    renderConnection(panel,info);
  }catch(error){if(panel.isConnected)panel.textContent=error.message}
}
function renderConnection(panel,info,notice=''){
  panel.innerHTML='<div class="sectionhead"><h2>Inference endpoint</h2><span class="chip '+(info.configured?'green':'')+'">'+(info.configured?'Configured':'Setup required')+'</span></div>'+
    '<form id="aiconnform" autocomplete="off"><div class="fields"><label class="full">Endpoint URL<input name="endpoint" type="url" required maxlength="2000" placeholder="https://inference.example.com/v1" value="'+esc(info.endpoint)+'"><small>Enter the OpenAI-compatible base URL or full chat completions URL.</small></label>'+
    '<label class="full">Model or deployment ID<input name="model" required maxlength="256" placeholder="Enter the ID used by your inference service" value="'+esc(info.model)+'"></label>'+
    '<label class="full">Authentication<select name="keyMode">'+(info.hasKey?'<option value="keep">Use saved API key</option>':'')+'<option value="replace">'+(info.hasKey?'Replace API key':'Enter API key')+'</option><option value="none">No API key</option></select></label>'+
    '<label class="full" id="keyrow">API key<input name="key" type="password" maxlength="8192" autocomplete="new-password" spellcheck="false" autocapitalize="off"><small>The key is encrypted on the server. A saved key cannot be displayed.</small></label></div>'+
    '<div class="actions aipanelactions"><button class="btn primary" type="submit">Save connection</button><button id="testconnection" class="btn" type="button" '+(info.configured?'':'disabled')+'>Test connection</button></div>'+
    '<p class="sub">Testing sends a short test prompt. Chat and standup review send workspace content when you use them.</p><div id="connectstatus" class="ainotice" role="status">'+esc(notice)+'</div></form>';
  const form=panel.querySelector('form'),fields=form.elements,status=panel.querySelector('#connectstatus'),test=panel.querySelector('#testconnection');
  const sync=()=>{
    const show=fields.keyMode.value==='replace';
    panel.querySelector('#keyrow').hidden=!show;
    fields.key.disabled=!show;fields.key.required=show;
    if(!show)fields.key.value='';
    test.disabled=!info.configured||fields.endpoint.value.trim()!==info.endpoint||fields.model.value.trim()!==info.model||fields.keyMode.value==='replace'||(info.hasKey&&fields.keyMode.value==='none');
  };
  if(info.configured&&!info.hasKey)fields.keyMode.value='none';
  fields.endpoint.oninput=()=>{if(info.hasKey&&fields.keyMode.value==='keep'&&fields.endpoint.value.trim()!==info.endpoint)fields.keyMode.value='replace';sync()};
  fields.model.oninput=sync;fields.keyMode.onchange=sync;sync();
  let working=false;
  function lock(value){working=value;for(const el of form.querySelectorAll('input,select,button'))el.disabled=value;if(!value)sync()}
  form.onsubmit=async e=>{
    e.preventDefault();if(working)return;
    const mode=fields.keyMode.value;
    const data={operation:'save',revision:info.revision,endpoint:fields.endpoint.value.trim(),model:fields.model.value.trim(),keyMode:mode,...(mode==='replace'?{key:fields.key.value}:{})};
    lock(true);status.textContent='Saving connection…';
    try{const updated=await call('/api/ai-connection',data);app.model=updated.configured;fields.key.value='';if(panel.isConnected)renderConnection(panel,updated,'Saved. Test the connection to verify the endpoint and model.')}
    catch(error){status.textContent=error.message;lock(false)}
  };
  test.onclick=async()=>{
    if(working)return;lock(true);status.textContent='Waiting for the model…';
    try{await call('/api/ai-connection',{operation:'test'});status.textContent='Connection successful. The model returned a reply.'}catch(error){status.textContent=error.message}
    finally{lock(false)}
  };
}
