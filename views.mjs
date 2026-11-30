import {executiveOverview} from './overview.mjs';
import {intelView,productsView} from './intelligence.mjs';
import {bindStageBoard,stageBoard} from './board.mjs';
import {assistantView,aiConnectionView} from './assistant.mjs';
import {simulate,monday} from './replan.mjs';
import {app,$,nav,head,btn,chip,esc,icon,empty,opts,date,format,resourceName,field as f,form,modal,close,toast,action,go,call,update,today} from './ui.mjs';
import {phases,statuses,newCase,priorityScore,id} from './model.mjs';
import {caseView} from './workspace.mjs';
import {reviewView,teamView,reportView,settingsView} from './management.mjs';
const main=()=>$('#main');
action('plan-week',()=>{
 const s=app.s,allocations=s.entries.filter(e=>e.kind==='Planned'&&e.caseId);
 if(!allocations.length){modal('Replan my week','<p>Start with a planned allocation for a person and use case. The effort ledger currently contains actuals only, or has no use-case allocations.</p><div class="actions end">'+btn('AI optimization','open-optimization','','','spark')+btn('Plan capacity','open-capacity','','primary')+'</div>');return}
 form('Replan my week',[
   f('entry','Allocation to bring forward',allocations[0].id,'select',{full:true,options:allocations.map(e=>[e.id,(s.cases.find(c=>c.id===e.caseId)?.name||'Programme')+' · '+resourceName(e.resource)+' · '+e.days+'d · '+date(e.week)])}),
   f('week','Proposed week',monday(today()),'date',{required:true})
 ],d=>{
   const revision=s.version,plan=simulate(s,d.entry,d.week);
   modal('Schedule impact','<p>'+esc(plan.person)+' · '+format(plan.capacity)+' available days per week. Whole allocations move to respect capacity, starting with lower-priority work. Delivery dates remain a separate manager decision.</p><div class="scroll"><table class="tbl"><thead><tr><th>Use case</th><th>Effort</th><th>Current week</th><th>Revised week</th></tr></thead><tbody>'+plan.moves.map(m=>'<tr><td>'+esc(s.cases.find(c=>c.id===m.caseId)?.name||'Programme')+'</td><td>'+format(m.days)+'</td><td>'+date(m.from)+'</td><td>'+date(m.to)+'</td></tr>').join('')+'</tbody></table></div><div class="actions end">'+btn('Cancel','close')+btn('Apply allocation changes','commit-week','','primary')+'</div>',true);
   action('commit-week',async()=>{if(app.s.version!==revision)throw Error('The plan changed. Run the scenario again.');await update('Weekly allocations rescheduled',next=>{for(const m of plan.moves)next.entries.find(e=>e.id===m.id).week=m.to});close()})
 },{label:'Preview schedule impact',wide:true})
});
action('open-capacity',()=>{close();go('team')});
export const ropts=()=>[['','Unassigned'],...app.s.resources.map(r=>[r.id,r.name])];
export function editCase(cid,draft=null){
 const c=app.s.cases.find(v=>v.id===cid)||draft||newCase('','');
 form(cid?'Edit use case':'New use case',[
 f('name','Use-case name',c.name,'text',{required:true,full:true}),f('summary','Business outcome',c.summary,'area'),f('status','Intake status',c.status,'select',{options:c.status==='Onboarded'?['Onboarded']:statuses.filter(v=>v!=='Onboarded')}),f('owner','Delivery lead',c.owner,'select',{options:ropts()}),f('sponsor','Business sponsor',c.sponsor),f('priority','Priority',c.priority,'select',{options:['High','Medium','Low']}),f('stage','Primary delivery stage',c.stage,'select',{options:Object.keys(phases)}),f('health','Delivery health',c.health,'select',{options:['On track','At risk','Blocked']}),f('target','Delivery date',c.target,'date'),f('dateType','Date type',c.dateType,'select',{options:['Target','Agreed']}),f('next','Next milestone or decision',c.next,'area')],async data=>{await update(cid?'Use case updated':'Use case created',s=>{const record=cid?s.cases.find(k=>k.id===cid):c;Object.assign(record,data);if(!cid)s.cases.unshift(record)});if(!cid)go('case',c.id)},{wide:true})}
action('edit-case',v=>editCase(v));action('case',v=>go('case',v));action('scope',v=>{app.scope=v;app.render()});
action('intake-notes',()=>form('Create a use case from notes',[
 f('notes','Workshop notes or business request','','area',{required:true})
],d=>{
 const lines=d.notes.split(/\n+/).map(v=>v.trim()).filter(Boolean);
 const read=(labels)=>{const rx=new RegExp('^(?:'+labels+')\\s*[:–-]\\s*(.+)$','i');return lines.map(v=>v.match(rx)?.[1]).find(Boolean)||''};
 const draft=newCase(read('use case|project|title|name')||lines[0].slice(0,90),read('outcome|goal|objective|request')||d.notes);
 draft.sponsor=read('sponsor|business owner');draft.requested=read('request|requested scope|scope')||draft.summary;
 draft.conditions=read('conditions|dependencies|blocker');draft.target=(read('target|target date|deadline').match(/^\d{4}-\d{2}-\d{2}$/)||[])[0]||'';
 draft.next=read('next|next action|next decision')||(!draft.sponsor?'Confirm the business sponsor and acceptance criteria.':'Confirm scope and acceptance criteria.');
 draft.steps[0].notes=d.notes;
 editCase('',draft);
},{note:'The local parser extracts labeled fields and preserves the original notes in Business Context. Review the draft before saving.',label:'Prepare editable draft'}));
action('display',v=>{app.display=v;app.render()});action('to-portfolio',v=>{app.scope=v||'All use cases';app.search='';app.stage='';go('registry')});
function table(cases){return '<div class="card scroll"><table class="tbl"><thead><tr><th>Use case</th><th>Intake status</th><th>Stage</th><th>Priority</th><th>Delivery lead</th><th>Target</th><th>Health</th></tr></thead><tbody>'+cases.map(c=>'<tr data-act="case" data-arg="'+esc(c.id)+'"><td><strong><button class="link" data-act="case" data-arg="'+esc(c.id)+'">'+esc(c.name)+'</button></strong></td><td>'+chip(c.status)+'</td><td>'+chip(c.stage)+'</td><td>'+chip(c.priority)+'</td><td>'+esc(resourceName(c.owner))+'</td><td>'+esc(date(c.target))+'</td><td>'+chip(c.commission?'Commissioned':c.health)+'</td></tr>').join('')+'</tbody></table></div>'}
function results(){const arr=app.s.cases.filter(c=>(app.scope==='All use cases'||(app.scope==='Intake'?['Qualification','Negotiation','Deferred','Declined'].includes(c.status):c.status==='Onboarded'))&&(!app.stage||c.stage===app.stage)&&(c.name+' '+c.summary+' '+resourceName(c.owner)).toLowerCase().includes(app.search.toLowerCase()));if(!arr.length)return empty('No use cases match these filters.');if(app.display==='List')return table(arr);
 return stageBoard(arr)}
function portfolio(){main().innerHTML=head('Use Case Registry','Track demand, delivery commitments and shared dependencies.',btn('AI analysis','open-analysis','','','spark')+btn('From notes','intake-notes','','','review')+btn('Prioritize','prioritize','','','settings')+btn('New use case','edit-case','','primary','plus'),'Aramco COE')+'<div class="tabs">'+['All use cases','Intake','Onboarded'].map(i=>'<button data-act="scope" data-arg="'+i+'" class="'+(app.scope===i?'sel':'')+'">'+i+'</button>').join('')+'</div><div class="filters"><input aria-label="Search use cases" id="search" placeholder="Search use cases…" value="'+esc(app.search)+'"><select aria-label="Delivery stage" id="stage">'+opts([['','All stages'],...Object.keys(phases)],app.stage)+'</select><span style="flex:1"></span>'+['List','Board'].map(x=>btn(x,'display',x,app.display===x?'primary sm':'sm',x.toLowerCase())).join('')+'</div><div id="results">'+results()+'</div><div class="actions panel">'+btn('Shared dependencies','blockers','','','link')+'</div>';
 bindStageBoard($('#results'));
 $('#search').oninput=e=>{app.search=e.target.value;$('#results').innerHTML=results()};$('#stage').onchange=e=>{app.stage=e.target.value;$('#results').innerHTML=results()}}
action('prioritize',()=>{const s=app.s;let list=s.cases.filter(c=>!c.commission&&!['Declined','Deferred'].includes(c.status)).sort((a,b)=>priorityScore(b,s.blockers)-priorityScore(a,s.blockers));modal('Prioritize delivery', '<p class="muted">Suggested order uses priority, delivery health and the number of use cases affected by open dependencies. Move a use case to preview the revised sequence.</p><div id="ranklist"></div><div class="actions end">'+btn('AI optimization','open-optimization','','','spark')+btn('Apply sequence','apply-rank','','primary')+'</div>');let order=list.map(c=>c.id);function draw(){ $('#ranklist').innerHTML=order.map((v,i)=>{const c=s.cases.find(x=>x.id===v);return '<div class="line spread"><div><b>'+String(i+1)+'. '+esc(c.name)+'</b><small>'+esc(c.priority)+' priority · '+esc(c.health)+'</small></div>'+btn('Move up','lift',v,'sm')+'</div>'}).join('')}draw();action('lift',v=>{const i=order.indexOf(v);if(i>0){order.splice(i,1);order.splice(i-1,0,v);draw()}});action('apply-rank',async()=>{await update('Registry sequence updated',d=>{d.cases.sort((a,b)=>(order.includes(a.id)?order.indexOf(a.id):999)-(order.includes(b.id)?order.indexOf(b.id):999));d.cases.forEach(c=>{c.rank=order.includes(c.id)?order.indexOf(c.id)+1:null})});close()})});
action('blockers',()=>{modal('Shared dependencies','<div class="stack">'+app.s.blockers.map(b=>'<div class="line spread"><span><b>'+esc(b.name)+'</b><small>'+esc(b.cases.map(k=>app.s.cases.find(c=>c.id===k)?.name).filter(Boolean).join(', ')||'Programme dependency')+'</small></span>'+chip(b.status)+btn('Review','blocker',b.id,'sm')+'</div>').join('')+'</div><div class="actions end">'+btn('Add dependency','blocker','','primary','plus')+'</div>')});
action('blocker',v=>{const b=app.s.blockers.find(x=>x.id===v)||{id:id(),cases:[],status:'Open',step:'Source Inventory'};form(v?'Review dependency':'New dependency',[f('name','Dependency',b.name,'text',{full:true,required:true}),f('owner','Accountable owner',b.owner),f('status','Status',b.status,'select',{options:['Open','In progress','Closed']}),f('cases','Affected use cases',b.cases,'multi',{options:app.s.cases.map(c=>[c.id,c.name])}),f('step','Delivery step',b.step,'select',{options:Object.values(phases).flat()}),f('next','Next action',b.next,'area'),f('evidence','Evidence or ticket reference',b.evidence,'area')],data=>update('Dependency saved',s=>{const i=s.blockers.findIndex(x=>x.id===b.id);if(i>=0)Object.assign(s.blockers[i],data);else s.blockers.push({...b,...data})}))});
const pages={overview:executiveOverview,registry:portfolio,intelligence:intelView,products:productsView,case:caseView,review:reviewView,team:teamView,report:reportView,settings:settingsView,assistant:assistantView,'ai-connection':aiConnectionView};
function route(){const parts=location.hash.slice(1).split('/');if(parts[0]==='today')parts[0]='overview';if(parts[0]==='portfolio')parts[0]='registry';const next=pages[parts[0]]?parts[0]:'overview',arg=decodeURIComponent(parts[1]||'');if(next!==app.route||arg!==app.arg){app.tab='Overview';app.selectedStep='Source Inventory'}app.route=next;app.arg=arg;document.body.classList.remove('navopen');app.render();window.scrollTo(0,0)}
app.render=()=>{if(app.frontend)app.frontend.nav();else nav();if(!app.frontend?.page(app.route))pages[app.route]()};window.addEventListener('hashchange',route);
try{const d=await call('/api/state');Object.assign(app,{s:d.state,role:d.role,user:d.user,model:d.model});route()}catch(e){main().innerHTML=head('Workspace unavailable',e.message)+'<button class="btn" onclick="location.reload()">Retry</button>'}

