import {deckTheme} from './deck-theme.mjs';
import {esc,download} from './ui.mjs';
const enc=new TextEncoder(),P='http://schemas.openxmlformats.org/presentationml/2006/main',A='http://schemas.openxmlformats.org/drawingml/2006/main',R='http://schemas.openxmlformats.org/officeDocument/2006/relationships';
function zip(files){const chunks=[],directory=[];let size=0,cs=0;const tbl=Array.from({length:256},(_,i)=>{let c=i;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0});
 function header(n){const b=new Uint8Array(n),v=new DataView(b.buffer);return [b,(p,x)=>v.setUint16(p,x,true),(p,x)=>v.setUint32(p,x,true)]}
 for(const [name,data] of Object.entries(files)){const key=enc.encode(name),d=typeof data==='string'?enc.encode(data):data;let crc=0xffffffff;for(const n of d)crc=tbl[(crc^n)&255]^(crc>>>8);crc=(crc^0xffffffff)>>>0;
 const [l,w,q]=header(30);q(0,0x04034b50);w(4,20);w(6,0x800);q(14,crc);q(18,d.length);q(22,d.length);w(26,key.length);chunks.push(l,key,d);
 const [c,wc,qc]=header(46);qc(0,0x02014b50);wc(4,20);wc(6,20);wc(8,0x800);qc(16,crc);qc(20,d.length);qc(24,d.length);wc(28,key.length);qc(42,size);directory.push(c,key);cs+=46+key.length;size+=30+key.length+d.length}
 const [z,wz,qz]=header(22);qz(0,0x06054b50);wz(8,directory.length/2);wz(10,directory.length/2);qz(12,cs);qz(16,size);return new Blob([...chunks,...directory,z],{type:'application/vnd.openxmlformats-officedocument.presentationml.presentation'})}
const ns=' xmlns:p="'+P+'" xmlns:a="'+A+'" xmlns:r="'+R+'"';
const rel=items=>'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+items.map(([n,t,path])=>'<Relationship Id="'+n+'" Type="'+R+'/'+t+'" Target="'+path+'"/>').join('')+'</Relationships>';
const tree='<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>';
const xfrm=(x,y,w,h,flip='')=>'<a:xfrm '+flip+'><a:off x="'+Math.round(x*9525)+'" y="'+Math.round(y*9525)+'"/><a:ext cx="'+Math.max(1,Math.round(w*9525))+'" cy="'+Math.max(1,Math.round(h*9525))+'"/></a:xfrm>';
const xml=v=>esc(String(v??'').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]/gu,''));
function shape(i,label,x,y,w,h,size,fill='',color='183E39'){return '<p:sp><p:nvSpPr><p:cNvPr id="'+i+'" name="'+xml(label.slice(0,40))+'"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'+xfrm(x,y,w,h)+'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'+(fill?'<a:solidFill><a:srgbClr val="'+fill+'"/></a:solidFill>':'<a:noFill/>')+'<a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>'+label.split('\n').map(t=>'<a:p><a:r><a:rPr lang="en-US" sz="'+size+'"><a:solidFill><a:srgbClr val="'+color+'"/></a:solidFill></a:rPr><a:t>'+xml(t)+'</a:t></a:r></a:p>').join('')+'</p:txBody></p:sp>'}
export async function pptx(filename,slides,meta){const files={},over=[],rels=[];const ct='application/vnd.openxmlformats-officedocument.presentationml.';function add(name,data,type){files[name]=data;if(type)over.push([name,type==='theme'?'application/vnd.openxmlformats-officedocument.theme+xml':ct+type+'+xml'])}
 add('ppt/theme/theme1.xml',deckTheme,'theme');
 add('_rels/.rels',rel([['rId1','officeDocument','ppt/presentation.xml']]));const ids=slides.map((_,i)=>'<p:sldId id="'+(256+i)+'" r:id="rId'+(i+2)+'"/>').join('');
 add('ppt/presentation.xml','<p:presentation'+ns+'><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'+ids+'</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>','presentation.main');
 const master='<p:cSld><p:spTree>'+tree+'</p:spTree></p:cSld>';add('ppt/slideMasters/slideMaster1.xml','<p:sldMaster'+ns+'>'+master+'<p:clrMap accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" bg1="lt1" bg2="lt2" folHlink="folHlink" hlink="hlink" tx1="dk1" tx2="dk2"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>','slideMaster');add('ppt/slideLayouts/slideLayout1.xml','<p:sldLayout'+ns+' type="blank" preserve="1">'+master+'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>','slideLayout');
 add('ppt/slideMasters/_rels/slideMaster1.xml.rels',rel([['rId1','slideLayout','../slideLayouts/slideLayout1.xml'],['rId2','theme','../theme/theme1.xml']]));add('ppt/slideLayouts/_rels/slideLayout1.xml.rels',rel([['rId1','slideMaster','../slideMasters/slideMaster1.xml']]));rels.push(['rId1','slideMaster','slideMasters/slideMaster1.xml']);const logo=await fetch('/cloudera.png');if(!logo.ok)throw Error('The Cloudera logo could not be loaded. Retry the download.');files['ppt/media/cloudera.png']=new Uint8Array(await logo.arrayBuffer());
 for(const [idx,sl] of slides.entries()){let i=2;const S=(...args)=>shape(i++,...args);const L=(x,y,w)=>'<p:pic><p:nvPicPr><p:cNvPr id="'+(i++)+'" name="Cloudera"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>'+xfrm(x,y,w,w*0.147)+'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>';const brand=S('Corporate Lakehouse',30,12,400,32,1650)+S('Powered by',31,47,80,26,850)+L(114,54,75)+S(sl.title,30,82,1210,57,2900)+S(meta,30,666,1200,36,1050);
 let contents=sl.steerco?steerCoLayout(S,sl,meta,idx,slides.length)+(sl.kind==='cover'?L(167,597,127):L(1080,54,132)):brand;
 if(sl.diagram){const a=sl.diagram,maxY=Math.max(285,...a.nodes.map(n=>n.y+62));const sy=(sl.overlay?310:460)/maxY;const pos=n=>({x:35+n.x*1.21,y:147+n.y*sy,w:177,h:Math.min(46,53*sy)});for(const e of a.edges){const f=a.nodes.find(n=>n.id===e.from),t=a.nodes.find(n=>n.id===e.to);if(!f||!t)continue;const u=pos(f),v=pos(t),x=u.x+u.w/2,y=u.y+u.h/2,xx=v.x+v.w/2,yy=v.y+v.h/2;contents+='<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="'+(i++)+'" name="'+xml(e.label||'Connection')+'"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr><p:spPr>'+xfrm(Math.min(x,xx),Math.min(y,yy),Math.abs(xx-x),Math.abs(yy-y),(x>xx?'flipH="1" ':'')+(y>yy?'flipV="1"':''))+'<a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:ln w="18000"><a:solidFill><a:srgbClr val="568D7B"/></a:solidFill><a:tailEnd type="triangle"/></a:ln></p:spPr></p:cxnSp>';if(e.label)contents+=S(e.label,(x+xx)/2,(y+yy)/2-18,140,22,900)}
 a.blueprint.groups.forEach((g,j)=>{contents+=S(g.name,32+j*230,145,220,30,1150);if(sl.overlay)contents+=S(g.items.filter(k=>!a.nodes.some(n=>n.name===k)).join('\n'),32+j*230,480,220,170,1050,'F1F5F4','677A71')});a.nodes.forEach(n=>{const p=pos(n);contents+=S(n.name+'\n'+n.status,p.x,p.y,p.w,p.h,940,'DDF1E8')})}
 else if(!sl.steerco)contents+=S(sl.body||'',35,156,1190,490,1650);
 add('ppt/slides/slide'+(idx+1)+'.xml','<p:sld'+ns+'><p:cSld><p:spTree>'+tree+contents+'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>','slide');
 add('ppt/slides/_rels/slide'+(idx+1)+'.xml.rels',rel([['rId1','slideLayout','../slideLayouts/slideLayout1.xml'],['rId2','image','../media/cloudera.png']]));rels.push(['rId'+(idx+2),'slide','slides/slide'+(idx+1)+'.xml'])}
 add('ppt/_rels/presentation.xml.rels',rel(rels));files['[Content_Types].xml']='<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'+over.map(([n,t])=>'<Override PartName="/'+n+'" ContentType="'+t+'"/>').join('')+'</Types>';download(filename+'.pptx',zip(files))}


const deckSections={brief:'Executive summary',progress:'Delivery progress',decisions:'Decisions required',capacity:'Capacity & effort',risks:'Dependencies & risks',records:'Source report'};
function steerCoLayout(S,slide,meta,index,count){
 const text=(label,x,y,w,h,pt,color='183E39')=>S(label,x,y,w,h,pt*100,'',color);
 const block=(x,y,w,h,fill)=>S('',x,y,w,h,100,fill);
 const footer=block(44,652,1192,1,'CBDDD7')+text(meta,44,665,1080,30,12,'466763')+text(String(index+1)+' / '+count,1164,665,100,30,12,'466763');
 if(slide.kind==='cover')return block(0,0,1280,720,'F1F7F5')+block(0,0,1280,465,'07574E')+block(0,0,735,7,'078C74')+block(735,0,545,7,'1B83A2')+
  text('ARAMCO COE  /  CORPORATE LAKEHOUSE',55,58,1120,35,17,'A9E2CC')+
  text('Steering Committee',55,132,1160,115,56,'FFFFFF')+
  text(slide.title,57,252,1145,88,29,'DCFAEE')+
  text(slide.subtitle,57,496,1145,85,22,'103C3C')+text('Powered by',55,589,120,30,13,'466763')+footer;
 const section=deckSections[slide.kind]||deckSections.brief;
 let content=block(0,0,1280,8,'087563')+block(1050,0,230,8,'1683A3')+
  text('ARAMCO COE  /  '+section.toUpperCase(),44,42,900,32,14,'087563')+text('Powered by',982,47,99,24,12,'466763')+
  text(slide.title,44,83,1194,87,34,'102F38');
 if(slide.kind==='records')return content+text(slide.body,48,173,1180,467,17,'183E39')+footer;
 const points=slide.points||[],grid=slide.kind==='capacity'||slide.kind==='progress',width=grid?577:1183,height=grid?190:104;
 for(const [i,p] of points.entries()){
  const x=48+(grid?i%2*603:0),y=181+(grid?Math.floor(i/2)*211:i*112);
  const tint=slide.kind==='decisions'?'FBF4E7':slide.kind==='risks'?'F6F6FA':'EDF6F2';
  content+=block(x,y,width,height,tint)+block(x,y,5,height,slide.kind==='decisions'?'FF6500':'238E79');
  content+=text(p.label,x+20,y+9,width-41,grid?57:40,grid?23:20,'102F38')+text(p.detail,x+20,y+(grid?72:47),width-42,grid?99:52,grid?17:15,'315950');
 }
 return content+footer;
}
