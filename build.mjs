import fs from 'node:fs';
const dir='dist/server';fs.mkdirSync(dir,{recursive:true});fs.mkdirSync('dist/.openai',{recursive:true});fs.copyFileSync('.openai/hosting.json','dist/.openai/hosting.json');
const assets={};const allowed=['index.html','cloudera.png','styles.css','overview.css','overview.mjs','overview-data.mjs','model.mjs','views.mjs','assistant.mjs','board.mjs','intelligence.mjs','task-review.mjs','workspace.mjs','ui.mjs','management.mjs','reporting.mjs','replan.mjs','diagrams.mjs','exports.mjs','deck-theme.mjs'];
for(const name of allowed){assets['/'+name]={type:name.endsWith('.mjs')?'text/javascript; charset=utf-8':name.endsWith('.css')?'text/css; charset=utf-8':name.endsWith('.png')?'image/png':'text/html; charset=utf-8',body:fs.readFileSync(name,name.endsWith('.png')?'base64':'utf8')}}
const model=fs.readFileSync('model.mjs','utf8').replace(/^export /gm,'');const inference=fs.readFileSync('inference.mjs','utf8').replace(/^import[^\n]*\n/gm,'').replace(/^export /gm,'');const service=fs.readFileSync('service.mjs','utf8').replace(/^import[^\n]*\n/gm,'').replace(/^export /gm,'');
const workflows=['replan.mjs','task-review.mjs','advisory.mjs','overview-data.mjs','executive-brief.mjs','steerco.mjs'].map(p=>fs.readFileSync(p,'utf8').replace(/^import[^\n]*\n/gm,'').replace(/^export /gm,'')).join('\n');
fs.writeFileSync(dir+'/index.js',model+'\n'+inference+'\n'+workflows+'\n'+service+'\nconst assets='+JSON.stringify(assets)+';\n'+fs.readFileSync('worker-entry.txt','utf8'));
console.log('Built private workspace worker with '+allowed.length+' local assets.');

