import test from 'node:test';import assert from 'node:assert/strict';import {seed,totals,ruleReview,checklist} from './model.mjs';import {api} from './service.mjs';
test('baseline, resource reservation, lifecycle and meeting attribution',()=>{const s=seed();assert.deepEqual(totals(s),{used:92,planned:0,balance:168,headroom:168});s.entries.push({kind:'Planned',days:4});assert.equal(totals(s).headroom,164);assert.equal(checklist.length,22);const items=ruleReview(s,'WEBVTT\n00:00:01.000 --> 00:00:05.000\nCRM document pipeline ingestion started using sample documents.');assert.equal(items[0].caseId,'uc1');assert.equal(items[0].decision,'Clarify');assert.equal(items[0].time,'00:00:01.000')});
test('durable initialization, revision checks, audit and authorization',async()=>{let current;const store={get:async()=>structuredClone(current),put:async(s,v)=>{if((current?.version||0)!==v)return false;current=structuredClone(s);return true}};const user={id:'owner',email:'m@local'},other={id:'visitor',email:'v@local'};const get=()=>new Request('http://localhost/api/state');const post=body=>new Request('http://localhost/api/state',{method:'POST',body:JSON.stringify(body)});assert.equal((await api(get(),{},store,{})).status,401);const first=await (await api(get(),{},store,user)).json();assert.equal(first.role,'Manager');const s=first.state;s.budget=265;const record={version:1,state:s,description:'Revise budget'};assert.equal((await api(post(record),{},store,other)).status,403);assert.equal((await api(post(record),{},store,user)).status,200);assert.equal(current.audit[0].changes.find(v=>v.path==='budget').before,260);assert.equal((await api(post(record),{},store,user)).status,409);assert.equal(current.budget,265)});

import {simulate} from './replan.mjs';
test('priority preview moves a shared resource within weekly capacity without altering actuals or agreed dates',()=>{
 const s=seed(),owner=s.resources[0].id;
 for(const [n,w,days] of [['uc1','2026-12-07',3],['uc2','2026-11-30',4]])s.entries.push({id:n,caseId:n,kind:'Planned',resource:owner,week:w,days});
 const original=structuredClone(s),preview=simulate(s,'uc1','2026-11-30');
 assert.deepEqual(preview.moves.map(m=>[m.caseId,m.from,m.to]),[['uc1','2026-12-07','2026-11-30'],['uc2','2026-11-30','2026-12-07']]);
 assert.deepEqual(s,original);
});
