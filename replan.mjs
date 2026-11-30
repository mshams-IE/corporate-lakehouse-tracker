export function monday(iso){
  const d=new Date(iso+'T12:00:00Z');
  if(!Number.isFinite(d.getTime()))throw Error('Select a valid week.');
  d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);
  return d.toISOString().slice(0,10);
}
function following(iso){const d=new Date(iso+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+7);return d.toISOString().slice(0,10)}
export function simulate(s,entryId,start){
  const item=s.entries.find(e=>e.id===entryId&&e.kind==='Planned'),week=monday(start);
  if(!item||!item.caseId)throw Error('Choose an allocation linked to a use case.');
  if(week>=item.week)throw Error('Choose a week earlier than the current allocation.');
  const person=s.resources.find(r=>r.id===item.resource);
  if(!person?.capacity||item.days>person.capacity)throw Error('Split the allocation into blocks within the resource’s weekly capacity first.');
  const work=s.entries.filter(e=>e.resource===item.resource&&e.kind==='Planned').map(e=>({...e}));
  const moves=[];
  function move(e,to){const old=moves.find(m=>m.id===e.id);if(old)old.to=to;else moves.push({id:e.id,caseId:e.caseId,days:e.days,from:e.week,to});e.week=to}
  move(work.find(e=>e.id===entryId),week);
  let cursor=week;
  for(let n=0;n<520;n++,cursor=following(cursor)){
    const current=work.filter(e=>e.week===cursor);
    let load=current.reduce((a,e)=>a+e.days,0);
    if(load<=person.capacity){if(cursor>=item.week&&cursor>=moves.reduce((a,m)=>a>m.to?a:m.to,week))break;continue}
    const rank=e=>s.cases.find(c=>c.id===e.caseId)?.rank??({High:1,Medium:2,Low:3}[s.cases.find(c=>c.id===e.caseId)?.priority]||4);
    const candidates=current.filter(e=>e.id!==entryId).sort((a,b)=>rank(b)-rank(a));
    for(const e of candidates){if(load<=person.capacity)break;if(e.days>person.capacity)throw Error('A displaced allocation exceeds weekly capacity. Split it before replanning.');load-=e.days;move(e,following(cursor))}
    if(n===519)throw Error('Scenario exceeds the planning horizon.');
  }
  return {person:person.name,capacity:person.capacity,moves};
}
