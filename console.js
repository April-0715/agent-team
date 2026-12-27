'use strict';
const $ = id => document.getElementById(id);
const paths = {
  pin:'M8 3h8l-1 7 4 4v1H5v-1l4-4-1-7ZM12 15v7',
  edit:'M14 5l5 5M4 20l5-1L21 7l-5-5L4 14Z',
  archive:'M3 4h18v5H3ZM5 9v11h14V9M10 13h4',
  refresh:'M20 11a8 8 0 1 0-2 6M20 4v7h-7',plus:'M5 12h14M12 5v14',
  wallet:'M20 9V6H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h15V9H5M4 6l13-3v3M21 12h-6v4h6Z',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 8v.1',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  panel:'M3 4h18v16H3zM15 4v16',back:'m15 5-7 7 7 7',down:'m6 9 6 6 6-6',
  close:'M6 6l12 12M18 6 6 18',send:'M21 3 3 10l8 3 3 8zM11 13 21 3',
  cc:'M12 2v20M2 12h20M7 3.34l10 17.32M3.34 7l17.32 10M3.34 17l17.32-10M7 20.66 17 3.34',
  codex:'m12 2 8.7 5v10L12 22l-8.7-5V7ZM8 9l3 3-3 3m5 0h3',
  main:'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6ZM12 8v4m-6 4v-4h12v4',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 7 0 1 1 16 0',
  copy:'M8 8h12v13H8zM15 5V3H3v13h2',feedback:'M4 4h16v13H9l-5 4ZM8 9h8m-8 4h5',
  check:'m5 12 5 5L20 7',terminal:'m4 6 6 6-6 6m9 0h7',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM9 12l2 2 4-5',
  thought:'M9 18h6m-5 3h4M9 15a7 7 0 1 1 6 0'
};
function node(tag, cls='', text) {
  const e=document.createElement(tag);
  if(cls) e.className=cls;
  if(text!=null) e.textContent=text;
  return e;
}
function icon(key) {
  const i=node('i');
  i.setAttribute('aria-hidden','true');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const path=document.createElementNS(svg.namespaceURI,'path');
  for(const [attr,val] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round'})) svg.setAttribute(attr,val);
  path.setAttribute('d',paths[key]||paths.info);
  svg.append(path); i.append(svg);
  return i;
}
document.querySelectorAll('[data-icon]').forEach(i=>i.replaceWith(icon(i.dataset.icon)));

const labels={done:'已完成',running:'运行中',queued:'排队中',busy:'忙碌',idle:'空闲',history:'只读',error:'失败',waiting:'等待中',stopped:'已停止'};
const engines={cc:'Claude Code',codex:'Codex'};
const modes={plan:'计划模式',acceptEdits:'允许编辑',default:'继承本机配置','read-only':'只读','workspace-write':'工作区写入','danger-full-access':'完全访问'};
const active=x=>['running','queued','busy'].includes(x.status);
const money=n=>n==null?'未上报':'$'+Number(n).toFixed(4);
const pad=n=>String(n).padStart(2,'0');
function stamp(value,style='time'){
  if(!value) return '—';
  const d=new Date(typeof value==='number' && value<1e11?value*1000:value);
  if(!Number.isFinite(+d)) return '—';
  const date=pad(d.getMonth()+1)+'/'+pad(d.getDate());
  const time=pad(d.getHours())+':'+pad(d.getMinutes());
  if(style==='full') return d.getFullYear()+'/'+date+' '+time;
  if(style==='list' && d.toDateString()!==new Date().toDateString()) return date;
  return time;
}
let toastTimer;
function notify(message){
  clearTimeout(toastTimer);
  $('toast').textContent=message;
  $('toast').hidden=false;
  toastTimer=setTimeout(()=>$('toast').hidden=true,3200);
}
function copyButton(value,label='复制'){
  const b=node('button','iconBtn');
  b.title=label; b.setAttribute('aria-label',label); b.append(icon('copy'));
  b.onclick=async()=>{
    try {await navigator.clipboard.writeText(value);notify('已复制');}
    catch {notify('无法访问剪贴板，请手动复制');}
  };
  return b;
}
async function api(url,body){
  const options={cache:'no-store',signal:AbortSignal.timeout(18000)};
  if(body) Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-Team-Console':'1'},body:JSON.stringify(body)});
  const r=await fetch(url,options);
  const data=await r.json();
  if(!r.ok) throw Object.assign(new Error(data.error||'请求失败'),{status:r.status});
  return data;
}
// 只把经过白名单净化的 Markdown 放入 DOM，日志和标签均用 textContent。
function markdown(text){
  const div=node('div','md');
  try {
    const fragment=DOMPurify.sanitize(marked.parse(text,{gfm:true,breaks:true}),{
      RETURN_DOM_FRAGMENT:true,ALLOW_DATA_ATTR:false,ALLOW_ARIA_ATTR:false,
      ALLOWED_TAGS:'p br strong b i em del s ul ol li blockquote hr table thead tbody tr th td a pre code h1 h2 h3 h4 h5 h6 kbd'.split(' '),
      ALLOWED_ATTR:['href','title','class','start']
    });
    for(const e of fragment.querySelectorAll('[class]')) {
      if(e.tagName!=='CODE'||!/^language-[\w.+-]+$/.test(e.className)) e.removeAttribute('class');
    }
    for(const a of fragment.querySelectorAll('a')){
      if(!/^https?:\/\//i.test(a.getAttribute('href')||'')) a.removeAttribute('href');
      else {a.target='_blank';a.rel='noopener noreferrer';}
    }
    for(const pre of fragment.querySelectorAll('pre')){
      const code=pre.querySelector('code');
      if(!code) continue;
      const bar=node('div','codeHead',code.className.replace(/^language-/,'')||'text');
      const b=copyButton(code.textContent,'复制代码');
      b.className='';b.append('复制');bar.append(b);pre.prepend(bar);
    }
    div.append(fragment);
  } catch {div.append(node('div','note',text));}
  return div;
}

// 草稿与发送锁按会话隔离。epoch 用于丢弃旧会话迟到的事件响应。
let items=[],current=null,filter='all',listKey='',headerKey='',connected=false;
let selectedJob='',epoch=0,stream=null;
let archived=false,groupKey='',editing=null;
const organizer=$('organizer');
const isArchived=x=>x.shelf==='archived';
const collapsed=new Set();
try{
  const saved=JSON.parse(localStorage.getItem('agentTeam.collapsed')||'[]');
  if(Array.isArray(saved)) for(const id of saved) if(typeof id==='string') collapsed.add(id);
}catch{}
function setCollapsed(id,value){
  if(value) collapsed.add(id);else collapsed.delete(id);
  try{localStorage.setItem('agentTeam.collapsed',JSON.stringify([...collapsed]));}catch{}
  listKey='';
}
const teamKey=x=>x.team_id||'solo';
const inGroup=x=>!$('groupFilter').value||teamKey(x)===$('groupFilter').value;
const ownerText=x=>x.team_id?(engines[x.team_id.split(':')[0]]||'')+' 主实例 #'+x.team_code:'独立会话';
const teamTitle=x=>x.team_name||ownerText(x);
function updateGroups(){
  const groups=[...new Map(items.filter(x=>x.team_id).map(x=>[x.team_id,x.team_name?x.team_name+' · #'+x.team_code:ownerText(x)]))]
    .sort((a,b)=>a[1].localeCompare(b[1],'zh'));
  const key=JSON.stringify(groups);
  if(groupKey===key) return;
  groupKey=key;
  const el=$('groupFilter'),previous=el.value;
  el.replaceChildren(new Option('全部主实例',''),...groups.map(([id,title])=>new Option(title,id)),new Option('独立会话','solo'));
  if([...el.options].some(opt=>opt.value===previous)) el.value=previous;
}
function scopeItems(){
  return items.filter(x=>inGroup(x)&&isArchived(x)===archived)
    .sort((a,b)=>Number(b.shelf==='pinned')-Number(a.shelf==='pinned'));
}
const drafts=new Map(),sending=new Set();
const compact=matchMedia('(max-width:1120px)'),mobile=matchMedia('(max-width:740px)');
let inspect=!compact.matches;
function showDetails(open){
  inspect=open;
  $('details').hidden=!open||!current;
  $('shade').hidden=$('details').hidden||!compact.matches;
  $('inspect').setAttribute('aria-expanded',String(!$('details').hidden));
}
compact.onchange=()=>showDetails(!compact.matches);
$('inspect').onclick=()=>showDetails(!inspect);
$('close').onclick=$('shade').onclick=()=>showDetails(false);
$('back').onclick=()=>{document.body.classList.remove('selected');showDetails(false);};
function avatar(key){
  const a=node('span','avatar '+key);a.append(icon(key));return a;
}
function updateList(){
  const q=$('query').value.trim().toLowerCase();
  const key=JSON.stringify([items,current?.id,filter,q,archived,$('groupFilter').value]);
  if(key===listKey) return;
  listKey=key;
  const scope=scopeItems();
  $('total').textContent=scope.length;
  $('archiveView').setAttribute('aria-pressed',String(archived));
  $('archiveCount').textContent=items.filter(x=>inGroup(x)&&isArchived(x)).length;
  $('running').textContent=scope.filter(active).length;
  $('errors').textContent=scope.filter(x=>x.status==='error').length;
  const costs=items.map(x=>x.cost_usd).filter(n=>n!=null);
  $('cost').textContent=costs.length?money(costs.reduce((a,b)=>a+b,0)):'—';
  const list=$('list'), frag=document.createDocumentFragment();
  const focused=list.contains(document.activeElement)?document.activeElement.dataset.id:null;
  const titles=new Map();
  for(const x of scope) titles.set(x.title,(titles.get(x.title)||0)+1);
  const families=new Map();
  for(const x of scope){
    if(filter==='running'&&!active(x)||filter==='error'&&x.status!=='error') continue;
    if(![x.title,x.original_title,x.team_name,x.team_id,ownerText(x),x.short_id&&'#'+x.short_id,engines[x.worker],x.worker,x.latest_event,x.session_id,x.latest_job].join(' ').toLowerCase().includes(q)) continue;
    const id=teamKey(x);
    if(!families.has(id)) families.set(id,[]);
    families.get(id).push(x);
  }
  const mains=new Map(items.filter(x=>x.is_main).map(x=>[x.team_id,x]));
  for(const [id,members] of families){
    const first=members[0],main=mains.get(id);
    const children=members.filter(x=>!x.is_main);
    const family=node('section','family'+(first.team_id?' linked':''));
    const head=node('div','familyHead');
    const toggle=node('button','toggleTeam');
    const expanded=!collapsed.has(id)||!!q||filter!=='all';
    toggle.setAttribute('aria-expanded',String(expanded));
    toggle.setAttribute('aria-label',(expanded?'折叠':'展开')+teamTitle(first));
    toggle.append(icon('down'));
    toggle.disabled=!!q||filter!=='all';
    toggle.onclick=()=>{
      setCollapsed(id,expanded);updateList();
    };
    const label=node('button','mainLabel');
    const name=node('div');
    name.append(node('b','',teamTitle(first)));
    if(first.team_id) name.append(node('small','',(first.team_name?ownerText(first)+' · ':'')+children.length+' 个子实例'));
    else name.append(node('small','',children.length+' 个会话'));
    label.append(icon(first.team_id?'main':'terminal'),name);
    if(main){
      label.title='查看主实例 · '+main.title;
      label.dataset.id=main.id;
      label.setAttribute('aria-current',String(main.id===current?.id));
      label.onclick=()=>select(main,true);
      label.append(node('span','dot '+main.status));
    }else{
      label.title=first.team_id?'没有可读取的主会话记录，点击展开或折叠':'独立会话';
      label.onclick=()=>toggle.click();
    }
    head.append(toggle,label);
    family.append(head);
    if(expanded) for(const x of children) family.append(sessionButton(x,titles));
    frag.append(family);
  }
  if(!frag.children.length) frag.append(node('p','note',q||filter!=='all'?'没有匹配的会话':archived?'暂无归档会话':'暂无会话'));
  list.replaceChildren(frag);
  if(focused) [...list.querySelectorAll('[data-id]')].find(b=>b.dataset.id===focused)?.focus({preventScroll:true});
}
function sessionButton(x,titles){
    const b=node('button','session');
    b.dataset.id=x.id;
    b.setAttribute('aria-current',String(x.id===current?.id));
    b.title=[teamTitle(x),x.title,engines[x.worker],labels[x.status]||x.status,x.short_id].filter(Boolean).join(' · ');
    const content=node('div'),top=node('div','entryHead');
    const dot=node('span','dot '+x.status);
    dot.setAttribute('aria-label',labels[x.status]||x.status);
    if(x.shelf==='pinned') top.append(icon('pin'));
    top.append(node('b','',x.title));
    if(titles.get(x.title)>1&&x.short_id) top.append(node('small','','#'+x.short_id));
    top.append(dot,node('time','',stamp(x.updated_at,'list')));
    const preview=(x.latest_event||'').replace(/\s*FEEDBACK[:：].*$/i,'').replace(/[*#>\x60]+/g,'').trim();
    const meta=node('div','preview');
    meta.append(node('span','snippet',preview||labels[x.status]||x.status));
    content.append(top,meta);
    b.append(avatar(x.worker),content);
    b.onclick=()=>select(x,true);
    return b;
}
$('query').oninput=updateList;
function changeScope(){
  $('query').value='';
  setFilter('all');
  const scope=scopeItems();
  if(scope.length&&!scope.some(x=>x.id===current?.id)){
    select(scope[0]);pollEvents();
  }
}
$('groupFilter').onchange=()=>{
  setCollapsed($('groupFilter').value,false);
  if(!scopeItems().length&&items.some(inGroup)) archived=!archived;
  changeScope();
};
$('archiveView').onclick=()=>{archived=!archived;changeScope();};
function setFilter(value){
  filter=value;
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===value)));
  updateList();
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>setFilter(b.dataset.filter));
function renderHeader(){
  const x=current;
  if(!x || headerKey===JSON.stringify(x)) return;
  headerKey=JSON.stringify(x);
  $('title').textContent=x.title;
  $('title').title=x.title;
  $('state').textContent=labels[x.status]||x.status;
  $('state').className=x.status;
  $('sub').textContent=[isArchived(x)?'已归档':'',x.is_main?'主实例':x.team_id?'子实例':'独立会话',engines[x.worker],x.source==='live'?'只读会话':x.job_count+' 轮任务',x.short_id&&'#'+x.short_id,stamp(x.updated_at,'full')+' 更新'].filter(Boolean).join(' · ');
  $('sub').title=$('sub').textContent;
  $('manage').hidden=x.source!=='teamctl';
  $('pin').hidden=x.source!=='teamctl'||isArchived(x);
  $('pin').setAttribute('aria-pressed',String(x.shelf==='pinned'));
  $('pin').title=x.shelf==='pinned'?'取消置顶':'置顶会话';
  $('pin').setAttribute('aria-label',$('pin').title);
  const permission=x.source==='live'?'仅查看':modes[x.permission]||x.permission;
  $('mode').replaceChildren(icon('shield'),permission);
  $('mode').className=x.worker==='codex'&&['default','danger-full-access'].includes(x.permission)?'warn':'';
  $('mode').title=$('mode').className?'可能拥有完全访问权限，请核对任务范围':permission;
  const facts=$('facts'),group=node('div','factsGroup');
  const rows=[['执行器',engines[x.worker]],['权限',permission],['费用',money(x.cost_usd)],['创建时间',stamp(x.created_at,'full')],['记录来源',x.has_log?'会话日志':'任务记录']];
  if(x.source==='teamctl') rows.unshift(['会话编号','#'+x.short_id]);
  if(x.team_id) rows.unshift(['主实例',teamTitle(x)],['主实例编号','#'+x.team_code]);
  if(x.orchestrator) rows.push(['本轮派发方',engines[x.orchestrator]]);
  for(const [key,val] of rows){
    const row=node('div','factsRow');row.append(node('span','',key),node('b','',val));group.append(row);
  }
  facts.replaceChildren(group);
  const ids=node('div','factsGroup');
  for(const [key,val] of [['主会话 ID',!x.is_main&&x.team_id?.split(':')[1]],['会话 ID',x.session_id],['最近任务',x.latest_job],['工作目录',x.cwd]]){
    if(!val) continue;
    const f=node('div','field'),b=copyButton(val,'复制'+key);
    b.title=val;b.className='';b.prepend(node('span',key==='工作目录'?'path':'',val));
    f.append(node('span','',key),b);ids.append(f);
  }
  facts.append(ids);
  if(x.source==='teamctl'){
    const h=node('div','feedbackTitle');h.append(icon('feedback'),'协作反馈');
    facts.append(h,node('p','feedbackText',x.feedback||(x.feedback_protocol===false?'本轮未启用反馈':active(x)?'等待任务完成…':'本轮没有附加反馈')));
  }
}
function composer(){
  const x=current;
  if(!x) return;
  const busy=active(x)||sending.has(x.id);
  const readonly=x.source==='live'||(!x.can_send&&!busy);
  $('readonly').hidden=!readonly;$('composer').hidden=readonly;
  $('readonly').textContent=x.source==='live'?(x.worker==='codex'?'仅显示对话消息，请在原 Codex 会话中继续。':'这是外部会话，请在对应终端中继续。'):'缺少会话 ID，无法续聊。可以新建任务重试。';
  $('message').disabled=readonly;
  $('message').placeholder=busy?'任务执行中，可以先写下一条消息…':'发送消息，继续这个任务…';
  $('send').disabled=!connected||!x.can_send||busy||!$('message').value.trim();
  $('pending').hidden=!busy;
  $('pending').textContent=x.status==='queued'?'任务已排队…':'正在等待执行结果…';
}
function select(x,open=false){
  if(open) document.body.classList.add('selected');
  if(current?.id!==x?.id){
    epoch++;
    stream={version:null,next:null,start:0,calls:new Map(),loading:false};
    $('events').replaceChildren();$('older').hidden=true;$('bottom').hidden=true;
    $('message').value=drafts.get(x?.id)||'';
    headerKey='';
  }
  current=x;
  $('pane').hidden=!x;$('empty').hidden=!!x;
  showDetails(inspect);
  updateList();renderHeader();composer();
  if(open) {pollEvents();$('list').querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest'});}
}
function drawEvent(ev,x,calls){
  const text=ev.text||'';
  if(ev.kind==='message'){
    const assistant=ev.role==='assistant',user=ev.sender?.startsWith('用户')||(x.is_main&&ev.role==='user'&&!ev.sender);
    const name=assistant?engines[x.worker]:user?'用户':ev.sender?.startsWith('主实例')?ev.sender:'未标注来源';
    const e=node('article','entry'),content=node('div'),by=node('div','by');
    by.append(node('b','',name),node('time','',stamp(ev.ts)),copyButton(text,'复制消息'));
    const match=assistant && x.feedback_protocol && text.match(/\n\s*FEEDBACK[:：][ \t]*([^\n]+)\s*$/i);
    content.append(by,markdown(match?text.slice(0,match.index):text));
    if(match){
      const feedback=node('details','inlineFeedback');
      feedback.append(node('summary','',match[1].trim()==='无'?'无额外反馈':'查看协作反馈'),node('p','',match[1]));
      if(match[1].trim()!=='无') content.append(feedback);
    }
    e.append(avatar(assistant?x.worker:user?'user':'main'),content);
    return e;
  }
  if(ev.kind==='error') return node('div','fail',text);
  if(ev.kind==='tool_result'&&ev.id&&calls.has(ev.id)){
    const {details,status}=calls.get(ev.id);
    status.className=ev.is_error?'error':'ok';
    status.replaceChildren(icon(ev.is_error?'close':'check'));
    status.title=ev.is_error?'调用失败':'已返回结果';
    details.append(node('pre','',text||'（无输出）'));calls.delete(ev.id);
    return null;
  }
  const details=node('details','log'),line=node('summary'),status=node('i');
  const thought=ev.kind==='thinking',body=ev.input||text;
  line.append(icon(thought?'thought':'terminal'),node('b','',thought?'思考摘要':ev.tool||'工具结果'),
              node('span','',body.slice(0,150).replace(/\s+/g,' ')),status,icon('down'));
  details.append(line,node('pre','',body));
  if(ev.kind==='tool_call'&&ev.id) calls.set(ev.id,{details,status});
  return details;
}
const scroller=$('scroll');
function nearBottom(){return scroller.scrollHeight-scroller.scrollTop-scroller.clientHeight<85;}
function bottom(){scroller.scrollTop=scroller.scrollHeight;}
$('bottom').onclick=bottom;
scroller.onscroll=()=>$('bottom').hidden=nearBottom();
async function pollEvents(older=false){
  const x=current,s=stream,token=epoch;
  if(!x||s.loading) return;
  s.loading=true;
  try {
    const q=new URLSearchParams({id:x.id});
    if(s.version) q.set('version',s.version);
    if(older) q.set('before',s.start);
    else if(s.next!=null) q.set('after',s.next);
    const data=await api('/api/events?'+q);
    if(token!==epoch) return;
    const first=s.next==null||data.reset, stick=nearBottom()||first;
    const oldHeight=scroller.scrollHeight;
    const root=$('events');
    if(first){root.replaceChildren();s.calls.clear();}
    s.version=data.version;
    if(first||older) s.start=data.start;
    if(first||!older) s.next=data.next;
    $('older').hidden=s.start===0;
    if(data.events.length) root.querySelector('.emptyLog')?.remove();
    const frag=document.createDocumentFragment();
    for(const ev of data.events){
      const entry=drawEvent(ev,x,s.calls);
      if(entry) frag.append(entry);
    }
    if(older&&!first){root.prepend(frag);scroller.scrollTop+=scroller.scrollHeight-oldHeight;}
    else {root.append(frag);if(stick) bottom();}
    if(!root.children.length&&!active(x)) root.append(node('p','note emptyLog','暂无对话记录'));
  } catch(err){
    if(token===epoch&&err.status!==404) connection(false);
  } finally{s.loading=false;}
}
$('older').onclick=()=>pollEvents(true);
function connection(ok){
  connected=ok;
  $('connection').textContent=ok?'本机已连接':'连接中断，正在重试';
  $('connection').className=ok?'ok':'bad';
  $('new').disabled=$('start').disabled=!ok;
  composer();
}
// 单轮请求完成后再安排下次刷新，避免网络慢时叠加轮询。
let refreshing=false,timer,again=false;
async function refresh(){
  if(refreshing){again=true;return;}
  refreshing=true;
  clearTimeout(timer);
  try {
    const data=await api('/api/instances');
    items=data.instances;
    updateGroups();
    const requested=selectedJob&&items.find(i=>i.latest_job===selectedJob||i.first_job===selectedJob);
    const same=items.find(i=>i.id===current?.id)||(current?.first_job&&items.find(i=>i.first_job===current.first_job));
    if(same&&current&&isArchived(current)&&!isArchived(same)&&archived) archived=false;
    if(same&&current&&current.id!==same.id&&drafts.has(current.id)){
      drafts.set(same.id,drafts.get(current.id));
      drafts.delete(current.id);
    }
    const next=requested||same||scopeItems()[0]||items[0]||null;
    if(next&&!same&&!requested&&isArchived(next)&&!scopeItems().length) archived=true;
    if(current&&!same&&!requested&&next) notify('原会话已离线，已切换会话');
    if(requested){selectedJob='';archived=false;setCollapsed(teamKey(requested),false);if(!inGroup(requested)) $('groupFilter').value='';$('query').value='';setFilter('all');}
    connection(true);
    if(!current&&next&&mobile.matches) document.body.classList.remove('selected');
    select(next,!!requested);
    await pollEvents();
  } catch{connection(false);}
  finally{
    refreshing=false;
    timer=setTimeout(refresh,again?0:document.hidden?6500:items.some(active)?850:2200);
    again=false;
  }
}
$('refresh').onclick=refresh;
document.addEventListener('visibilitychange',()=>{if(!document.hidden) refresh();});
$('message').oninput=()=>{if(current) drafts.set(current.id,$('message').value);composer();};
$('message').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
    e.preventDefault();if(!$('send').disabled) send();
  }
};
async function send(){
  if($('send').disabled) return;
  const x=current,text=$('message').value;
  sending.add(x.id);composer();
  try{
    await api('/api/send',{id:x.id,job:x.latest_job,text});
    if(drafts.get(x.id)===text){
      drafts.delete(x.id);
      if(current?.id===x.id){$('message').value='';bottom();}
    }
    notify('续聊任务已提交');
    await refresh();
  } catch(err){notify(err.status?err.message:'提交状态未知，请先检查任务列表');}
  finally{sending.delete(x.id);composer();}
}
$('send').onclick=send;
async function organize(x,changes){
  const updated=await api('/api/organize',{job:x.latest_job,...changes});
  if(current?.first_job===x.first_job){
    if(!inGroup(updated)) $('groupFilter').value='';
    if(isArchived(updated)!==archived){
      const other=scopeItems().find(i=>i.first_job!==x.first_job);
      if(other) select(other);
      else archived=isArchived(updated);
      document.body.classList.remove('selected');
    }
  }
  await refresh();
}
$('pin').onclick=async()=>{
  const x=current,pinned=x.shelf==='pinned';
  $('pin').disabled=true;
  try{await organize(x,{shelf:pinned?'recent':'pinned'});notify(pinned?'已取消置顶':'已置顶');}
  catch(e){notify(e.message);}
  finally{$('pin').disabled=false;}
};
$('manage').onclick=()=>{
  editing=current;
  $('editName').value=editing.title;
  $('editName').placeholder=editing.original_title;
  $('editOwner').textContent=editing.team_id?'归属 '+[editing.team_name,ownerText(editing)].filter(Boolean).join(' · '):'独立会话';
  $('editShelf').value=editing.shelf;
  $('editShelf').querySelector('[value=archived]').disabled=active(editing);
  $('editError').textContent='';
  $('editHint').textContent=active(editing)?'任务执行中，结束后即可归档。':'归档保留历史和工作目录。下次续聊时自动回到最近会话。';
  organizer.showModal();
};
$('editCancel').onclick=$('editClose').onclick=()=>organizer.close();
$('editForm').onsubmit=async e=>{
  e.preventDefault();
  if($('editSave').disabled) return;
  const changes={};
  for(const [key,id,old] of [['name','editName',editing.title],['shelf','editShelf',editing.shelf]]){
    if($(id).value.trim()!==old) changes[key]=$(id).value.trim();
  }
  if(!Object.keys(changes).length){organizer.close();return;}
  $('editSave').disabled=true;
  try{await organize(editing,changes);organizer.close();notify('会话已更新');}
  catch(err){$('editError').textContent=err.message;}
  finally{$('editSave').disabled=false;}
};
const form=$('form'),dialog=$('dialog');
function permissions(){
  const options=form.elements.worker.value==='cc'?['plan','acceptEdits']:['default','read-only','workspace-write'];
  $('permission').replaceChildren(...options.map(v=>new Option(modes[v]+' · '+v,v)));
  hint();
}
function hint(){
  const value=$('permission').value;
  $('hint').className=value==='default'?'warn':'';
  $('hint').textContent={
    default:'可能拥有完全访问权限。请明确可修改的路径和禁止项。',
    plan:'先分析和规划。需要修改文件时请选择允许编辑。',
    acceptEdits:'允许编辑文件，请在任务中限定修改范围。',
    'read-only':'请求只读沙箱，部分命令可能无法执行。',
    'workspace-write':'在任务工作目录内写入。实际能力受本机策略限制。'
  }[value];
}
$('permission').onchange=hint;
form.querySelectorAll('input[name=worker]').forEach(i=>i.onchange=permissions);
$('new').onclick=$('start').onclick=()=>{dialog.showModal();$('task').focus();};
$('dismiss').onclick=$('cancel').onclick=()=>dialog.close();
form.onsubmit=async e=>{
  e.preventDefault();
  if($('submit').disabled) return;
  const worker=form.elements.worker.value;
  const data={worker,name:$('name').value,task:$('task').value,feedback:$('feedback').checked};
  data[worker==='cc'?'mode':'sandbox']=$('permission').value;
  if(!data.task.trim()){$('formError').textContent='请填写任务描述';return;}
  $('submit').disabled=true;$('formError').textContent='';
  try{
    const r=await api('/api/delegate',data);
    selectedJob=r.job;
    dialog.close();form.reset();permissions();notify('任务已派发');refresh();
  }catch(err){$('formError').textContent=err.status?err.message:'提交状态未知，请先检查任务列表';}
  finally{$('submit').disabled=false;}
};
document.addEventListener('keydown',e=>{
  if(dialog.open||organizer.open||e.isComposing||e.ctrlKey||e.metaKey||e.altKey) return;
  if(e.key==='Escape'&&inspect&&compact.matches) showDetails(false);
  if(e.key==='/'&&!['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName)){
    e.preventDefault();document.body.classList.remove('selected');$('query').focus();
  }
});
permissions();refresh();
