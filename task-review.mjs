import {id,stepStates} from './model.mjs';

export function taskSnapshot(task){
  if(!task)return null;
  return Object.fromEntries(['name','state','owner','due','evidence'].map(k=>[k,task[k]||'']));
}
export function taskProposal(s,row,c,step,line){
  let clarify=!!row.clarify||!step;
  const requested=row.taskId||'';
  const existing=requested?step?.tasks?.find(t=>t.id===requested):null;
  if(requested&&!existing)clarify=true;
  const beforeTask=taskSnapshot(existing);
  const after=String(row.after||existing?.name||line.text).trim().slice(0,400);
  const preferredOwner=row.owner||existing?.owner||'';
  const owner=s.resources.find(r=>r.id===preferredOwner||r.name.toLowerCase()===String(preferredOwner).toLowerCase())?.id||'';
  if(preferredOwner&&!owner)clarify=true;
  const requestedDue=row.due||existing?.due||'';
  const due=/^\d{4}-\d{2}-\d{2}$/.test(requestedDue)?requestedDue:'';
  if(requestedDue&&!due)clarify=true;
  const state=stepStates.includes(row.state)?row.state:existing?.state||'Not started';
  if(row.state&&!stepStates.includes(row.state))clarify=true;
  return {id:id(),caseId:c?.id||'',step:step?.title||'Business Context',field:'task',taskId:requested,beforeTask,before:existing?.name||'',after,taskState:state,taskOwner:owner,taskDue:due,quote:line.text,time:line.time,decision:clarify?'Clarify':'Pending'};
}
export function applyTask(step,item,meeting){
  const tasks=step.tasks||(step.tasks=[]),existing=tasks.find(k=>k.id===item.taskId);
  if(!item.after?.trim()||!stepStates.includes(item.taskState))throw Error('Revise the task title and status before applying.');
  if(item.taskId&&(!existing||JSON.stringify(taskSnapshot(existing))!==JSON.stringify(item.beforeTask)))throw Error('The task changed. Revise the proposal against the latest task.');
  if(!item.taskId&&tasks.some(t=>t.name.trim().toLowerCase()===item.after.trim().toLowerCase()))throw Error('A task with this name already exists. Revise the proposal and select that task.');
  const citation=meeting.name+(item.time?' · '+item.time:'')+'\n'+item.quote;
  const task=existing||{id:id()};
  Object.assign(task,{name:item.after.trim(),state:item.taskState,owner:item.taskOwner||'',due:item.taskDue||'',evidence:[task.evidence,citation].filter(Boolean).join('\n\n')});
  if(!existing)tasks.push(task);
  item.appliedTaskId=task.id;
}
