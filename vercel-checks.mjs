import test from 'node:test';
import assert from 'node:assert/strict';
import {handleVercel,redisStorage} from './vercel-api.mjs';

const env={
  COE_WORKSPACE_PASSWORD:'test-password',
  UPSTASH_REDIS_REST_URL:'https://redis.example',
  UPSTASH_REDIS_REST_TOKEN:'test-token'
};
const headers={Authorization:'Basic '+Buffer.from('owner:test-password').toString('base64')};
test('Vercel gateway requires credentials and leaves an unconfigured deployment closed',async t=>{
  const url='https://workspace.example/api?operation=state';
  assert.equal((await handleVercel(new Request(url),{})).status,503);
  const denied=await handleVercel(new Request(url),env);
  assert.equal(denied.status,401);
  assert.match(denied.headers.get('www-authenticate'),/^Basic /);
  assert.equal((await handleVercel(new Request(url,{method:'POST',headers}),env)).status,403);
  assert.equal((await handleVercel(new Request('https://workspace.example/api/sign-in',{headers}),env)).status,303);
  let stored=null;
  t.mock.method(globalThis,'fetch',async(url,init)=>{
    assert.equal(init.headers.Authorization,'Bearer test-token');
    const [cmd,...args]=JSON.parse(init.body);
    if(cmd==='EVAL')stored=args.at(-1);
    return Response.json({result:cmd==='GET'?stored:1});
  });
  const fresh=await handleVercel(new Request(url,{headers}),env);
  assert.equal(fresh.status,200);
  assert.equal((await fresh.json()).role,'Manager');
});
test('Redis writes compare revisions and isolate state from inference settings',async()=>{
  const stored=new Map();
  const transport=async(url,init)=>{
    const [cmd,...args]=JSON.parse(init.body);
    if(cmd==='GET')return Response.json({result:stored.get(args[0])??null});
    assert.equal(cmd,'EVAL');
    const [script,count,key,expected,field,initial,value]=args;
    assert.equal(count,'1');assert.match(script,/redis.call\('SET'/);
    const old=stored.get(key);
    if(String(old?JSON.parse(old)[field]:initial)!==expected)return Response.json({result:0});
    stored.set(key,value);return Response.json({result:1});
  };
  const a=redisStorage(env,transport),b=redisStorage({...env,VERCEL_ENV:'preview'},transport);
  assert.equal(await a.put({version:1},0),true);
  assert.equal(await a.put({version:2},0),false);
  assert.deepEqual(await a.get(),{version:1});
  assert.equal(await b.get(),null);
  assert.equal(await a.putAI({revision:'r1'},''),true);
  assert.equal(await a.putAI({revision:'r2'},''),false);
  assert.deepEqual(await a.getAI(),{revision:'r1'});
});

