import test from 'node:test';
import assert from 'node:assert/strict';
import {api} from './service.mjs';
import {seed,phases} from './model.mjs';
import {applyTask} from './task-review.mjs';

test('AI workflows use the saved provider contract and grounded case IDs, without model writes',async t=>{
  const state=seed();state.manager='m';state.cases[0].steps[1].tasks.push({id:'tk',name:'Check CRM access',state:'Not started',owner:'ah',due:'',evidence:'Original'});
  state.entries.push({id:'move',kind:'Planned',caseId:'uc1',resource:'ah',days:2,week:'2099-01-19'});
  const user={id:'m',email:'m@example.invalid'},env={LLM_BASE_URL:'https://model.example/v1',LLM_MODEL:'internal',LLM_API_KEY:'test-only'};
  const store={get:async()=>structuredClone(state)};
  let result='',error,head={};
  const mock=t.mock.method(globalThis,'fetch',async(url,init)=>{
    assert.equal(url,'https://model.example/v1/chat/completions');
    assert.equal(init.headers.Authorization,'Bearer test-only');
    assert.equal(JSON.parse(init.body).model,'internal');
    return error?Response.json({error},{status:429,headers:head}):Response.json({choices:[{message:{content:JSON.stringify(result)}}]});
  });
  const post=async(url,body)=>await api(new Request('https://example.invalid'+url,{method:'POST',body:JSON.stringify(body)}),env,store,user);
  const card={title:'Shared document index',evidence:'CRM and standards use documents',action:'Confirm shared metadata keys',caseIds:['uc1','uc3'],sources:'CRM and E-Standards',grain:'One document version',contract:'Document ID and version'};
  result=[card,{...card,title:'Invented',caseIds:['unknown','uc1']}];
  const products=await(await post('/api/advisory',{kind:'products'})).json();
  assert.equal(products.rows.length,1);assert.equal(products.rows[0].contract,card.contract);
  assert.equal((await(await post('/api/advisory',{kind:'analysis'})).json()).rows[0].action,card.action);
  result=[{...card,entryId:'move',proposedWeek:'2099-01-12'}];
  const optimized=await(await post('/api/advisory',{kind:'optimize'})).json();
  assert.equal(optimized.rows[0].plan.moves[0].to,'2099-01-12');
  assert.equal(state.entries.at(-1).week,'2099-01-19');
  result=[{caseId:'uc1',step:'Source Inventory',field:'task',taskId:'tk',after:'Check CRM access',state:'Done',sourceIndex:0},
    {caseId:'uc1',step:'Source Inventory',field:'task',after:'Confirm the extract',owner:'db',due:'2026-12-02',sourceIndex:1}];
  const meeting={name:'Morning standup',source:'CRM access check completed.\nDaniyal to confirm the extract by December 2.'};
  const review=await(await post('/api/review',{text:meeting.source})).json();
  assert.equal(review.items.length,2);assert.equal(review.items[0].decision,'Pending');
  const step=state.cases[0].steps[1];
  assert.equal(step.tasks[0].state,'Not started');
  applyTask(step,review.items[0],meeting);applyTask(step,review.items[1],meeting);
  assert.equal(step.tasks[0].state,'Done');assert.equal(step.tasks[1].owner,'db');assert.match(step.tasks[0].evidence,/Original[\s\S]+CRM access check completed/);
  assert.throws(()=>applyTask(step,review.items[1],meeting),/already exists/);
  assert.throws(()=>applyTask(step,review.items[0],meeting),/task changed/);
  for(const [code,expected] of [['credit_balance_exhausted',/balance is exhausted/],['project_spend_limit_exceeded',/project reached its spending limit/],['insufficient_quota',/insufficient quota/],['rate_limit_exceeded',/temporary rate limit/],['unknown',/did not identify/]]){
    error={code,message:'Provider internal detail'};
    const response=await post('/api/advisory',{kind:'analysis'});assert.equal(response.status,429);const reply=await response.json();assert.match(reply.error,expected);assert.doesNotMatch(reply.error,/Provider internal/);
  }
  head={'retry-after':'15'};assert.match((await(await post('/api/ai-connection',{operation:'test'})).json()).error,/15 seconds/);
  assert.ok(mock.mock.callCount()>=10);
});

test('registry board moves across every stage and reviewed tasks persist via normal UI actions',async()=>{
  let saved=seed();saved.manager='m';saved.streams=[{id:'old',name:'Historical group'}];saved.cases[0].stream='old';
  const store={get:async()=>structuredClone(saved),put:async(value,rev)=>{if(saved.version!==rev)return false;saved=structuredClone(value);return true}};
  const user={id:'m',email:'test@example.invalid'};
  const elements=new Map(),events={};
  function element(key){if(!elements.has(key))elements.set(key,{innerHTML:'',style:{},classList:{remove(){},toggle(){},add(){}},dataset:{},querySelectorAll:()=>[],close(){},showModal(){}});return elements.get(key)}
  globalThis.document={querySelector:element,querySelectorAll:()=>[],addEventListener(){},body:element('body')};globalThis.location={hash:'#portfolio'};
  globalThis.window={addEventListener:(k,f)=>events[k]=f,scrollTo(){}};
  const configured={LLM_BASE_URL:'https://provider.example/v1',LLM_MODEL:'mock'};
  const product={title:'Reusable document metadata',evidence:'Both use cases ingest documents',action:'Agree a canonical document key',caseIds:['uc1','uc3'],grain:'One document',sources:'CRM and standards',contract:'Stable document ID'};
  globalThis.fetch=(path,init)=>String(path).startsWith('https://provider.example/')?Promise.resolve(Response.json({choices:[{message:{content:JSON.stringify([product])}}]})):api(new Request('https://example.invalid'+path,init),configured,store,user);
  await import('./views.mjs');
  const {handlers,app,update}=await import('./ui.mjs');
  handlers.nav('registry',{toString:()=>'[object HTMLButtonElement]'});assert.equal(location.hash,'#registry');
  assert.equal(app.route,'registry');assert.match(element('#main').innerHTML,/Use Case Registry/);assert.doesNotMatch(element('#main').innerHTML,/workstream|Historical group/i);
  handlers.display('Board');const board=element('#results');
  assert.match(element('#main').innerHTML,/draggable="true"/);
  for(const stage of Object.keys(phases)){
    const transfer={setData(){}};board.ondragstart({target:{closest:()=>({dataset:{case:'uc1'}})},dataTransfer:transfer});
    board.ondrop({target:{closest:()=>({dataset:{stage}})},preventDefault(){}});
    for(let i=0;i<20&&saved.cases[0].stage!==stage;i++)await new Promise(r=>setTimeout(r,5));
    assert.equal(saved.cases[0].stage,stage);
  }
  assert.equal(saved.cases[0].status,'Onboarded');
  await update('Imported test standup',s=>s.meetings.push({id:'meeting',name:'Standup',source:'Check feed access.',at:'2026-11-29',items:[{id:'item',field:'task',caseId:'uc1',step:'Source Inventory',after:'Check feed access',taskState:'In progress',taskId:'',taskOwner:'ah',beforeTask:null,quote:'Check feed access.',decision:'Pending'}]}));
  await handlers.accept('meeting~item');await handlers['apply-meeting']('meeting');
  assert.equal(saved.cases[0].steps[1].tasks[0].name,'Check feed access');assert.equal(saved.meetings[0].items[0].decision,'Applied');
  for(const [route,title] of [['today','Executive Overview'],['settings','Workspace settings'],['intelligence','Delivery analysis'],['products','Reusable Data Products']]){
    location.hash='#'+route;events.hashchange();assert.match(element('#main').innerHTML,new RegExp(title));
    if(route!=='settings')assert.doesNotMatch(element('#main').innerHTML,/Workstream pulse|All workstreams/);
  }
  await handlers['run-ai']('products');
  assert.equal(saved.advisory.products.rows.length,1);
  assert.match(element('#main').innerHTML,/Reusable document metadata/);
  await handlers.shortlist(saved.advisory.products.rows[0].id);
  assert.equal(saved.productList[0].caseIds.length,2);
  await handlers['run-ai']('products');
  assert.equal(saved.productList.length,1);assert.match(element('#main').innerHTML,/Shortlisted products/);
});


test('Executive Overview compares reviewed reports, traces changes and validates AI citations',async t=>{
 const {overviewData,executiveSources,briefKey}=await import('./overview-data.mjs');
 const s=seed();s.manager='manager';
 s.reports=[
   {id:'reviewed',name:'Reviewed baseline',end:'2026-11-29',created:'2026-11-29T12:00:00Z',status:'Reviewed'},
   {id:'draft',name:'Draft',end:'2026-11-30',created:'2026-11-30T12:00:00Z',status:'Draft'}
 ];
 s.audit=[
   {id:'ai',at:'2026-11-29T15:00:00Z',what:'Executive brief refreshed',changes:[{path:'executiveBrief',after:{}}]},
   {id:'move',at:'2026-11-29T13:10:00Z',what:'Moved CRM',changes:[{path:'cases/uc1/stage',before:'Discover',after:'Design'}]},
   {id:'early',at:'2026-11-29T11:00:00Z',what:'Changed budget',changes:[{path:'budget',before:240,after:260}]}
 ];
 const data=overviewData(s);
 assert.equal(data.baseline.id,'reviewed');
 assert.deepEqual(data.changes.map(e=>e.id),['move']);
 assert.equal(data.changes[0].items[0].source,'case/uc1');
 assert.equal(data.effort.balance,168);
 assert.equal(data.decisions[0].source,'dependency/b1');
 const lines=[{text:'Three onboarded cases are in delivery.',source:'registry'},
  {text:'Confirm ownership of CRM source access.',source:'dependency/b1'},
  {text:'168 person-days remain in the approved budget.',source:'effort'}];
 let reply={headline:'CRM source access needs an owner',lines};
 t.mock.method(globalThis,'fetch',async(url,init)=>{
   assert.equal(url,'https://provider.example/v1/chat/completions');
   assert.doesNotMatch(init.body,/executiveBrief|Ahmed Hassan|Review.*baseline/);
   return Response.json({choices:[{message:{content:JSON.stringify(reply)}}]});
 });
 const request=()=>api(new Request('https://example.invalid/api/executive-brief',{method:'POST',body:'{}'}),{LLM_BASE_URL:'https://provider.example/v1',LLM_MODEL:'test-model'},{get:async()=>s},{id:'manager',email:'m@example.invalid'});
 const result=await request();
 assert.equal(result.status,200);
 assert.equal((await result.json()).key,briefKey(executiveSources(data)));
 reply={...reply,lines:[...lines.slice(0,2),{text:'Invalid citation',source:'unknown'}]};
 assert.equal((await request()).status,502);
});

test('SteerCo outline uses the saved report and validates slide content',async t=>{
 const s=seed();s.manager='m';s.reports=[{id:'saved',name:'COE SteerCo update',body:'168 person-days remaining. Request a CRM source owner.',start:'2026-11-29',end:'2026-11-30',status:'Reviewed'}];
 const env={LLM_BASE_URL:'https://model.example/v1',LLM_MODEL:'configured',LLM_API_KEY:'test-only'};
 const store={get:async()=>s},user={id:'m',email:'m@example.invalid'};
 const post=id=>api(new Request('https://workspace.example/api/steerco-slides',{method:'POST',body:JSON.stringify({id,body:'Client override'})}),env,store,user);
 let response={subtitle:'Priorities and delivery decisions',slides:[{kind:'decisions',title:'Assign a CRM source owner',points:[{label:'Source access',detail:'Confirm the accountable owner.'}]}]};
 const fetch=t.mock.method(globalThis,'fetch',async (url,init)=>{
   assert.equal(url,'https://model.example/v1/chat/completions');
   const req=JSON.parse(init.body);
   assert.equal(req.model,'configured');
   assert.match(req.messages.at(-1).content,/168 person-days/);
   assert.doesNotMatch(req.messages.at(-1).content,/Client override/);
   return Response.json({choices:[{message:{content:JSON.stringify(response)}}]});
 });
 assert.equal((await post('missing')).status,404);
 assert.equal(fetch.mock.callCount(),0);
 assert.deepEqual(await (await post('saved')).json(),response);
 response.slides[0].kind='unknown';
 assert.equal((await post('saved')).status,502);
});
