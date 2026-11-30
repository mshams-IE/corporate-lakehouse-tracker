import {phases,totals} from './model.mjs';

const readableValue=v=>typeof v==='string'&&v.trim()?v.trim():'';
const ord=(a,b)=>String(b||'').localeCompare(String(a||''));
function reportCutoff(r){
  const end=Date.parse(r.end+'T23:59:59.999Z'),creation=Date.parse(r.created);
  if(!Number.isFinite(end))return null;
  return new Date(Number.isFinite(creation)?Math.min(creation,end):end).toISOString();
}
export function latestSteerCo(s){
  return s.reports.filter(r=>['Final','Reviewed'].includes(r.status)&&reportCutoff(r))
    .slice().sort((a,b)=>ord(reportCutoff(a),reportCutoff(b)))[0]||null;
}
function deliveryEvent(s,event){
  const changes=event.changes||[],items=[];
  const scalar=v=>typeof v==='string'?v:'';
  const resolve=(arr,k,d)=>arr.find(x=>x.id===k)?.name||d?.after?.name||d?.before?.name||'Archived record';
  for(const d of changes){
    const [group,key,field,sub,leaf]=d.path.split('/');
    if(group==='cases'){
      const name=resolve(s.cases,key,d),source='case/'+key;
      if(!field||['stage','status','health','owner','target','commission','next'].includes(field)){
        let text;
        if(!field)text=name+(d.after?' entered the registry':' was removed from the registry');
        else if(field==='stage'||field==='status'||field==='health')text=name+' · '+scalar(d.before)+' → '+scalar(d.after);
        else if(field==='target')text=name+' · Target '+(scalar(d.after)||'removed');
        else if(field==='owner')text=name+' · Delivery lead '+(s.resources.find(r=>r.id===d.after)?.name||'unassigned');
        else if(field==='next')text=name+' · Next action '+(scalar(d.after)||'cleared');
        else text=name+' · Commissioning record updated';
        items.push({label:text,source});continue;
      }
      if(field==='steps'&&['state','tasks','notes','evidence','owner','due'].includes(leaf)){
        items.push({label:name+' · '+sub+(leaf==='state'?' moved to '+scalar(d.after):' updated'),source});
      }else if(field==='architecture'&&sub==='status'){
        items.push({label:name+' · Architecture '+scalar(d.after),source});
      }
    }else if(group==='blockers'&&(!field||['status','owner','next','cases'].includes(field))){
      const name=resolve(s.blockers,key,d);
      items.push({label:name+' · '+(field==='status'?(scalar(d.before)+' → '+scalar(d.after)):!field?(d.after?'Dependency recorded':'Dependency removed'):field==='owner'?'Owner updated':'Dependency updated'),source:'dependency/'+key});
    }else if(group==='entries'||group==='budget'||group==='resources'){
      items.push({label:event.what,source:'effort'});
    }else if(group==='productList')items.push({label:event.what,source:'reuse'});
  }
  const distinct=items.filter((v,i)=>items.findIndex(x=>x.label===v.label&&x.source===v.source)===i);
  return distinct.length?{id:event.id,at:event.at,what:event.what,items:distinct}:null;
}
export function overviewData(s){
  const actual=totals(s);
  const resource=id=>s.resources.find(r=>r.id===id)?.name||readableValue(id);
  const cases=s.cases.map(c=>{
    const stageSteps=c.steps.filter(t=>(phases[c.stage]||[]).includes(t.title));
    return {id:c.id,name:c.name,status:c.status,stage:c.stage,health:c.health,priority:c.priority,
      commissioned:!!c.commission,owner:resource(c.owner),target:c.target||'',next:c.next||'',
      resolved:stageSteps.filter(t=>['Done','Not applicable'].includes(t.state)).length,total:stageSteps.length,
      evidence:stageSteps.filter(t=>t.evidence?.trim()||t.tasks?.some(k=>k.evidence?.trim())).length};
  });
  const active=cases.filter(c=>c.status==='Onboarded'&&!c.commissioned);
  const risks=active.filter(c=>['At risk','Blocked'].includes(c.health));
  const blockers=s.blockers.filter(b=>b.status!=='Closed').map(b=>({id:b.id,name:b.name,owner:resource(b.owner),caseIds:b.cases||[],next:b.next||'',status:b.status}));
  const counts={qualification:0,negotiation:0,delivery:0,commissioned:0,other:0};
  for(const c of cases){
    if(c.commissioned)counts.commissioned++;else if(c.status==='Onboarded')counts.delivery++;
    else if(c.status==='Qualification')counts.qualification++;else if(c.status==='Negotiation')counts.negotiation++;else counts.other++;
  }
  const decisions=[],covered=new Set();
  const highValue=b=>b.caseIds.reduce((score,id)=>score+(active.some(c=>c.id===id)?4:0)+(risks.some(c=>c.id===id)?4:0),0);
  for(const b of [...blockers].sort((a,b)=>highValue(b)-highValue(a))){
    if(!b.caseIds.length)continue;
    decisions.push({title:b.owner?(b.next||'Review '+b.name):'Assign an owner for '+b.name,context:b.caseIds.map(k=>cases.find(c=>c.id===k)?.name).filter(Boolean).join(' · '),owner:b.owner,source:'dependency/'+b.id,kind:'Dependency'});
    b.caseIds.forEach(k=>covered.add(k));
  }
  for(const c of [...active].sort((a,b)=>Number(b.priority==='High')-Number(a.priority==='High'))){
    if(covered.has(c.id)||c.owner&&c.target&&!risks.includes(c))continue;
    const title=!c.owner&&!c.target?'Set a lead and target date':!c.owner?'Assign a delivery lead':!c.target?'Agree the delivery target':'Review the recovery plan';
    decisions.push({title,context:c.name,owner:c.owner,source:'case/'+c.id,kind:'Delivery commitment'});
  }
  for(const c of cases.filter(c=>c.status==='Negotiation'))decisions.push({title:'Agree scope for onboarding',context:c.name,owner:c.owner,source:'case/'+c.id,kind:'Intake decision'});
  for(const b of blockers.filter(b=>!b.caseIds.length))decisions.push({title:b.next||'Confirm '+b.name,context:b.name,owner:b.owner,source:'dependency/'+b.id,kind:'Programme dependency'});
  const baseline=latestSteerCo(s),cutoff=baseline?reportCutoff(baseline):null;
  const logs=s.audit.map(e=>deliveryEvent(s,e)).filter(Boolean).sort((a,b)=>ord(a.at,b.at));
  const changes=cutoff?logs.filter(e=>Date.parse(e.at)>Date.parse(cutoff)):[];
  const lastReview=[...s.meetings.flatMap(m=>(m.items||[]).filter(i=>i.decision==='Applied').map(i=>i.appliedAt)),...s.audit.filter(e=>e.changes?.some(d=>/^cases\/[^/]+\/architecture\/status$/.test(d.path)&&d.after==='Approved')).map(e=>e.at),cutoff].filter(Boolean).sort(ord)[0]||'';
  const proposed=s.advisory?.products?.rows||[];
  const shortlisted=s.productList||[];
  const product=[...shortlisted.map(p=>({...p,state:'Shortlisted'})),...proposed.map(p=>({...p,state:'Proposed'}))].find(p=>new Set(p.caseIds.filter(k=>cases.some(c=>c.id===k))).size>=2);
  const reuse=product?{title:product.title,state:product.state,caseIds:product.caseIds.filter(k=>cases.some(c=>c.id===k)),action:product.action,grain:product.grain,contract:product.contract}:null;
  const asOf=[s.asOf,logs[0]?.at,s.advisory?.products?.at,cutoff].filter(Boolean).sort(ord)[0];
  return {cases,counts,active,risks,blockers,decisions:decisions.slice(0,3),effort:{budget:s.budget,...actual},reuse,
    baseline:baseline?{id:baseline.id,name:baseline.name,cutoff,end:baseline.end,status:baseline.status}:null,
    changes,asOf,lastReview};
}
export function executiveSources(v){
  const sources=[{key:'registry',label:'Use Case Registry',data:{total:v.cases.length,...v.counts,atRiskOrBlocked:v.risks.length}},
    {key:'effort',label:'Effort ledger',data:{unit:'person-days',...v.effort}}];
  for(const row of v.decisions)sources.push({key:row.source,label:row.kind==='Dependency'||row.kind==='Programme dependency'?v.blockers.find(b=>'dependency/'+b.id===row.source)?.name||row.title:row.context,data:{decision:row.title,subject:row.context,owner:row.owner||'Unassigned'}});
  if(v.reuse)sources.push({key:'reuse',label:'Reusable data product',data:{title:v.reuse.title,status:v.reuse.state,consumers:v.reuse.caseIds.map(k=>v.cases.find(c=>c.id===k)?.name)}});
  return sources;
}
export function briefKey(sources){
  // A freshness marker for the briefing inputs. This is not an authentication token.
  let hash=2166136261;for(const ch of JSON.stringify(sources))hash=Math.imul(hash^ch.charCodeAt(0),16777619);
  return (hash>>>0).toString(36);
}

