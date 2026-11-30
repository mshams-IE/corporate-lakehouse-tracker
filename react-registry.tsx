import {useRef, useState, type DragEvent} from 'react';
import {app, date, resourceName, toast, update} from './ui.mjs';
import {phases} from './model.mjs';

type RegistryCase = {
  id:string; name:string; summary?:string; owner?:string; target?:string;
  status:string; stage:string; priority:string; health:string; commission?:unknown;
};
const stages=Object.keys(phases);
const scopes=['All use cases','Intake','Onboarded'];
const intake=new Set(['Qualification','Negotiation','Deferred','Declined']);
const tagColors:Record<string,string>={High:'amber',Medium:'blue',Onboarded:'green','On track':'green','At risk':'amber',Blocked:'red',Negotiation:'purple',Design:'blue',Develop:'purple',Deploy:'green',Qualification:'blue',Commissioned:'green'};

function Tag({value}:{value:string}){
  return <span className={'chip '+(tagColors[value]||'')}>{value}</span>;
}

export function Registry(){
  const [search,setSearch]=useState<string>(app.search);
  const [stage,setStage]=useState<string>(app.stage);
  const [drop,setDrop]=useState('');
  const [saving,setSaving]=useState(false);
  const grabbed=useRef('');
  const pending=useRef(false);
  const manager=app.role==='Manager';
  const scope=app.scope as string;
  const display=app.display as string;
  const records=(app.s.cases as RegistryCase[]).filter(c=>
    (scope==='All use cases'||(scope==='Intake'?intake.has(c.status):c.status==='Onboarded'))&&
    (!stage||c.stage===stage)&&
    [c.name,c.summary,resourceName(c.owner)].join(' ').toLowerCase().includes(search.toLowerCase())
  );
  function finishDrag(){grabbed.current='';setDrop('')}
  async function move(record:RegistryCase,destination:string){
    finishDrag();
    if(!manager||!stages.includes(destination)||record.stage===destination||pending.current)return;
    pending.current=true;setSaving(true);
    try{
      await update(record.name+' moved to '+destination,(state:{cases:RegistryCase[]})=>{
        const current=state.cases.find(c=>c.id===record.id);
        if(!current)throw new Error('This use case is no longer in the registry.');
        current.stage=destination;
      });
    }catch(error){toast(error instanceof Error?error.message:'Could not move the use case.')}
    finally{pending.current=false;setSaving(false)}
  }
  function dropCard(event:DragEvent<HTMLElement>,destination:string){
    if(!grabbed.current)return;
    event.preventDefault();
    const record=records.find(c=>c.id===grabbed.current);
    if(record)void move(record,destination);
    else finishDrag();
  }
  const openCase=(c:RegistryCase)=><button className="link" data-act="case" data-arg={c.id}>{c.name}</button>;

  return <>
    <div className="head"><div><div className="eyebrow">Aramco COE</div><h1>Use Case Registry</h1><p className="lead">Track demand, delivery commitments and shared dependencies.</p></div>
      <div className="actions">
        <button className="btn" data-act="open-analysis">AI analysis</button>
        <button className="btn" data-act="intake-notes">From notes</button>
        <button className="btn" data-act="prioritize">Prioritize</button>
        <button className="btn primary" data-act="edit-case">New use case</button>
      </div>
    </div>
    <div className="tabs">{scopes.map(value=><button key={value} className={scope===value?'sel':''} data-act="scope" data-arg={value} aria-pressed={scope===value}>{value}</button>)}</div>
    <div className="filters">
      <input aria-label="Search use cases" placeholder="Search use cases" value={search} onChange={e=>{app.search=e.target.value;setSearch(e.target.value)}}/>
      <select aria-label="Delivery stage" value={stage} onChange={e=>{app.stage=e.target.value;setStage(e.target.value)}}>
        <option value="">All stages</option>{stages.map(value=><option key={value}>{value}</option>)}
      </select>
      <span style={{flex:1}}/>
      {['List','Board'].map(value=><button key={value} className={'btn sm '+(value===display?'primary':'')} data-act="display" data-arg={value} aria-pressed={value===display}>{value}</button>)}
    </div>
    {!records.length?<div className="empty">No use cases match these filters.</div>:display==='List'?
      <div className="card scroll"><table className="tbl"><thead><tr>{['Use case','Intake status','Stage','Priority','Delivery lead','Target','Health'].map(label=><th key={label}>{label}</th>)}</tr></thead>
        <tbody>{records.map(c=><tr key={c.id} data-act="case" data-arg={c.id}><td><strong>{openCase(c)}</strong></td><td><Tag value={c.status}/></td><td><Tag value={c.stage}/></td><td><Tag value={c.priority}/></td><td>{resourceName(c.owner)}</td><td>{date(c.target)}</td><td><Tag value={c.commission?'Commissioned':c.health}/></td></tr>)}</tbody>
      </table></div>:
      <>{manager&&<p className="sub">Drag a card to a stage or use its Move to stage menu.</p>}
      <div className="board registryboard">{stages.map(value=>{
        const cases=records.filter(c=>c.stage===value);
        return <section key={value} className={'column stagelane '+(drop===value?'dropactive':'')}
          onDragOver={event=>{if(grabbed.current){event.preventDefault();event.dataTransfer.dropEffect='move';setDrop(value)}}}
          onDragLeave={event=>{if(!(event.relatedTarget instanceof Node)||!event.currentTarget.contains(event.relatedTarget))setDrop('')}}
          onDrop={event=>dropCard(event,value)}>
          <h3>{value} <span className="badgecount">{cases.length}</span></h3>
          {cases.map(c=><article key={c.id} draggable={manager&&!saving} className="card stagecard" onDragStart={e=>{
            grabbed.current=c.id;e.dataTransfer.setData('text/plain',c.id);e.dataTransfer.effectAllowed='move';
          }} onDragEnd={finishDrag}>
            {openCase(c)}<p>{resourceName(c.owner)}</p><Tag value={c.health}/>
            {manager&&<label>Move to stage<select aria-label={'Move '+c.name+' to stage'} disabled={saving} value={c.stage} onChange={e=>void move(c,e.target.value)}>
              {stages.map(dest=><option key={dest}>{dest}</option>)}
            </select></label>}
          </article>)}
        </section>;
      })}</div></>}
    <div className="actions panel"><button className="btn" data-act="blockers">Shared dependencies</button></div>
  </>;
}
