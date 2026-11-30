import {app,$,esc,btn,chip,icon,date,format,go,close,modal,action,call,update} from './ui.mjs';
import {phases} from './model.mjs';
import {overviewData,executiveSources,briefKey} from './overview-data.mjs';

let mode='current',stage='',expanded=false,generating=false,error='',personalBrief=null;
const current=()=>overviewData(app.s);
const link=(label,act,arg='',style='')=>'<button class="ox-link '+style+'" data-act="'+esc(act)+'" data-arg="'+esc(arg)+'">'+esc(label)+icon('arrow')+'</button>';
const sourceButton=(label,key)=>'<button class="ox-source" data-act="ov-source" data-arg="'+esc(key)+'">'+icon('link')+esc(label)+'</button>';
const buckets=[['qualification','Qualification','#9ac8dc'],['negotiation','Negotiation','#e6b878'],['delivery','In delivery','#62dac0'],['commissioned','Commissioned','#c4de85'],['other','Deferred / declined','#aab4b9']];
function distribution(v){
  let pos=0;
  const count=v.cases.length,segments=[];
  const shown=buckets.filter(([k])=>v.counts[k]>0);
  for(const [key,,color] of shown){const end=pos+360*v.counts[key]/count;segments.push(color+' '+pos+'deg '+Math.max(pos,end-(shown.length>1?1.8:0))+'deg','#164c47 '+Math.max(pos,end-(shown.length>1?1.8:0))+'deg '+end+'deg');pos=end}
  return '<aside class="ox-distribution"><h3>Registry composition</h3><div class="ox-distbody"><div aria-hidden="true" class="ox-ring" style="--ring:'+(segments.length?'conic-gradient('+segments.join(',')+')':'#31605c')+'"><span><b>'+count+'</b><small>use cases</small></span></div><div class="ox-legend">'+(shown.length?shown:buckets.slice(0,3)).map(([k,l,col])=>'<button data-act="ov-bucket" data-arg="'+k+'" aria-label="'+esc(l+', '+v.counts[k]+' use cases')+'"><i style="background:'+col+'"></i><span>'+l+'</span><b>'+v.counts[k]+'</b></button>').join('')+'</div></div></aside>';
}
function localBrief(v){
  const n=v.active.length,top=v.decisions[0],risk=v.risks.length,t=v.effort;
  return {headline:n?'Delivery at a glance':'Demand at a glance',lines:[
    {text:n+' onboarded use '+(n===1?'case is':'cases are')+' in delivery'+(n?', with '+risk+' flagged as at risk or blocked':'')+'.',source:'registry'},
    top?{text:top.title+(top.context?' · '+top.context:'')+'.',source:top.source}:{text:'The registry has no open decision matching the overview criteria.',source:'registry'},
    {text:format(t.balance)+' person-days remain in the approved budget, with '+format(t.planned)+' person-days allocated to planned work.',source:'effort'}]};
}
function mast(v){
  const sources=executiveSources(v),saved=personalBrief||app.s.executiveBrief;
  const isFresh=saved?.key===briefKey(sources);
  const brief=isFresh?saved:localBrief(v);
  const generate=app.model?'<button class="ox-refresh" data-act="ov-generate" '+(generating?'disabled':'')+'>'+icon('spark')+esc(generating?'Writing brief…':isFresh?'Refresh brief':'Generate AI brief')+'</button>':'';
  const cited=[...new Set(brief.lines.map(l=>l.source))];
  return '<section class="ox-mast"><div class="ox-copy"><div class="ox-brief-label">'+icon(isFresh?'spark':'report')+(isFresh?'AI executive brief':'Executive brief')+'</div><h2>'+esc(brief.headline)+'</h2><div class="ox-brief-lines">'+brief.lines.map(l=>'<p>'+esc(l.text)+' <button class="ox-footnote" data-act="ov-source" data-arg="'+esc(l.source)+'" aria-label="View supporting record '+(cited.indexOf(l.source)+1)+'">'+(cited.indexOf(l.source)+1)+'</button></p>').join('')+'</div><div class="ox-mastfoot">'+generate+'<span>'+esc(isFresh?'Generated '+date(saved.at):saved?'Records changed · current record summary':'From workspace records')+'</span></div>'+(error?'<p role="alert" class="ox-error">'+esc(error)+'</p>':'')+'</div>'+distribution(v)+'</section>';
}
function comparison(v){
  const b=v.baseline;
  const heading=b?(v.changes.length?v.changes.length+' delivery '+(v.changes.length===1?'update':'updates')+' since SteerCo':'No delivery changes since SteerCo'):'First SteerCo comparison';
  const copy=b?('Compared with '+b.name+' for the period ending '+date(b.end)+'.'):'The comparison opens when a SteerCo report is marked Reviewed or Final.';
  return '<section class="ox-delta"><div class="ox-brief-label">'+icon('clock')+'Steering committee comparison</div><h2>'+esc(heading)+'</h2><p>'+esc(copy)+'</p><div class="ox-delta-foot">'+link(b?'Open baseline report':'Open SteerCo reports','ov-report',b?.id||'')+'<span>'+esc(v.lastReview?'Last reviewed update · '+date(v.lastReview):'No reviewed update recorded')+'</span></div></section>'+
  (b&&v.changes.length?'<section class="ox-panel ox-journal"><h2>Delivery changes</h2>'+v.changes.slice(0,expanded?Infinity:4).map(e=>'<div class="ox-entry"><time>'+date(e.at)+'</time><div><b>'+esc(e.what)+'</b>'+e.items.map(i=>'<div>'+sourceButton(i.label,i.source)+'</div>').join('')+'</div></div>').join('')+(v.changes.length>4?link(expanded?'Show fewer updates':'Show all updates','ov-expand'):'')+'</section>':'');
}
function decisionsPanel(v){
  const body=v.decisions.map(d=>'<button class="ox-decision" data-act="ov-source" data-arg="'+esc(d.source)+'"><span class="ox-index">'+icon('flag')+'</span><span><small>'+esc(d.kind)+'</small><b>'+esc(d.title)+'</b><span class="ox-context">'+esc(d.context)+'</span><em>'+icon('team')+esc(d.owner||'Owner needed')+'</em></span>'+icon('arrow')+'</button>').join('');
  return '<section class="ox-panel"><div class="ox-panelhead"><h2>Decisions needed</h2>'+icon('flag')+'</div>'+(body||'<p class="ox-empty">No open decisions in the current records.</p>')+'</section>';
}
function confidence(v){
  const list=v.active.filter(c=>!stage||c.stage===stage);
  return '<section class="ox-panel"><div class="ox-panelhead"><h2>Delivery confidence</h2><span>'+v.active.length+' in delivery</span></div><div class="ox-stages" aria-label="Filter onboarded use cases by stage">'+Object.keys(phases).map((k,i)=>'<button class="'+(stage===k?'chosen':'')+'" data-act="ov-stage" data-arg="'+k+'" aria-pressed="'+(stage===k)+'"><i class="ox-mark mark'+i+'"></i><b>'+v.active.filter(c=>c.stage===k).length+'</b><span>'+k+'</span></button>').join('')+'</div>'+
    (stage?'<div class="ox-stagefilter">'+esc(stage)+' '+link('Show all stages','ov-stage','')+'</div>':'')+'<div class="ox-confidence">'+list.map(c=>'<details><summary><span><b>'+esc(c.name)+'</b><small>'+esc(c.stage)+' · '+esc(c.owner||'Lead unassigned')+'</small></span>'+chip(c.health)+'</summary><div class="ox-casefacts"><p><strong>Next milestone</strong> '+esc(c.next||'Awaiting confirmation')+'</p><p><strong>Target</strong> '+(c.target?date(c.target):'Unscheduled')+'</p><p><strong>Stage evidence</strong> '+c.resolved+' of '+c.total+' steps resolved · '+c.evidence+' with an evidence reference</p>'+link('Open use case','case',c.id)+'</div></details>').join('')+(list.length?'':'<p class="ox-empty">No active onboarded use cases in this stage.</p>')+'</div></section>';
}
function capacity(v){
  const {budget,used,planned,balance,headroom}=v.effort;
  const scale=Math.max(used+planned,budget,1);
  return '<section class="ox-panel ox-capacity"><div class="ox-panelhead"><h2>Capacity & commitments</h2>'+icon('calendar')+'</div><div class="ox-bignumber">'+format(balance)+' <span>person-days remaining</span></div><p class="ox-detail">Approved effort · '+format(budget)+' person-days</p><div class="ox-bar" aria-hidden="true"><i style="width:'+100*used/scale+'%"></i><i style="width:'+100*planned/scale+'%"></i></div><div class="ox-effortnumbers">'+[['Consumed',used],['Planned',planned],[headroom<0?'Overcommitted':'Unallocated',Math.abs(headroom)]].map(([l,n],i)=>'<div><small><i class="ox-swatch sw'+i+'"></i>'+l+'</small><b>'+format(n)+'</b></div>').join('')+'</div>'+'<div class="actions">'+link('Open effort ledger','nav','team')+(app.role==='Manager'?link('Replan allocations','plan-week'):'')+'</div></section>';
}
function reusePanel(v){
  const p=v.reuse;
  return '<section class="ox-panel ox-reuse"><div class="ox-panelhead"><h2>Reuse opportunity</h2>'+icon('layers')+'</div>'+(p?'<div class="ox-productstate">'+esc(p.state)+' data product</div><h3>'+esc(p.title)+'</h3><div class="ox-consumers">'+p.caseIds.map(k=>sourceButton(v.cases.find(c=>c.id===k).name,'case/'+k)).join('')+'</div><details class="ox-contract"><summary>Proposed consumer contract</summary><p>'+esc(p.contract||'To confirm')+'</p><p><strong>Record grain</strong> '+esc(p.grain||'To confirm')+'</p><p><strong>Validation action</strong> '+esc(p.action||'To confirm')+'</p></details>':'<p class="ox-empty">Analyze the registry to identify shared data needs across use cases.</p>')+link('Explore data products','nav','products')+'</section>';
}
export function executiveOverview(){
  const v=current();
  $('#main').innerHTML='<div class="ox"><header class="ox-head"><div><div class="ox-kicker">Aramco COE · Corporate Lakehouse</div><h1>Executive Overview</h1></div>'+link('SteerCo reports','nav','report')+'</header><div class="ox-toolbar"><div class="ox-switch" aria-label="Overview period">'+[['current','Current position'],['since','Since last SteerCo']].map(([k,l])=>'<button data-act="ov-mode" data-arg="'+k+'" aria-pressed="'+(mode===k)+'">'+l+'</button>').join('')+'</div><span>'+icon('calendar')+' Records as of '+date(v.asOf)+'</span></div>'+
  (mode==='current'?mast(v):comparison(v))+'<div class="ox-grid">'+decisionsPanel(v)+confidence(v)+capacity(v)+reusePanel(v)+'</div></div>';
}
action('ov-mode',v=>{mode=v==='since'?'since':'current';expanded=false;app.render()});
action('ov-expand',()=>{expanded=!expanded;app.render()});
action('ov-stage',v=>{stage=v&&Object.hasOwn(phases,v)&&stage!==v?v:'';app.render()});
action('ov-report',id=>{app.reportId=id;go('report')});
action('ov-bucket',key=>{
  const v=current(),tests={qualification:c=>!c.commissioned&&c.status==='Qualification',negotiation:c=>!c.commissioned&&c.status==='Negotiation',delivery:c=>!c.commissioned&&c.status==='Onboarded',commissioned:c=>c.commissioned,other:c=>!c.commissioned&&['Deferred','Declined'].includes(c.status)};
  const rows=v.cases.filter(tests[key]||(()=>false));
  modal(buckets.find(x=>x[0]===key)?.[1]||'Registry',rows.map(c=>'<div class="line spread"><b>'+esc(c.name)+'</b>'+link('Open use case','ov-source','case/'+c.id)+'</div>').join('')||'<p>No cases recorded.</p>');
});
action('ov-source',key=>{
  if($('#modal')?.open)close();
  if(key==='effort')return go('team');
  if(key==='registry')return go('registry');
  if(key==='reuse')return go('products');
  const [type,id]=key.split('/');
  if(type==='case'&&app.s.cases.some(c=>c.id===id))return go('case',id);
  const b=type==='dependency'&&app.s.blockers.find(b=>b.id===id);
  if(b){const resource=app.s.resources.find(r=>r.id===b.owner)?.name||b.owner;
    modal(b.name,'<div class="ox-record">'+chip(b.status)+'<p><strong>Accountable owner</strong> '+esc(resource||'To assign')+'</p><p><strong>Next action</strong> '+esc(b.next||'Awaiting confirmation')+'</p><p><strong>Evidence</strong> '+esc(b.evidence||'No reference recorded')+'</p>'+b.cases.map(k=>{const c=app.s.cases.find(x=>x.id===k);return c?sourceButton(c.name,'case/'+k):''}).join('')+(['Manager','Engineer'].includes(app.role)?'<div class="actions">'+btn('Edit dependency','blocker',id,'primary')+'</div>':'')+'</div>');return}
  modal('Historical record','<p>This record is no longer in the active workspace. Its recorded change is available in the change history.</p>'+link('Open history','ov-history'));
});
action('ov-history',()=>{close();go('settings')});
action('ov-generate',async()=>{
  if(generating)return;generating=true;error='';app.render();
  try{
    const result=await call('/api/executive-brief',{});
    if(result.key!==briefKey(executiveSources(current())))throw Error('The records changed during generation. Generate the brief again.');
    if(app.role==='Manager'){await update('Executive brief refreshed',s=>{s.executiveBrief=result});personalBrief=null}
    else personalBrief=result;
  }catch(e){error=e.message}finally{generating=false;if(app.route==='overview')app.render()}
});
