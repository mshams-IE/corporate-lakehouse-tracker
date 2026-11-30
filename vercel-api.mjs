import {createHash, timingSafeEqual} from 'node:crypto';
import {api} from './service.mjs';

const operations=new Set(['state','advisory','chat','ai-connection','review','executive-brief','steerco-slides']);
const replace=String.raw`
local current = redis.call('GET', KEYS[1])
local expected = ARGV[1]
if current then
  local record = cjson.decode(current)
  if tostring(record[ARGV[2]]) ~= expected then return 0 end
elseif expected ~= ARGV[3] then
  return 0
end
redis.call('SET', KEYS[1], ARGV[4])
return 1
`;
const digest=value=>createHash('sha256').update(value).digest();

export function redisStorage(env, transport=fetch){
  const address=new URL(env.UPSTASH_REDIS_REST_URL);
  if(address.protocol!=='https:'||address.username||address.password||address.search||address.hash)throw new Error('Invalid Redis endpoint');
  const namespace=env.COE_REDIS_NAMESPACE||'corporate-lakehouse:'+ (env.VERCEL_ENV||'production');
  const stateKey=namespace+':state', inferenceKey=namespace+':inference';
  async function command(...words){
    const response=await transport(address.href,{
      method:'POST',redirect:'error',cache:'no-store',
      headers:{Authorization:'Bearer '+env.UPSTASH_REDIS_REST_TOKEN,'Content-Type':'application/json'},
      body:JSON.stringify(words),signal:AbortSignal.timeout(3500)
    });
    if(!response.ok)throw Error('Redis request failed');
    const data=await response.json();
    if(data.error)throw Error('Redis command failed');
    return data.result;
  }
  const read=async key=>{const value=await command('GET',key);return value===null?null:JSON.parse(value)};
  const write=async (key,record,expected,field,initial)=>1===await command('EVAL',replace,'1',key,String(expected),field,initial,JSON.stringify(record));
  return {
    get:()=>read(stateKey),put:(record,version)=>write(stateKey,record,version,'version','0'),
    getAI:()=>read(inferenceKey),putAI:(record,revision)=>write(inferenceKey,record,revision,'revision','')
  };
}

export async function handleVercel(request,env=process.env){
  const response=(message,status,headers={})=>Response.json({error:message},{status,headers:{'Cache-Control':'private, no-store',...headers}});
  const {COE_WORKSPACE_PASSWORD:password,UPSTASH_REDIS_REST_URL:address,UPSTASH_REDIS_REST_TOKEN:token}=env;
  if(!password||!address||!token)return response('Vercel setup required. Configure the workspace password and Redis storage in Vercel.',503);
  const authorization=request.headers.get('authorization')||'';
  const expected='owner:'+password;
  const supplied=authorization.startsWith('Basic ')?Buffer.from(authorization.slice(6),'base64').toString('utf8'):'';
  if(!timingSafeEqual(digest(supplied),digest(expected)))return response('Sign in as owner with the configured workspace password.',401,{'WWW-Authenticate':'Basic realm="Corporate Lakehouse", charset="UTF-8"'});

  const url=new URL(request.url);
  const pathOperation=url.pathname.startsWith('/api/')?url.pathname.slice(5):null;
  const operation=pathOperation||url.searchParams.get('operation');
  if(operation==='sign-in' && request.method==='GET')return new Response(null,{status:303,headers:{Location:'/', 'Cache-Control':'private, no-store'}});
  if(!operations.has(operation))return response('Unknown workspace operation.',404);
  if(request.method==='POST'&&request.headers.get('origin')!==url.origin)return response('Invalid request origin.',403);
  url.pathname='/api/'+operation;
  url.search='';
  const forwarded=new Request(url,request);
  forwarded.headers.delete('authorization');
  try{
    const reply=await api(forwarded,env,redisStorage(env),{id:'vercel-owner',email:env.COE_OWNER_EMAIL||'Workspace owner'});
    reply.headers.set('Cache-Control','private, no-store');
    return reply;
  }catch{return response('Workspace storage could not be reached.',503)}
}
export default {fetch:request=>handleVercel(request)};

