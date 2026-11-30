import {app,$,head,btn,esc,chip,icon,date,empty,action,call,update,form,field as f,modal,close,toast} from './ui.mjs';
import {simulate} from './replan.mjs';

const screens={
  analysis:{label:'Delivery analysis',button:'Analyze use cases',description:'Find delivery risks, dependencies and decisions across the registry.',empty:'Analyze your registry to see which use cases need attention and why.'},
  optimize:{label:'Delivery optimization',button:'Optimize delivery',description:'Review sequencing and capacity recommendations against the current delivery plan.',empty:'Generate recommendations from use-case priorities, blockers, resource capacity and planned person-days.'},
  products:{label:'Reusable Data Products',button:'Find reusable products',description:'Identify datasets and contracts that can serve multiple use cases.',empty:'Find shared data needs across registered use cases. Each recommendation links to its consumers and proposes a data contract.'}
};
const temporary={},pending=new Set(),errors={};
let intelMode='analysis';
const currentKind=()=>app.route==='products'?'products':intelMode;
const report=k=>temporary[k]||app.s.advisory?.[k];
const manager=()=>app.role==='Manager';
function renderIfVisible(){if(['intelligence','products'].includes(app.route))app.render()}
function links(ids){return '<div class="aiprompts casechips">'+ids.map(k=>{const c=app.s.cases.find(x=>x.id===k);return c?btn(c.name,'case',c.id,'sm','portfolio'):''}).join('')+'</div>'}
function field(label,value){return '<div><small>'+esc(label)+'</small><p>'+esc(value)+'</p></div>'}
function dataCard(row,saved=false){
 const chosen=(app.s.productList||[]).some(x=>x.id===row.id||x.title.toLowerCase()===row.title.toLowerCase());
 return '<article class="card pad insightcard"><div class="sectionhead"><h3>'+esc(row.title)+'</h3>'+chip(saved?'Shortlisted':'Proposed')+'</div><p>'+esc(row.evidence)+'</p>'+links(row.caseIds)+'<div class="contractfacts">'+field('Record grain',row.grain)+field('Source inputs',row.sources)+field('Proposed contract',row.contract)+'</div>'+field('Validation action',row.action)+(manager()?'<div class="actions">'+(saved?btn('Edit data product','edit-product',row.id,'sm','edit'):chosen?chip('Shortlisted'):btn('Shortlist product','shortlist',row.id,'sm','plus'))+'</div>':'')+'</article>';
}
function finding(row,kind){
 return '<article class="card pad insightcard"><h3>'+esc(row.title)+'</h3>'+field('Evidence',row.evidence)+field('Recommended action',row.action)+links(row.caseIds)+(manager()?'<div class="actions">'+btn('Set next action','use-finding',row.id,'sm','edit')+(kind==='optimize'&&row.plan?btn('Preview allocation changes','preview-move',row.id,'sm','calendar'):'')+'</div>':'')+'</article>';
}
function show(kind){
 const spec=screens[kind],run=report(kind),busy=pending.has(kind);
 const launch=app.model?(busy?'<button class="btn primary" disabled>Analyzing…</button>':btn(spec.button,'run-ai',kind,'primary','spark')):manager()?btn('Configure AI connection','nav','ai-connection','primary','settings'):'';
 const tabs=kind==='products'?'':'<div class="tabs">'+['analysis','optimize'].map(k=>'<button data-act="intel-tab" data-arg="'+k+'" class="'+(k===kind?'sel':'')+'">'+screens[k].label+'</button>').join('')+'</div>';
 const shortlist=kind==='products'&&(app.s.productList||[]).length?'<div class="sectionhead"><h2>Shortlisted products</h2></div><div class="insightgrid">'+app.s.productList.map(x=>dataCard(x,true)).join('')+'</div>':'';
 const reportBody=run?'<div class="sectionhead"><div><h2>'+(kind==='products'?'Product recommendations':'Recommendations')+'</h2><small>'+esc(run.model)+' · '+date(run.at)+' · Registry revision '+esc(run.sourceVersion)+'</small></div>'+(kind==='optimize'&&manager()&&run.rows.length?btn('Review priority order','ai-sequence','','sm'):'')+'</div>'+(run.rows.length?'<div class="insightgrid">'+run.rows.map(r=>kind==='products'?dataCard(r):finding(r,kind)).join('')+'</div>':empty(kind==='products'?'No shared product opportunity was identified in this analysis. Add source and consumer details to the use cases.':'No recommendations were identified for these records.')):'<section class="card pad blankinsight">'+icon(kind==='products'?'layers':'spark')+'<h2>'+(kind==='products'?'Discover shared data needs':'Review delivery decisions')+'</h2><p>'+esc(spec.empty)+'</p></section>';
 $('#main').innerHTML=head(spec.label,spec.description,launch,'Corporate Lakehouse')+tabs+
 (!app.model?'<p class="quote">Connect an inference model in Workspace settings to run this analysis.</p>':'')+
 (busy?'<p class="quote" role="status">The configured model is analyzing the registry…</p>':'')+
 (errors[kind]?'<p class="formerror" role="alert">'+esc(errors[kind])+'</p>':'')+reportBody+shortlist;
}
export const intelView=()=>show(intelMode);
export const productsView=()=>show('products');
action('intel-tab',k=>{if(k==='analysis'||k==='optimize'){intelMode=k;app.render()}});
function openIntelligence(mode){if($('#modal')?.open)close();intelMode=mode;location.hash='intelligence';if(app.route==='intelligence')app.render()}
action('open-optimization',()=>openIntelligence('optimize'));
action('open-analysis',()=>openIntelligence('analysis'));
action('run-ai',async kind=>{
 if(!Object.hasOwn(screens,kind)||pending.has(kind))return;
 pending.add(kind);errors[kind]='';renderIfVisible();
 try{
   const result=await call('/api/advisory',{kind});
   if(manager()){
     await update(screens[kind].label+' generated',s=>{
       if(s.version!==result.sourceVersion)throw Error('The registry changed during analysis. Run it again for the latest records.');
       s.advisory={...s.advisory,[kind]:result};
     });
   }else temporary[kind]=result;
 }catch(e){errors[kind]=e.message}finally{pending.delete(kind);renderIfVisible()}
});
const byId=(kind,id)=>report(kind)?.rows.find(x=>x.id===id);
action('shortlist',key=>update('Reusable data product shortlisted',s=>{
 if(!manager())throw Error('Manager access is required.');
 const row=byId('products',key);if(!row)throw Error('Refresh the recommendations.');
 s.productList||=[];if(s.productList.some(x=>x.id===row.id||x.title.toLowerCase()===row.title.toLowerCase()))throw Error('This product is already shortlisted.');
 s.productList.push(structuredClone(row));
}));
action('edit-product',key=>{
 const row=app.s.productList.find(x=>x.id===key);
 form('Edit reusable data product',[
 f('title','Product name',row.title,'text',{required:true,full:true}),
 f('caseIds','Consumer use cases',row.caseIds,'multi',{options:app.s.cases.map(c=>[c.id,c.name]),full:true}),
 ...[['evidence','Reuse rationale'],['grain','Record grain'],['sources','Source inputs'],['contract','Consumer contract'],['action','Next validation action']].map(([k,l])=>f(k,l,row[k],'area',{required:true}))
 ],d=>update('Data product revised',s=>{if(d.caseIds.length<2)throw Error('Choose at least two consumer use cases.');Object.assign(s.productList.find(x=>x.id===key),d)}),{wide:true});
});
action('use-finding',key=>{
 const row=byId(currentKind(),key);if(!row)return;
 form('Set next action',[f('caseId','Use case',row.caseIds[0],'select',{options:row.caseIds.map(k=>[k,app.s.cases.find(c=>c.id===k)?.name||k])}),f('next','Proposed next action',row.action,'area',{required:true})],
 d=>update('Next action updated from AI recommendation',s=>{s.cases.find(c=>c.id===d.caseId).next=d.next}),{label:'Apply next action'});
});
action('ai-sequence',()=>{
 const ids=[...new Set((report('optimize')?.rows||[]).flatMap(r=>r.caseIds))];
 const active=app.s.cases.filter(c=>!c.commission&&!['Declined','Deferred'].includes(c.status));
 const ordered=[...ids.map(k=>active.find(c=>c.id===k)).filter(Boolean),...active.filter(c=>!ids.includes(c.id))];
 if(!ordered.length){toast('No active use cases to sequence.');return}
 const version=app.s.version;
 modal('Review priority order','<p>Use cases appear in the order suggested by the optimization findings. Other active cases follow in their current order.</p><ol>'+ordered.map(c=>'<li>'+esc(c.name)+'</li>').join('')+'</ol><div class="actions end">'+btn('Apply order','confirm-ai-order','','primary')+'</div>');
 action('confirm-ai-order',async()=>{await update('AI priority order applied',s=>{if(s.version!==version)throw Error('The registry changed. Review the order again.');const ranks=new Map(ordered.map((c,i)=>[c.id,i+1]));for(const c of s.cases)c.rank=ranks.get(c.id)||null;s.cases.sort((a,b)=>(a.rank??Infinity)-(b.rank??Infinity))});close()});
});
action('preview-move',key=>{
 const proposed=byId('optimize',key)?.plan;if(!proposed)return;
 const plan=simulate(app.s,proposed.entryId,proposed.week),version=app.s.version;
 modal('Review allocation changes','<p>'+esc(plan.person)+' · '+esc(plan.capacity)+' person-days available per week</p><ul>'+plan.moves.map(m=>'<li>'+esc(app.s.cases.find(c=>c.id===m.caseId)?.name||'Programme')+' · '+esc(m.days)+'d · '+date(m.from)+' to '+date(m.to)+'</li>').join('')+'</ul><div class="actions end">'+btn('Apply allocation changes','confirm-ai-move','','primary')+'</div>');
 action('confirm-ai-move',async()=>{await update('AI allocation changes applied',s=>{if(s.version!==version)throw Error('Review the current allocations again.');for(const m of plan.moves)s.entries.find(e=>e.id===m.id).week=m.to});close()});
});
