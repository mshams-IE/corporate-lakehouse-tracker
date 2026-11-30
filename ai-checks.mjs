import test from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {api} from './service.mjs';

test('manager connection, encrypted persistence, grounded chat and standup review share one model',async t=>{
  let state,record;
  const env={AI_CONFIG_SEAL:randomBytes(32).toString('base64')};
  const storage={get:async()=>structuredClone(state),put:async s=>{state=structuredClone(s);return true},
    getAI:async()=>structuredClone(record),putAI:async(r,rev)=>{if((record?.revision||'')!==rev)return false;record=structuredClone(r);return true}};
  const owner={id:'first',email:'owner@demo.invalid'},viewer={id:'second',email:'viewer@demo.invalid'};
  const request=async(path,body,user=owner,headers={})=>{
    const url='https://workspace.example'+path;
    const res=await api(new Request(url,body?{method:'POST',body:JSON.stringify(body),headers}:{}),env,storage,user);
    return {status:res.status,body:await res.json()};
  };
  await request('/api/state');
  assert.equal((await request('/api/ai-connection',undefined,viewer)).status,403);
  assert.equal((await request('/api/chat',{question:'How many person-days remain?'},viewer)).body.text.includes('168'),true);
  const apiKey='sample-only-'+crypto.randomUUID();
  const payload={operation:'save',endpoint:'https://model.example/v1/chat/completions',model:'internal-model',keyMode:'replace',key:apiKey,revision:''};
  assert.equal((await request('/api/ai-connection',payload,viewer)).status,403);
  assert.equal((await request('/api/ai-connection',payload,owner,{origin:'https://other.example'})).status,403);
  assert.equal((await request('/api/ai-connection',{...payload,endpoint:'http://model.example'})).status,400);
  const saved=await request('/api/ai-connection',payload);
  assert.equal(saved.status,200);assert.equal(saved.body.endpoint,'https://model.example/v1');assert.equal(saved.body.hasKey,true);
  assert.ok(!JSON.stringify([state,record,saved.body,(await request('/api/ai-connection')).body]).includes(apiKey));
  assert.equal((await request('/api/state')).body.model,true);
  assert.equal((await request('/api/ai-connection',payload)).status,409);
  const edit={...payload,keyMode:'keep',revision:saved.body.revision};
  assert.equal((await request('/api/ai-connection',{...edit,endpoint:'https://other.example/v1'})).status,400);
  const fetch=t.mock.method(globalThis,'fetch',async(url,init)=>{
    assert.equal(url,'https://model.example/v1/chat/completions');assert.equal(init.redirect,'manual');
    assert.equal(init.headers.Authorization,'Bearer '+apiKey);
    const body=JSON.parse(init.body);assert.equal(body.model,'internal-model');
    const input=body.messages.at(-1).content;
    if(input.includes('"workspace"')){
      assert.match(input,/CRM document pipeline/);assert.match(input,/"balance":168/);
      assert.doesNotMatch(input,/inference\.enc|AI_CONFIG_SEAL|owner@demo/);
    }
    const text=input.includes('"passages"')?'[{"caseId":"uc1","step":"Source Inventory","field":"notes","after":"Source available","sourceIndex":0}]':'OK';
    return Response.json({choices:[{message:{content:text}}]});
  });
  assert.equal((await request('/api/ai-connection',{operation:'test'})).status,200);
  const originalState=structuredClone(state);
  assert.deepEqual((await request('/api/chat',{question:'Summarize CRM delivery.'},viewer)).body,{mode:'Connected model',text:'OK'});
  assert.deepEqual(state,originalState);
  const review=await request('/api/review',{text:'CRM document pipeline source inventory is available.'});
  assert.equal(review.body.mode,'Connected model');assert.equal(review.body.items[0].caseId,'uc1');
  fetch.mock.mockImplementation(async()=>new Response('',{status:401}));
  assert.match((await request('/api/ai-connection',{operation:'test'})).body.error,/401/);
  assert.equal((await request('/api/ai-connection',{...edit,keyMode:'none'})).body.hasKey,false);
});

