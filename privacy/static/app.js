'use strict';
const $=id=>document.getElementById(id);
const all=sel=>Array.from(document.querySelectorAll(sel));
const show=(id,on)=>$(id).hidden=!on;
const txt=(id,value)=>$(id).textContent=value;
function node(tag,text='',cls=''){
 const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;
}
const limit=28*1024*1024;
let working=false;
function message(text=''){
 txt('error',text);show('error',!!text);
 if(text)$('error').scrollIntoView({block:'nearest'});
}
async function task(f){
 if(working)return;
 working=true;message();show('working',true);document.querySelector('main').inert=true;
 try{await f()}catch(e){message(e.message||'处理失败，请检查文件。')}
 finally{working=false;document.querySelector('main').inert=false;show('working',false)}
}
async function api(action,settings={},files=[]){
 if(files.reduce((n,f)=>n+f.size,0)>limit)throw Error('文件合计最多 28 MiB。');
 const form=new FormData();form.set('settings',JSON.stringify(settings));
 files.forEach(f=>form.append('files',f));
 let r;
 try{
  r=await fetch('./api/'+action,{method:'POST',body:form,headers:{'X-Fangcun':'1'},cache:'no-store'});
 }catch{throw Error('无法连接本机处理服务，请确认服务正在运行。')}
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||'请求未完成，请检查文件大小和格式。');
 const head=r.headers.get('X-Privacy-Review');
 if(!head)return r.json();
 return {...JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(head),c=>c.charCodeAt(0)))),blob:await r.blob()};
}
function download(blob,name){
 const a=node('a'),url=URL.createObjectURL(blob);
 a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
 setTimeout(()=>URL.revokeObjectURL(url),15000);
}
function chips(target,counts){
 target.replaceChildren();
 for(const [k,v] of Object.entries(counts))target.append(node('span',k+' '+v,'chip'));
}
function review(id,data,name,canSave=()=>true){
 const panel=$(id);
 panel.replaceChildren();panel.hidden=false;
 panel.classList.toggle('risk',!!(data.total||data.warnings.length));
 panel.append(node('h3',data.total?'发现 '+data.total+' 处疑似残留':'规则未命中疑似号码或自定义词'));
 if(data.checks.length)panel.append(node('div',data.checks.join(' · ')));
 if(data.total){
  const list=node('div','','tags');chips(list,data.counts);panel.append(list);
  panel.append(node('p','位置（最多列出 10 项）　'+data.places.join('，')));
 }
 if(data.warnings.length)panel.append(node('p','请注意　'+data.warnings.join('。')));
 panel.append(node('p','规则不涵盖所有人名、地址和可识别线索，仍需人工检查。'));
 if(data.sample){
  const details=node('details');details.append(node('summary','查看首张表的输出片段'));
  data.sample.forEach(row=>details.append(node('div',row.join('　/　'))));panel.append(details);
 }
 if(name){
  const label=node('label','','check'),ck=node('input'),btn=node('button','下载处理后的 '+name.split('.').pop().toUpperCase(),'primary');
  ck.type='checkbox';btn.disabled=true;
  label.append(ck,node('span',data.total?'我已经核查疑似残留，确认这些内容可保留。':'我已阅读复核提示，会在分享前检查输出副本。'));
  ck.onchange=()=>btn.disabled=!ck.checked;
  btn.onclick=()=>{
   if(!canSave()){message('请切换到尚未查看的输出页，逐页检查后下载。');return}
   if(ck.checked)download(data.blob,name);
  };
  panel.append(label,btn);
 }
}
function clearResult(id){$(id).replaceChildren();show(id,false)}
all('nav button').forEach(btn=>btn.onclick=()=>{
 message();
 all('nav button').forEach(b=>b.setAttribute('aria-pressed',String(b===btn)));
 all('.tab').forEach(t=>t.hidden=t.id!==btn.dataset.tab);
});
$('reset').onclick=()=>{
 if(!confirm('清空本页全部输入、文件与处理结果？已下载的文件不受影响。'))return;
 all('textarea,input').forEach(el=>{if(el.type!=='checkbox')el.value=''});
 location.replace(location.href.split('#')[0]);
};
function invalidateText(){
 txt('length',$('source').value.length+' 字');txt('found','等待处理');
 $('cleanText').value='';$('copy').disabled=$('textSave').disabled=true;$('kinds').replaceChildren();
 $('tResult').classList.remove('risk');
 txt('tResult','请核对姓名、单位、地址等遗漏信息，必要时添加自定义敏感词。');
}
for(const k of ['source','words','mode'])$(k).oninput=invalidateText;
$('textExample').onclick=()=>{
 $('source').value='【模拟工单】请联系示例客户小满，核对订单信息。\n\n手机　138-0000-0000\n邮箱　sample@example.invalid\n证件　11000019900101999X\n\n请将修改结果反馈给小满。';
 $('words').value='小满';$('mode').value='label';invalidateText();$('redact').click();
};
$('redact').onclick=()=>task(async()=>{
 invalidateText();
 const d=await api('text',{text:$('source').value,mode:$('mode').value,terms:$('words').value});
 $('cleanText').value=d.text;
 const count=Object.values(d.found).reduce((a,b)=>a+b,0);
 txt('found','替换 '+count+' 处');chips($('kinds'),d.found);
 $('tResult').classList.toggle('risk',!!d.total);
 txt('tResult',(d.total?'复核仍发现 '+d.total+' 处可能的残留，请补充关键词。':'再次扫描未命中已选规则。')+
 ' 请核对上下文、人名和地址。'+($('mode').value==='mask'?'局部打码保留了部分原值。':''));
 $('copy').disabled=$('textSave').disabled=false;
});
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText($('cleanText').value);txt('copy','已复制');setTimeout(()=>txt('copy','复制结果'),1800)}
 catch{$('cleanText').select();message('浏览器未允许复制，请按 Ctrl+C 或使用系统复制功能。')}
};
$('textSave').onclick=()=>download(new Blob([$('cleanText').value],{type:'text/plain;charset=utf-8'}),'脱敏文本.txt');

let inputTables=[],schema=[];
const choices={auto:'识别替换',alias:'一致假名',name:'姓名打码',phone:'电话打码',identity:'证件打码',email:'邮箱打码',hide:'全部遮蔽',drop:'移除该列',keep:'原样保留'};
function invalidateTable(){clearResult('sheetReport')}
function loadTables(files){
 inputTables=files;schema=[];invalidateTable();show('tableConfig',false);$('columns').replaceChildren();
 if(!files.length)return;
 task(async()=>{
  if(files.length>8)throw Error('每批最多 8 份表格。');
  const d=await api('columns',{terms:$('tableWords').value},files);
  schema=d.tabs;
  if(d.warnings.length)$('columns').append(node('p','输入含有 '+d.warnings.join('、')+'。隐藏内容、公式和附加对象不复制到新表。','hint risk'));
  d.tabs.forEach((tab,i)=>{
   const box=node('details');box.open=i<2;
   box.append(node('summary',tab.output+'　←　'+files[tab.file].name+' / '+tab.sheet+'　·　'+tab.rows+' 行'));
   tab.cols.forEach((column,j)=>{
    const row=node('div','','colrow');
    const sel=node('select');sel.dataset.name=column.name;
    sel.id='col-'+i+'-'+j;sel.setAttribute('aria-label',tab.output+' '+column.name);
    for(const [value,label] of Object.entries(choices))sel.add(new Option(label,value));
    sel.value=column.guess;
    sel.onchange=()=>{
     invalidateTable();
     if($('sync').checked)all('#columns select').filter(n=>n.dataset.name===column.name).forEach(n=>n.value=sel.value);
    };
    row.append(node('span',(j+1)+'　'+column.name),node('small','规则命中 '+column.hits+' 格'),sel);box.append(row);
   });
   $('columns').append(box);
  });
  show('tableConfig',true);
 });
}
$('tableFiles').onchange=()=>loadTables([...$('tableFiles').files]);
$('tableExample').onclick=()=>{
 $('tableFiles').value='';
 const demo=(name,text)=>new File([text],name+'.csv',{type:'text/csv'});
 loadTables([demo('模拟订单','订单号,姓名,手机号,金额\nA001,小满,13800000000,119\nA002,小禾,13900000000,68'),
  demo('模拟配送','订单号,收件人,地址\nA001,小满,样例路 1 号\nA002,小禾,模拟路 2 号')]);
};
$('aliasAll').onclick=()=>{
 invalidateTable();
 schema.forEach((t,i)=>t.cols.forEach((c,j)=>{
  if(['alias','name','phone','email','identity'].includes(c.guess))$('col-'+i+'-'+j).value='alias';
 }));
};
$('tableWords').oninput=$('neutral').onchange=invalidateTable;
$('generate').onclick=()=>task(async()=>{
 invalidateTable();
 const rules=schema.map((t,i)=>t.cols.map((c,j)=>$('col-'+i+'-'+j).value));
 const data=await api('tables',{rules,neutral:$('neutral').checked,terms:$('tableWords').value},inputTables);
 review('sheetReport',data,'脱敏表格.xlsx');
 $('sheetReport').scrollIntoView({block:'nearest'});
});
$('checkFile').onchange=$('auditWords').oninput=()=>clearResult('auditReport');
$('scan').onclick=()=>task(async()=>{
 clearResult('auditReport');
 const f=$('checkFile').files[0];if(!f)throw Error('请先选择一个文件。');
 review('auditReport',await api('audit',{terms:$('auditWords').value},[f]));
});

const cv=$('canvas'),ctx=cv.getContext('2d');
let file=null,frame=null,page=0,boxes=[],drawing=null,seen=new Set(),out=null,inspected=new Set();
function updateCanvas(){
 if(!frame)return;
 ctx.drawImage(frame,0,0,cv.width,cv.height);
 if(!out){
  ctx.fillStyle='black';
  for(const [x,y,r,b] of boxes[page]){
   const l=Math.floor(x*cv.width)-2,t=Math.floor(y*cv.height)-2;
   ctx.fillRect(l,t,Math.ceil(r*cv.width)+2-l,Math.ceil(b*cv.height)+2-t);
  }
 }
 if(drawing){
  ctx.fillStyle='#6045dfaa';
  ctx.fillRect(drawing.x*cv.width,drawing.y*cv.height,(drawing.r-drawing.x)*cv.width,(drawing.b-drawing.y)*cv.height);
 }
}
function updateTools(){
 const total=boxes.flat().length;
 txt('pager',(page+1)+' / '+boxes.length);
 $('prev').disabled=page===0;$('next').disabled=page===boxes.length-1;
 $('undo').disabled=$('clearMarks').disabled=!boxes[page]?.length;
 show('undo',!out);show('clearMarks',!out);show('painting',!out);show('back',!!out);
 cv.classList.toggle('review',!!out);
 txt('visualInfo',(out?'输出复核 · 已查看 '+inspected.size:'编辑原件副本 · 已查看 '+seen.size)+' / '+boxes.length+' 页 · 本页 '+(boxes[page]?.length||0)+' 个框 · 共 '+total+' 个框');
 txt('paint','生成并复核 '+(file.name.toLowerCase().endsWith('.pdf')?'PDF':'PNG'));
}
async function getPage(n,src=out||file){
 const d=await api('view',{page:n},[src]);
 const img=await createImageBitmap(d.blob);
 if(!boxes.length)boxes=Array.from({length:d.pages},()=>[]);
 if(frame)frame.close();
 frame=img;page=n;drawing=null;
 cv.width=frame.width;cv.height=frame.height;
 $('stage').scrollTop=$('stage').scrollLeft=0;
 (out?inspected:seen).add(n);
 updateCanvas();updateTools();
}
function chooseImage(f){
 file=f;out=null;boxes=[];seen.clear();inspected.clear();
 clearResult('paintReport');show('editor',false);$('cleanup').checked=false;
 if(!file)return;
 task(async()=>{await getPage(0);show('editor',true)});
}
$('imageFile').onchange=()=>chooseImage($('imageFile').files[0]);
$('imageExample').onclick=()=>{
 const c=node('canvas');c.width=1220;c.height=545;
 const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,c.width,c.height);
 g.fillStyle='#5542cc';g.fillRect(0,0,13,c.height);
 g.font='bold 42px sans-serif';g.fillText('模拟发货单',64,86);
 g.font='28px sans-serif';g.fillStyle='#707990';g.fillText('示例数据　/　仅供练习',790,82);
 g.fillStyle='#e6e9f3';g.fillRect(64,123,1080,2);
 g.fillStyle='#202843';g.font='34px sans-serif';
 ['订单编号　A-001','收件人　　示例小满','联系电话　138 0000 0000','地址　　　示例街道 12 号'].forEach((s,i)=>g.fillText(s,64,208+i*85));
 c.toBlob(b=>{$('imageFile').value='';chooseImage(new File([b],'模拟.png',{type:'image/png'}))},'image/png');
};
$('zoom').onchange=()=>{cv.classList.remove('large','larger','fit');cv.classList.add($('zoom').value)};
function position(e){
 const r=cv.getBoundingClientRect(),bound=x=>Math.min(1,Math.max(0,x));
 return [bound((e.clientX-r.left)/r.width),bound((e.clientY-r.top)/r.height)];
}
cv.onpointerdown=e=>{
 if(working||out||drawing||e.button!==0)return;
 if(boxes.flat().length>=250){message('最多支持 250 个遮挡框。');return}
 const [x,y]=position(e);drawing={x,y,r:x,b:y,id:e.pointerId};cv.setPointerCapture(e.pointerId);
};
cv.onpointermove=e=>{
 if(drawing&&e.pointerId===drawing.id){[drawing.r,drawing.b]=position(e);updateCanvas()}
};
cv.onpointerup=e=>{
 if(!drawing||drawing.id!==e.pointerId)return;
 const [r,b]=position(e),{x,y}=drawing;drawing=null;
 if(Math.abs(r-x)*cv.width>=2&&Math.abs(b-y)*cv.height>=2){
  boxes[page].push([Math.min(x,r),Math.min(y,b),Math.max(x,r),Math.max(y,b)]);
 }
 updateCanvas();updateTools();
};
cv.onpointercancel=()=>{drawing=null;updateCanvas()};
$('prev').onclick=()=>task(()=>getPage(page-1));
$('next').onclick=()=>task(()=>getPage(page+1));
$('undo').onclick=()=>{boxes[page].pop();updateCanvas();updateTools()};
$('clearMarks').onclick=()=>{boxes[page]=[];updateCanvas();updateTools()};
$('back').onclick=()=>task(async()=>{
 const current=out;out=null;
 try{await getPage(page);clearResult('paintReport')}
 catch(e){out=current;throw e}
});
$('paint').onclick=()=>task(async()=>{
 if(seen.size!==boxes.length)throw Error('请先切换到所有页面，检查是否需要遮挡。');
 if(!boxes.flat().length&&!$('cleanup').checked)throw Error('请拖动框选要覆盖的内容，或勾选只清理附加信息。');
 const data=await api('paint',{boxes,cleanup:$('cleanup').checked},[file]);
 const name=file.name.toLowerCase().endsWith('.pdf')?'处理副本.pdf':'处理副本.png';
 inspected.clear();
 if(data.blob.size<=limit){
  out=new File([data.blob],name,{type:data.blob.type});
  try{await getPage(0)}catch(e){out=null;throw e}
 }else{
  data.warnings.push('副本超过预览上限，请下载后在本机复核。当前仍为编辑视图。');
  out=new File([data.blob],name);updateTools();$('prev').disabled=$('next').disabled=true;
 }
 review('paintReport',data,name,()=>data.blob.size>limit||inspected.size===boxes.length);
});
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
