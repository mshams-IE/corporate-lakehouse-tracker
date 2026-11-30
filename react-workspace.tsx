import {flushSync} from 'react-dom';
import {createRoot, type Root} from 'react-dom/client';
import {app} from './ui.mjs';
import {Registry} from './react-registry';

const navigation=[
  ['overview','Overview'],['registry','Use Case Registry'],['review','Standup review'],
  ['assistant','AI assistant'],['intelligence','Delivery intelligence'],['products','Reusable Data Products'],
  ['team','Team & capacity'],['report','SteerCo reports'],['settings','Workspace settings']
] as const;

function Shell(){
  return <>
    <a className="skip" href="#main">Skip to workspace</a>
    <div id="shell"><aside id="side"/><div className="work">
      <header id="top"/>
      <main id="main" tabIndex={-1} aria-live="polite"><div className="load">Opening Corporate Lakehouse…</div></main>
    </div></div>
    <dialog id="modal"/><div id="toast" role="status"/>
  </>;
}

function Sidebar({active,role}:{active:string;role:string}){
  const items=(group:typeof navigation[number][])=>group.map(([key,label])=>
    <button key={key} className={'nav '+(key===active?'active':'')} data-act="nav" data-arg={key}
      aria-current={key===active?'page':undefined}>{label}</button>
  );
  return <>
    <div className="brand"><div className="brandrow">
      <svg className="mark" width="30" height="34" viewBox="0 0 30 34" fill="none" aria-hidden="true"><path d="M2 10L15 3l13 7-13 7z M2 17l13 7 13-7 M2 24l13 7 13-7" stroke="currentColor" strokeWidth="3"/></svg>
      <span>Corporate<br/>Lakehouse</span>
    </div><div className="powered">Powered by <img src="/cloudera.png" alt="Cloudera"/></div></div>
    <div className="sidegroup">Workspace</div>{items(navigation.slice(0,6))}
    <div className="sidegroup">Management</div>{items(navigation.slice(6))}
    <div className="sidefoot"><span className="avatar">CO</span><div><b>Aramco COE</b><small>{role} workspace</small></div></div>
  </>;
}

function TopBar({active}:{active:string}){
  return <>
    <span className="topitem"><button className="btn mobileNav icononly" data-act="menu" aria-label="Toggle navigation">
      <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18 M3 12h18 M3 18h18"/></svg>
    </button><b>Aramco COE</b><i>/</i>{navigation.find(([key])=>key===active)?.[1]??'Overview'}</span>
    <span className="topitem"><span className="dot"/><span className="ar">Private workspace</span></span>
  </>;
}

const mount=document.createElement('div');
document.body.replaceChildren(mount);
flushSync(()=>createRoot(mount).render(<Shell/>));

function element(id:string):HTMLElement{
  const node=document.getElementById(id);
  if(!node)throw new Error('Workspace container missing: '+id);
  return node;
}

const sideRoot=createRoot(element('side'));
const topRoot=createRoot(element('top'));
let pageRoot:Root|undefined;
const runtime=app as typeof app & {
  frontend?: {nav():void; page(route:string):boolean};
};
runtime.frontend={
  nav(){
    const active=app.route==='case'?'registry':app.route==='ai-connection'?'settings':app.route;
    sideRoot.render(<Sidebar active={active} role={app.role}/>);
    topRoot.render(<TopBar active={active}/>);
  },
  page(route){
    if(route!=='registry'){
      if(pageRoot){pageRoot.unmount();pageRoot=undefined}
      return false;
    }
    if(!pageRoot){
      const host=element('main');
      host.replaceChildren();
      pageRoot=createRoot(host);
    }
    pageRoot.render(<Registry/>);
    return true;
  }
};

void import('./views.mjs');

