export const phases={
  Discover:['Business Context','Source Inventory','SLAs & Freshness','Constraints & Risks'],
  Design:['Architecture Diagram','Ingestion Pattern','Storage Layers','Data Model','Data Contracts'],
  Develop:['Ingestion Jobs','Transformations','Data Quality Tests','Orchestration','Error Handling','Performance & Cost','Docs & Code Review'],
  Deploy:['CI/CD Pipeline','Secrets & Access','Backfill & Cutover','Monitoring & Alerts','Runbook & On-call','Cost & SLA Review']
};
export const checklist=Object.values(phases).flat();
export const stepPrompts=[
  'Business outcome, sponsor, consumers and success measure','Systems, owners, volume, velocity and access references','Freshness, latency, RPO and RTO','Capacity, classification, skills and dependencies',
  'Design decisions and corporate reference revision','Batch, incremental, CDC or streaming','Layers, table formats, partitioning and retention','Grain, keys and change history','Schema, ownership, SLA and change policy',
  'Connector, watermark, replay and idempotency','Business logic and source-to-target mapping','Nulls, uniqueness, reconciliation, freshness and volumes','Schedules, dependencies, retries and backfills','Quarantine, error routes and recovery','Sizing, tuning and resource budget','Review record, documentation and lineage',
  'Release, tests and promotion evidence','Identity, entitlement and secret references','Backfill, reconciliation and rollback','Alerts, thresholds and response owners','Support route, escalation and operational acceptance','Observed SLA, costs and review date'
];
export const stepStates=['Not started','In progress','In review','Blocked','Done','Not applicable'];
export const statuses=['Qualification','Negotiation','Onboarded','Deferred','Declined'];
export const id=()=>crypto.randomUUID();
export function newStep(i){return {title:checklist[i],state:'Not started',owner:'',due:'',notes:'',evidence:'',tasks:[]}}
export function newCase(name,summary=''){
  return {id:id(),name,summary,stage:'Discover',status:'Qualification',priority:'Medium',health:'On track',sponsor:'',owner:'',target:'',dateType:'Target',requested:'',offered:'',agreed:'',conditions:'',next:'',baseline:null,steps:checklist.map((_,i)=>newStep(i)),architecture:null,revisions:[],commission:null,illustrative:false}
}
export const reference=[
  ['source','Sources',['SAP','CRM','E-Standards','Co-Planner','SharePoint','Corporate PI','Streaming source']],
  ['ingest','Ingestion',['Cloudera DataFlow · NiFi','Kafka','Flink','Cloudera AI embeddings']],
  ['store','Storage & compute',['Iceberg on Ozone','Iceberg on S3','Context Search','OpenSearch','Impala','Spark']],
  ['access','Governance & access',['Ranger','Atlas','Iceberg MCP','Search MCP','Metadata MCP']],
  ['serve','Consumers',['BI & Analytics','Cloudera AI','Arthur','Engineering Agent','Finance Agent','Planner Agent']]
];
export function seed(){
  const cases=[
    newCase('CRM document pipeline','Make CRM documents available to lakehouse consumers.'),
    newCase('Semantic search & MCP','Deliver governed business access to semantic search.'),
    newCase('Standards document ingestion','Ingest engineering standards into the development environment.'),
    newCase('Global Optimizer','Qualify the source data and business outcome for Global Optimizer.'),
    newCase('MetaBrain data sources','Agree the datasets and handover requirements for the MetaBrain team.'),
    newCase('Automated business engagement','Define the business engagement use case and its consumers.')
  ];
  // Registry statuses are editable demonstration assumptions.
  cases.forEach((c,i)=>{c.id='uc'+(i+1);c.illustrative=true;c.status=i<3?'Onboarded':i===4?'Negotiation':'Qualification';c.stage=['Design','Deploy','Develop','Discover','Discover','Discover'][i];c.priority=i<2?'High':'Medium'});
  cases[0].steps[0].state='In progress';cases[0].steps[1].state='In progress';cases[0].steps[1].notes='CRM documents. SAP BW access is requested. Extraction interface to confirm.';cases[0].steps[4].state='In progress';cases[0].health='At risk';cases[0].next='Reconcile reported ingestion activity with the Build milestone.';
  cases[2].steps[9].state='In review';cases[4].requested='Make the required data available to the MetaBrain team.';
  return {version:1,asOf:'2026-11-29',budget:260,resources:[{id:'ah',name:'Ahmed Hassan',team:'Data Engineering',role:'Engineer',capacity:5},{id:'db',name:'Daniyal Bashir',team:'Data Engineering',role:'Engineer',capacity:5}],entries:[{id:'opening1',resource:'ah',caseId:'',step:'',week:'2026-11-29',kind:'Actual',days:48,note:'Opening balance through reporting date',opening:true},{id:'opening2',resource:'db',caseId:'',step:'',week:'2026-11-29',kind:'Actual',days:44,note:'Opening balance through reporting date',opening:true}],cases,blockers:[{id:'b1',name:'SAP BW access for CRM',owner:'',cases:['uc1'],step:'Source Inventory',status:'Open',evidence:'28 Nov SteerCo update',next:'Confirm source access for the delivery team.'},{id:'b2',name:'iPlant source access',owner:'',cases:[],step:'Source Inventory',status:'Open',evidence:'28 Nov SteerCo update',next:'Confirm access with the iPlant source team.'}],meetings:[],reports:[],audit:[],members:[],blueprint:{version:'1.0',name:'Corporate Lakehouse reference',notes:'Reference guidance supplied by the COE. Confirm deployed components per use case.',groups:reference.map(([id,name,items])=>({id,name,items:[...items]}))}}
}
export function totals(s){const sum=k=>s.entries.filter(e=>e.kind===k).reduce((v,e)=>v+Number(e.days),0);const used=sum('Actual'),planned=sum('Planned');return {used,planned,balance:s.budget-used,headroom:s.budget-used-planned}}
export function priorityScore(c,blockers){return (c.priority==='High'?6:c.priority==='Medium'?3:1)+(c.health==='Blocked'?4:c.health==='At risk'?2:0)+blockers.filter(b=>b.status==='Open'&&b.cases.includes(c.id)).reduce((n,b)=>n+b.cases.length,0)}
export function sourceLines(input){
  const out=[];let time='';
  for(const raw of input.split(/\r?\n/)){const v=raw.trim();if(!v||v==='WEBVTT'||/^\d+$/.test(v))continue;if(v.includes('-->')){time=v.split('-->')[0].trim();continue}for(const sentence of v.split(/(?<=[.!?])\s+(?=[A-Z])/))if(sentence.trim())out.push({text:sentence.trim(),time})}
  return out;
}
const clues=[['Source Inventory',/access|metadata|source|connection/i],['Ingestion Jobs',/ingest|extract|pipeline|prototype/i],['Data Quality Tests',/reconcil|validat|test/i],['Architecture Diagram',/architect|design/i],['Business Context',/scope|sponsor|budget/i],['CI/CD Pipeline',/deploy|release/i],['Data Contracts',/contract|schema/i]];
export function ruleReview(s,input){
  return sourceLines(input).slice(0,120).map(({text,time})=>{
    const terms=text.toLowerCase().match(/[a-z0-9]+/g)||[];const find=s.cases.map(c=>[c,c.name.toLowerCase().split(/[^a-z0-9]+/).filter(t=>t.length>2&&terms.includes(t)).length]).sort((a,b)=>b[1]-a[1]);
    const c=find[0]?.[1]&&find[0][1]> (find[1]?.[1]||0)?find[0][0]:null;const step=clues.find(([,r])=>r.test(text))?.[0]||'Business Context';
    let state=/block|waiting|pending|await/i.test(text)?'Blocked':/under review|in review/i.test(text)?'In review':/start|in progress|working/i.test(text)?'In progress':/completed|finished|passed/i.test(text)?'Done':'';
    const uncertain=!c||!state||/if |assuming|aiming|prototype|sample|but |might|approved.{0,50}test|still|not |hasn.t|cannot|could|expect|plan to/i.test(text);
    return {id:id(),caseId:c?.id||'',step,field:uncertain?'notes':'state',before:(c?.steps.find(x=>x.title===step)||{})[uncertain?'notes':'state']||'',after:uncertain?text:state,quote:text,time,decision:uncertain?'Clarify':'Pending'}
  })
}

