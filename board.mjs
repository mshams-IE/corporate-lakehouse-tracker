import {app,btn,chip,esc,resourceName,update,toast} from './ui.mjs';
import {phases} from './model.mjs';

export function stageBoard(cases) {
  const stages=Object.keys(phases);
  const movable=app.role==='Manager';
  const lanes=stages.map(stage=>{
    const members=cases.filter(c=>c.stage===stage);
    const cards=members.map(c=>'<article class="card stagecard" data-case="'+esc(c.id)+'" draggable="'+movable+'">'+
      btn(c.name,'case',c.id,'link')+'<p>'+esc(resourceName(c.owner))+'</p>'+chip(c.health)+
      (movable?'<label>Move to stage<select data-move="'+esc(c.id)+'" aria-label="Move '+esc(c.name)+' to stage">'+
        stages.map(x=>'<option '+(stage===x?'selected':'')+'>'+x+'</option>').join('')+'</select></label>':'')+'</article>').join('');
    return '<section class="column stagelane" data-stage="'+stage+'"><h3>'+stage+' <span class="badgecount">'+members.length+'</span></h3>'+cards+'</section>';
  }).join('');
  return (movable?'<p class="sub">Drag a card to a stage or use its Move to stage menu.</p>':'')+'<div class="board registryboard">'+lanes+'</div>';
}
export function bindStageBoard(container) {
  if(!container||app.role!=='Manager')return;
  let grabbed='';
  const clear=()=>{grabbed='';container.querySelectorAll('.dropactive').forEach(el=>el.classList.remove('dropactive'))};
  async function move(key,stage) {
    const record=app.s.cases.find(c=>c.id===key);
    if(!record||!Object.hasOwn(phases,stage)||record.stage===stage)return;
    try{await update(record.name+' moved to '+stage,s=>{s.cases.find(c=>c.id===key).stage=stage})}
    catch(e){toast(e.message);app.render()}
  }
  container.ondragstart=e=>{const card=e.target.closest('[data-case]');if(!card)return;grabbed=card.dataset.case;e.dataTransfer.setData('text/plain',grabbed);e.dataTransfer.effectAllowed='move'};
  container.ondragover=e=>{const lane=e.target.closest('[data-stage]');if(!grabbed||!lane)return;e.preventDefault();e.dataTransfer.dropEffect='move';container.querySelectorAll('.dropactive').forEach(el=>el.classList.remove('dropactive'));lane.classList.add('dropactive')};
  container.ondragleave=e=>{const lane=e.target.closest('[data-stage]');if(lane&&!lane.contains(e.relatedTarget))lane.classList.remove('dropactive')};
  container.ondrop=e=>{const lane=e.target.closest('[data-stage]');if(!grabbed||!lane)return;e.preventDefault();const key=grabbed;clear();void move(key,lane.dataset.stage)};
  container.ondragend=clear;
  container.onchange=e=>{if(e.target.dataset.move)void move(e.target.dataset.move,e.target.value)};
}
