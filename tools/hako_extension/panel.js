import {backupHeader, backupBody, chapterNumber, matches, publication, secureImage, textMatches, importRows, seriesUrl, planPosts} from './shared.js';

const $ = selector => document.querySelector(selector);
const el = (tag, text) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return node;
};
const paths = {
  book: 'M12 6Q8 3 2 5v15q6-2 10 1 4-3 10-1V5q-6-2-10 1v15',
  down: 'm6 9 6 6 6-6', next: 'm9 6 6 6-6 6',
  upload: 'M12 15V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3',
  pen: 'M4 16 16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4',
  file: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zm0 0v6h6M8 12h8m-8 4h6',
  range: 'M8 4H4v16h4m8 0h4V4h-4M9 9h6m-6 6h6',
  gear: 'm10 2-.7 2.5-2 .9-2.4-.8-2.1 3.6 1.9 1.9v3.8l-1.9 1.9 2.1 3.6 2.4-.8 2 .9.7 2.5h4l.7-2.5 2-.9 2.4.8 2.1-3.6-1.9-1.9v-3.8l1.9-1.9-2.1-3.6-2.4.8-2-.9L14 2ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  warning: 'M10.3 4a2 2 0 0 1 3.4 0L22 18a2 2 0 0 1-1.7 3H3.7A2 2 0 0 1 2 18ZM12 10v4m0 3v.1',
  filter: 'M3 5h18l-7 8v5l-4 2v-7z',
  image: 'M3 3h18v18H3zM3 17l5-5 4 4 4-4 5 5M16 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0'
};
for (const icon of document.querySelectorAll('[data-icon]')) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', paths[icon.dataset.icon]);
  for (const [name, value] of Object.entries({viewBox: '0 0 24 24', fill: 'none',
    stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'})) {
    svg.setAttribute(name, value);
  }
  icon.setAttribute('aria-hidden', 'true');
  svg.append(path);
  icon.append(svg);
}

let rows = [], volumes = [], tab = 'publish', scroll = 0;
const list = $('#rows'), filter = $('#filter'), primary = $('#primary');
const visible = row => matches(row, filter.value);
const buttons = [...document.querySelectorAll('nav button')];
const toggles = ['settings', 'story', 'pick', 'image', 'find', 'remove', 'paste'].map(id => $('#' + id));
function toggle(button, open) {
  document.getElementById(button.getAttribute('aria-controls')).hidden = !open;
  button.setAttribute('aria-expanded', String(open));
}
for (const button of toggles) {
  button.onclick = () => {
    const open = button.getAttribute('aria-expanded') !== 'true';
    toggles.forEach(other => toggle(other, open && button === other));
    if (open && button.id === 'image') setGap(0);
    if (open && button.id === 'find') { findText(); $('#query').focus(); }
    if (open && button.id === 'paste') $('#draft').focus();
    if (open && button.id === 'remove' && active) {
      $('#oneReason').value='N/A';
      $('#deleteQuestion').textContent = 'Xóa “' + active.title + '” trong ' + label(active.volume) + '?';
      $('#cancelDelete').focus();
    }
    if (open && button.id === 'pick') {
      estimate();
      $('#from').focus();
    }
  };
}
function closeTools(restore = false) {
  for (const t of toggles) {
    if (restore && t.getAttribute('aria-expanded') === 'true') t.focus();
    toggle(t, false);
  }
  $('#create').hidden = true;
}
const guide=$('#guide');
let opener;
for(const link of document.querySelectorAll('[data-help]')) link.onclick=()=>{
  if(!guide.open){
    opener=link;
    guide.showModal();
  }
  const target=link.dataset.help;
  if(target==='top') $('#guideBody').scrollTop=0;
  else {
    const section=document.getElementById(target);
    if(section.matches('details')) section.open=true;
    section.querySelector('summary,button').focus({preventScroll:true});
    section.scrollIntoView({block:'start'});
  }
};
$('#guideClose').onclick=()=>guide.close();
guide.onclose=()=>{
  (opener?.getClientRects().length?opener:$('#guideOpen')).focus({preventScroll:true});
  if(!active && drawer.hidden) connect();
};
for(const button of guide.querySelectorAll('.copy')){
  let timer;
  button.onclick=async()=>{
    const text=button.previousElementSibling, status=button.nextElementSibling;
    clearTimeout(timer);
    status.textContent='';
    try {
      await navigator.clipboard.writeText(text.textContent);
      button.textContent='Đã chép';
      timer=setTimeout(()=>button.textContent='Sao chép',1800);
    } catch {
      button.textContent='Sao chép';
      window.getSelection().selectAllChildren(text);
      status.textContent='Chrome chưa cho sao chép. Nhấn Ctrl+C để chép câu đã chọn.';
    }
  };
}
document.addEventListener('keydown', event => {
  if(guide.open) return;
  if (event.key === 'Escape') closeTools(true);
});
const dark = matchMedia('(prefers-color-scheme: dark)');
function setTheme(value) {
  $('#theme').value = value;
  document.documentElement.dataset.theme = value === 'auto' ? (dark.matches ? 'dark' : 'light') : value;
}
dark.onchange = () => setTheme($('#theme').value);
setTheme('auto');
const local = globalThis.chrome?.storage?.local;
local?.get('theme').then(({theme}) => { if (theme) setTheme(theme); });
$('#theme').onchange = event => {
  setTheme(event.target.value);
  local?.set({theme: event.target.value});
};
for (const button of buttons) {
  button.onclick = () => {
    if (tab === 'publish') scroll = list.scrollTop;
    closeTools();
    tab = button.getAttribute('aria-controls');
    if (tab !== 'backup') $('#download').hidden = true;
    for (const other of buttons) {
      other.removeAttribute('aria-current');
      document.getElementById(other.getAttribute('aria-controls')).hidden = other !== button;
    }
    button.setAttribute('aria-current', 'page');
    if (tab === 'publish') list.scrollTop = scroll;
    if(tab==='edit') chapters(); else $('#selection').hidden=true;
    update();
  };
}
const label = id => volumes.find(v => v.id === id)?.name;
const volumeOption = v => new Option(v.name + ' (' + v.count + ')', v.id);
function options(select, defaultId) {
  select.replaceChildren(...volumes.map(volumeOption));
  if (select.id === 'volume') {
    if (!volumes.length) select.append(new Option('Chọn tập', ''));
    select.append(new Option('+ Tạo tập mới', 'new'));
  }
  select.value = defaultId;
}
function renderRow(row) {
  const line = el('div');
  line.className = 'row';
  const box = el('input'), name = el('label'), num = el('span', row.number);
  num.className = 'num';
  box.type = 'checkbox';
  box.disabled = !!(row.confirmed || row.pending);
  box.checked = row.selected && !box.disabled;
  box.onchange = () => {
    row.selected = box.checked;
    if (!visible(row)) {
      (line.nextElementSibling?.querySelector('input') || filter).focus();
      line.remove();
      if (!list.children.length) renderRows();
    }
    update();
  };
  const title = el('span', row.title);
  if (!row.volume && !row.confirmed) title.append(el('small', 'Chưa chọn tập · chỉ đổi chương ' + row.number));
  name.append(box, num, title);
  line.append(name);
  if (row.confirmed) line.append(el('small', 'Đã đăng'));
  else if (row.pending) {
    line.classList.add('issue');
    line.append(el('small', 'Đang gửi dở'));
  } else if (!row.volume || row.volume !== $('#volume').value) {
    const choose = el('select');
    const group = el('optgroup');
    group.label = 'Chọn tập cho riêng chương ' + row.number;
    group.append(...volumes.map(volumeOption));
    choose.append(group);
    choose.value = row.volume;
    choose.setAttribute('aria-label', group.label);
    if (!row.volume) {
      line.classList.add('issue');
      const prompt = new Option('Chọn tập', '', true, true);
      prompt.disabled = prompt.hidden = true;
      choose.prepend(prompt);
      choose.value = '';
    }
    choose.onchange = () => {
      row.volume = choose.value;
      row.assigned = true;
      renderRows();
      if (visible(row)) list.children[rows.filter(visible).indexOf(row)].querySelector('input').focus({preventScroll: true});
      else filter.focus();
      update();
    };
    line.append(choose);
  }
  return line;
}
function renderRows() {
  const shown = rows.filter(visible);
  list.replaceChildren(...shown.map(renderRow));
  if (shown.length) return;
  const cleared = filter.value === 'issues';
  const text = el('p', cleared ? 'Đã xử lý hết chương vướng.' : 'Không có chương phù hợp.');
  const count = rows.filter(r => r.selected && !r.confirmed).length;
  if (cleared && count) {
    const review = el('button', 'Xem ' + count + ' chương đã chọn');
    review.onclick = () => $('#selected').click();
    text.append(review);
  }
  list.append(text);
}
function jump(row) {
  if (!visible(row)) filter.value = 'all';
  renderRows();
  const line = list.children[rows.filter(visible).indexOf(row)];
  line.scrollIntoView({block: 'center'});
  line.querySelector('select, label + button')?.focus({preventScroll:true});
  update();
}
function estimate() {
  const from = $('#from').valueAsNumber, to = $('#to').valueAsNumber;
  const extra = rows.filter(r => !r.confirmed && !r.pending && !r.selected && r.number >= from && r.number <= to);
  const hidden = extra.filter(r => !visible(r)).length;
  $('#estimate').textContent = from > to ? 'Số cuối phải bằng hoặc lớn hơn số đầu.' :
    'Thêm ' + extra.length + ' chương · ' + hidden + ' đang ẩn';
  $('#add').disabled = !extra.length;
  return extra;
}
function addRows(items) {
  for (const item of items) item.selected = true;
  toggle($('#pick'), false);
  $('#pick').focus();
  renderRows();
  update();
}
$('#range form').oninput = estimate;
$('#range form').onsubmit = event => { event.preventDefault(); addRows(estimate()); };
$('#all').onclick = () => addRows(rows.filter(r => !r.confirmed && !r.pending));
$('#clear').onclick = () => {
  for (const row of rows) row.selected = false;
  if (filter.value === 'selected') filter.value = 'all';
  addRows([]);
};
$('#volume').onchange = event => {
  if (event.target.value === 'new') {
    event.target.value = current.volume;
    $('#create').hidden = false;
    $('#newVolume').focus();
    return;
  }
  current.volume = event.target.value;
  for (const r of rows) if (!r.assigned && !r.confirmed && !r.pending) r.volume = current.volume;
  renderRows();
  update();
};
filter.onchange = () => { renderRows(); list.scrollTop = 0; update(); };
$('#selected').onclick = $('#hiddenCount').onclick = () => {
  filter.value = 'selected';
  filter.onchange();
  filter.focus();
};
function update() {
  $('#notice').hidden = true;
  const loading = tab === 'publish' && (!rows.length || !$('#intake').hidden);
  $('#summary').hidden = tab !== 'publish' || loading;
  $('footer').hidden = loading && $('#progress').hidden;
  primary.hidden = loading;
  primary.disabled = false;
  if (tab === 'edit') {
    primary.hidden=!active;primary.textContent = 'Lưu thay đổi';
    primary.disabled = !active || !$('#editTitle').value.trim();
    return;
  }
  if (tab === 'backup') {
    const available = volumes.filter(v => v.count > 0);
    const chosen = selectedBooks();
    const count = chosen.length;
    $('#every').disabled = !available.length;
    $('#every').checked = count > 0 && count === available.length;
    $('#every').indeterminate = count > 0 && count < available.length;
    primary.disabled = !count;
    const chapters = chosen.reduce((sum, v) => sum + v.count, 0);
    primary.textContent = count ? 'Tải ' + count + ' tập (' + chapters + ' chương) · 1 tệp TXT' : 'Chọn tập để tải';
    return;
  }
  const {chosen, ready, first, counts, waiting} = publication(rows);
  const hidden = chosen.filter(r => !visible(r)).length;
  const group = chosen.filter(r=>visible(r) && !r.pending);
  const dest = $('#destination');
  $('#moveGroup').hidden = !group.length || volumes.length<2;
  const describe = () => {
    $('#moveVisible').textContent = 'Chuyển ' + group.length + ' chương đang hiện sang ' + label(dest.value);
  };
  dest.onchange = describe;
  describe();
  $('#moveVisible').onclick = () => {
    for (const r of group) { r.volume = dest.value; r.assigned = true; }
    $('#moveGroup').open = false;
    renderRows();
    update();
  };
  $('#selected').textContent = 'Đã chọn ' + chosen.length + ' chương';
  $('#selected').disabled = $('#clear').hidden = !chosen.length;
  const spans = [];
  for (const {number} of chosen) {
    const last = spans.at(-1);
    if (last && last.end + 1 === number) last.end = number;
    else spans.push({start: number, end: number});
  }
  const ranges = spans.map(({start, end}) => start === end ? start : start + '-' + end).join(', ');
  $('#clear').textContent = 'Bỏ chọn (' + chosen.length + ')';
  $('#intervals').textContent = $('#intervals').title = ranges;
  $('#intervals').hidden = !!hidden;
  $('#hiddenCount').hidden = !hidden;
  $('#hiddenCount').textContent = hidden + ' đang ẩn · Xem';
  $('#waiting').hidden = !waiting;
  $('#waiting span').textContent = first ? waiting + ' chương từ ' + first.number +
    (first.pending ? ' chờ gửi tiếp' : ' chờ chọn tập') : '';
  $('#waiting').onclick = () => jump(first);
  $('#add').textContent = chosen.length ? 'Chọn thêm' : 'Chọn';
  if (!$('#range').hidden) estimate();
  $('#destinations').textContent = counts.size > 1 ?
    [...counts].map(([id,n]) => label(id) + ': ' + n).join(' · ') : '';
  primary.disabled = running || !chosen.length;
  primary.textContent = ready.length ? 'Đăng ' + ready.length + ' chương' +
    (counts.size === 1 ? ' vào ' + label(ready[0].volume) : '') :
    first ? (first.pending ? 'Kiểm tra chương ' : 'Chọn tập cho chương ') + first.number : 'Chọn chương để đăng';
}

let current, active, catalog = [], revision = 0, running = false, lookupTimer;
function selectedBooks() {
  const selected = new Set([...document.querySelectorAll('#volumes input:enabled:checked')].map(b => b.value));
  return volumes.filter(v => v.count > 0 && selected.has(v.id));
}
const picked=new Set(), drawer=$('#drawer'), manager=$('#manager');
let onlyPicked=false, listTop=0, managerEpoch=0;
function btn(title,fn,css=''){
  const button=el('button',title);
  button.className=css;
  button.onclick=()=>handle(async()=>fn(button));
  return button;
}
function line(...nodes){
  const box=el('div'); box.className='line';box.append(...nodes);return box;
}
function field(name,value='',type='text'){
  const node=el('input'); node.type=type;node.value=value;node.placeholder=name;
  node.setAttribute('aria-label',name);return node;
}
function openDrawer(title,back=returnList){
  if(!manager.hidden) listTop=$('#edit').scrollTop;
  managerEpoch++;
  manager.hidden=$('#amend').hidden=$('#selection').hidden=true;
  drawer.hidden=false;
  drawer.replaceChildren(btn('← '+(back===returnList?'Danh sách chương':'Quay lại'),back),el('h1',title));
  $('#edit').scrollTop=0;
}
function returnList(){
  editToken++;managerEpoch++;active=null;
  drawer.hidden=$('#editor').hidden=true;
  manager.hidden=$('#amend').hidden=false;
  closeTools(); chapters(); update(); $('#edit').scrollTop=listTop;
}
$('#back').onclick=returnList;
function scopeRows(){
  const vol=$('#editVolume').value;
  return catalog.filter(c=>!vol||c.volume===vol);
}
function chapters(){
  const term=$('#lookup').value.trim().normalize().toLocaleLowerCase('vi');
  const scope=scopeRows();
  const view=onlyPicked?catalog.filter(c=>picked.has(c.id)):scope.filter(c=>c.title.normalize().toLocaleLowerCase('vi').includes(term));
  const all=view.length && view.every(c=>picked.has(c.id));
  const choose=(items,on=true)=>{for(const c of items) on?picked.add(c.id):picked.delete(c.id);chapters();};
  $('#books').textContent='Các tập ('+volumes.length+')';
  const bar=$('#choices');bar.replaceChildren();
  if(onlyPicked) bar.append(btn('← Bỏ lọc đã chọn',()=>{onlyPicked=false;chapters();}));
  else {
    bar.append(btn($('#editVolume').value?'Chọn cả tập':'Chọn tất cả',()=>choose(scope)));
    if(term) bar.append(btn((all?'Bỏ ':'Chọn ')+view.length+' kết quả',()=>choose(view,!all)));
    if($('#editVolume').value && scope.length>1) bar.append(btn('Sắp xếp',()=>sortList(scope,$('#editVolume').value)));
  }
  const box=$('#chapList');box.replaceChildren();
  for(const c of view){
    const tick=field(c.title,c.id,'checkbox');tick.checked=picked.has(c.id);
    tick.onchange=()=>{tick.checked?picked.add(c.id):picked.delete(c.id);selection(view);};
    const title=(!$('#editVolume').value||onlyPicked?label(c.volume)+' · ':'')+c.title;
    box.append(line(tick,btn(title,()=>showChapter(c))));
  }
  if(!view.length) box.append(el('small',scope.length?'Không có kết quả.':'Tập chưa có chương.'));
  selection(view);
}
function selection(view){
  const box=$('#selection');
  box.hidden=tab!=='edit'||manager.hidden||!picked.size;
  const items=catalog.filter(c=>picked.has(c.id));
  const hidden=items.length-view.filter(c=>picked.has(c.id)).length;
  box.replaceChildren(line(btn('Đã chọn '+items.length+(hidden?' · '+hidden+' đang ẩn':'')+' · Xem',()=>{onlyPicked=true;chapters();}),
    btn('Bỏ chọn',()=>{picked.clear();onlyPicked=false;chapters();})),
    line(btn('Chuyển tập',()=>transfer(items)),btn('Tìm và thay',()=>findMany(items)),btn('Xóa '+items.length,()=>deleteMany(items,hidden),'danger')));
}
$('#lookup').oninput=$('#editVolume').onchange=()=>{onlyPicked=false;chapters();};
$('#rangePick').onclick=()=>{
  const scope=scopeRows();
  openDrawer('Chọn dải · '+(label($('#editVolume').value)||'Tất cả các tập'));
  const a=field('Từ','','number'),z=field('Đến','','number'),mode=el('select');
  mode.append(new Option('Theo số chương','num'),new Option('Theo vị trí trong danh sách gốc','pos'));
  drawer.append(mode,line(a,z),btn('Chọn thêm',()=>{
    if(!a.value||!z.value||+a.value<0||+z.value<+a.value) throw Error('Kiểm tra dải đã nhập.');
    scope.forEach((r,i)=>{
      const num=mode.value==='num'?chapterNumber(r.title):i+1;
      if(num!=null&&num>=+a.value&&num<=+z.value) picked.add(r.id);
    });onlyPicked=false;returnList();
  },'secondary'));
};
function shortRows(items){return items.map(({id,volume,title})=>({id,volume,title}));}
async function syncCatalog(state){
  if(!current || state.id!==current.id || current.domain!==state.domain) return;
  const top=$('#edit').scrollTop;
  Object.assign(current,state);
  catalog=state.catalog;volumes=state.volumes;
  for(const cid of picked) if(!catalog.some(c=>c.id===cid)) picked.delete(cid);
  for(const row of rows){
    if(!volumes.some(v=>v.id===row.volume)) row.volume='';
    row.confirmed=catalog.some(c=>c.volume===row.volume && c.title.normalize()===row.title.normalize());
  }
  refreshBooks($('#volume').value);
  $('#emptyCreate').hidden=!!volumes.length;
  chapters();renderRows();update();$('#edit').scrollTop=top;
}
async function submit(job){
  if(running) throw Error('Đang thực hiện. Xem tiến độ bên dưới.');
  if(job.items===amendments) job.skippedOnRead=$('#changes details')?.querySelectorAll('p').length || 0;
  const result=await request('admin',{pace:chosenPace(),...job});
  await finishAdmin(job,result);
}
async function finishAdmin(job,result){
  if(result.status==='complete' && !(job.kind==='bulk' && result.skipped && (active || result.done===0))){
    if(job.kind!=='bulk'||!active){picked.clear();onlyPicked=false;}
    const skipped=job.skippedOnRead && $('#changes details:not([hidden])');
    resetChanges();
    if(skipped){
      $('#changes').append(skipped);
      $('#amend').open=true;
    }
    returnList();
  }
  await syncCatalog(await request('inventory'));
  if(job.skippedOnRead && result.status==='complete'){
    $('#amend').scrollTop=0;
    $('#amend').scrollIntoView({block:'nearest'});
  }
  if($('#progress').hidden || !$('#progress span').textContent.startsWith(result.message))
    notice(adminMessage(result.message,job.skippedOnRead,result.status));
}
function adminMessage(message,skipped,status){
  return skipped && status==='complete' ? message+' Bỏ qua '+skipped+' mục khi đọc tệp.' : message;
}
const deletionNotice='Lưu ý: Khi xóa chương đã đăng hơn 1 ngày, Hako sẽ gửi yêu cầu đến Ban Quản Trị.';
$('#oneNotice').textContent=deletionNotice;
function reasonField(count){
  const input=field('Lý do xóa','N/A'); input.maxLength=250;
  if(count) drawer.append(el('small',deletionNotice+(count>1?' Không nên xóa quá nhiều chương cùng lúc vì mỗi chương có thể tạo một yêu cầu riêng. Muốn xóa cả tập, chọn Các tập → Xóa.':'')));
  const label=el('label','Lý do xóa');
  label.append(input);
  drawer.append(label);
  return input;
}
function reviewItems(items,hidden){
  const list=el('details');
  list.append(el('summary',items.length+' chương'+(hidden?' · '+hidden+' đang ẩn':'')+' · Xem danh sách'));
  const groups=new Map();
  for(const c of items){
    if(!groups.has(c.volume)) groups.set(c.volume,[]);
    groups.get(c.volume).push(c);
    list.append(el('p',label(c.volume)+' · '+c.title));
  }
  for(const [vol,group] of groups){
    const spans=[];
    for(const r of group){
      const n=chapterNumber(r.title),last=spans.at(-1);
      if(n!=null&&last?.end===n-1) last.end=n;
      else spans.push({start:n,end:n,title:r.title});
    }
    drawer.append(el('small',label(vol)+' · '+(spans.every(s=>s.start!=null)?'Chương ':'')+spans.map(s=>s.start==null?s.title:s.start===s.end?s.start:s.start+'-'+s.end).join(', ')));
  }
  drawer.append(list);
}
function deleteMany(items,hidden){
  openDrawer('Xóa chương · '+current.title);
  reviewItems(items,hidden);
  const reason=reasonField(items.length),keep=btn('Giữ lại',returnList);
  drawer.append(line(keep,btn('Xóa '+items.length+' chương',()=>submit({kind:'delete',items:shortRows(items),reason:reason.value.trim()||'N/A'}),'danger')));
  keep.focus();
}
function createHere(after){
  const name=field('Tên tập mới');
  return line(name,btn('+ Tạo tập mới',async()=>{
    if(!name.value.trim()) throw Error('Nhập tên tập.');
    const v=await request('createBook',{name:name.value.trim()});
    await syncCatalog(await request('inventory'));after(v);
  }));
}
function transfer(items,book){
  openDrawer(book?'Xóa '+book.name:'Chuyển '+items.length+' chương',book?books:returnList);
  const visible=new Set([...$('#chapList').querySelectorAll('input')].map(i=>i.value));
  reviewItems(items,book?0:items.filter(c=>!visible.has(c.id)).length);
  const dest=el('select');
  if(items.length){
    dest.append(new Option('Chọn tập đích',''),...volumes.filter(v=>v.id!==book?.id).map(volumeOption));
    dest.value='';
    drawer.append(dest,createHere(v=>{
      dest.append(volumeOption(v));
      dest.value=v.id;
      dest.onchange();
    }));
  }
  function run(move){
    if(move && !dest.value) throw Error('Chọn tập đích.');
    return submit({kind:move?'move':'delete',items:shortRows(items),book:book?.id,old:book?.name,
      reason:reason?.value.trim()||'N/A',dest:move?dest.value:''});
  }
  if(items.length) {
    const apply=btn('',()=>run(true),'secondary');
    dest.onchange=()=>{
      apply.disabled=!dest.value;
      apply.textContent='Chuyển '+items.length+' chương'+(dest.value?' sang '+label(dest.value):'')+(book?' rồi xóa tập':'');
    };
    dest.onchange();drawer.append(apply);
  }
  const reason=book?reasonField(0):null;
  const keep=btn(book?'Giữ lại':'Hủy',book?books:returnList);
  drawer.append(keep);
  if(book) drawer.append(btn(items.length?'Xóa cả tập và '+items.length+' chương':'Xóa tập trống',()=>run(false),'danger'));
  keep.focus();
}
function books(){
  openDrawer('Các tập ('+volumes.length+')');
  drawer.append(createHere(books));
  if(volumes.length>1) drawer.append(btn('Sắp xếp tập',()=>sortList(volumes)));
  for(const v of volumes){
    const card=el('div');card.className='card';
    card.append(el('strong',v.name+' · '+v.count+' chương'),line(
      btn('Mở',()=>{$('#editVolume').value=v.id;$('#lookup').value='';onlyPicked=false;returnList();}),
      btn('Đổi tên',()=>{
        const name=field('Tên tập',v.name);
        card.replaceChildren(name,line(btn('Hủy',books),btn('Lưu tên',()=>{
          if(!name.value.trim()) throw Error('Nhập tên tập.');
          return submit({kind:'rename',book:v.id,old:v.name,name:name.value.trim()});
        })));name.focus();
      }),btn('Xóa',()=>transfer(catalog.filter(c=>c.volume===v.id),v),'danger')));
    drawer.append(card);
  }
}
$('#books').onclick=books;
function sortList(source,book){
  const list=[...source],old=list.map(r=>r.id),area=el('div');
  openDrawer(book?'Xếp toàn bộ '+label(book):'Xếp các tập',book?returnList:books);
  const actions=line(btn('Đảo ngược',()=>{list.reverse();draw();}),btn('Lưu thứ tự',()=>submit({kind:'order',book,old,order:list.map(r=>r.id)}),'secondary'));
  if(book) actions.prepend(btn('Theo số chương',()=>{
    const sorted=list.filter(c=>chapterNumber(c.title)!=null).sort((a,b)=>chapterNumber(a.title)-chapterNumber(b.title));
    list.forEach((c,i)=>{if(chapterNumber(c.title)!=null) list[i]=sorted.shift();});draw();
  }));
  function move(i,j){ if(j>=0&&j<list.length){list.splice(j,0,list.splice(i,1)[0]);draw();} }
  function draw(){
    area.replaceChildren();
    list.forEach((r,i)=>{
      const pos=field('Vị trí',i+1,'number');pos.min=1;pos.max=list.length;pos.onchange=()=>move(i,Number(pos.value)-1);
      const node=line(pos,btn('↑',()=>move(i,i-1)),btn('↓',()=>move(i,i+1)));
      node.draggable=true;node.ondragstart=e=>e.dataTransfer.setData('text/plain',String(i));
      node.ondragover=e=>e.preventDefault();
      node.ondrop=e=>{e.preventDefault();move(Number(e.dataTransfer.getData('text/plain')),i);};
      node.prepend(el('span',r.title||r.name));area.append(node);
    });
    actions.lastChild.disabled=old.join()===list.map(r=>r.id).join();
  }
  drawer.append(actions,area);draw();
}
$('#every').onchange = event => {
  for (const box of document.querySelectorAll('#volumes input:enabled')) box.checked = event.target.checked;
  update();
};

function refreshBooks(id) {
  const selected = selectedBooks().map(v=>v.id);
  options($('#volume'),id);
  $('#destination').replaceChildren(...volumes.map(volumeOption));
  const editVolume = $('#editVolume').value, all=$('#editVolume').options.length && !editVolume;
  options($('#editVolume'), volumes.find(v=>v.id===editVolume)?.id || volumes.find(v => v.count)?.id || volumes[0]?.id || '');
  $('#editVolume').prepend(new Option('Tất cả các tập',''));if(all)$('#editVolume').value='';
  $('#volumes').replaceChildren(...volumes.map(v => {
    const item = el('label'), box = el('input');
    box.type = 'checkbox';
    box.value = v.id;
    box.disabled = !v.count;
    box.checked = v.count && selected.includes(v.id);
    box.onchange = update;
    item.append(box, v.name, el('small', v.count + ' chương'));
    return item;
  }));
}

export function openBook(book) {
  revision++;
  current = book;active=null;picked.clear();onlyPicked=false;manager.hidden=false;drawer.hidden=$('#editor').hidden=true;$('#amend').hidden=false;
  running = false;
  $('#progress').hidden = true;
  if (connection && local) local.get(jobKey()).then(data => {
    if (book === current) showProgress(data[jobKey()]);
  });
  $('#emptyCreate').hidden = !!book.volumes.length;
  $('#create').hidden = true;
  closeTools();
  $('#story').disabled = false;
  rows = book.rows;
  resetChanges();
  missingImages();
  volumes = book.volumes;
  $('#story span').textContent = book.title;
  $('#identity').textContent = book.domain + ' · Truyện ' + book.id;
  $('#filename').textContent = book.file;
  $('#total').textContent = rows.length + ' chương · ' + rows.filter(r => r.confirmed).length + ' đã đăng';
  refreshBooks(book.volume);
  filter.value = 'all';
  $('#intro').hidden = true;
  if (rows.length) $('.tools').after($('#create'));
  $('#workspace').hidden = !rows.length;
  $('#cancelLoad').hidden = !rows.length;
  $('#intake').hidden = !!rows.length;
  buttons.forEach(b => b.disabled = false);
  catalog = book.catalog || rows.filter(row => row.confirmed);
  $('#lookup').value = '';
  chapters();
  renderRows();
  update();
}
buttons.slice(1).forEach(b => b.disabled = true);

function notice(text) {
  $('footer').hidden = false;
  $('#notice').hidden = !text;
  $('#notice').textContent = text;
  primary.hidden = tab==='edit'&&!active || tab === 'publish' && (!rows.length || !$('#intake').hidden);
}
function handle(task) {
  const book = current;
  return task().catch(error => {
    if (book === current) notice(error.message);
  });
}
function serialize(body) {
  return Array.from(body.childNodes, n => n.outerHTML ?? escaped(n.textContent)).join('');
}
function escaped(text) {
  return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

let documentBody, blocks = [], replacing, hits = [], gap = 0, editToken = 0;
async function showChapter(row) {
  const token = ++editToken;
  listTop=$('#edit').scrollTop;
  active = null;
  closeTools();
  $('#editor').hidden = true;

  update();
  if (!row || tab !== 'edit') return;
  try {
    const source = row.body != null ? row : await request('editor', {id:row.id, volume:row.volume});
    if (token !== editToken || tab !== 'edit') return;
    active = {...row, ...source};notes={...source.notes};manager.hidden=$('#amend').hidden=$('#selection').hidden=true;$('#edit').scrollTop=0;
    $('#editTitle').value = active.heading || active.title;
    const markup = active.content ?? active.body.split(/\r?\n/).filter(s => s.trim())
      .map(s => '<p>' + escaped(s) + '</p>').join('');
    documentBody = new DOMParser().parseFromString(markup,'text/html').body;
    $('#editor').hidden = false;
    $('#query').value = $('#replacement').value = '';
    renderEditor();
    update();
  } catch (error) {
    if (token === editToken) notice(error.message);
  }
}
$('#editTitle').oninput = update;
$('#cancelDelete').onclick = () => closeTools(true);

let notes={}, nextNote=0;
const inline=$('#inline');
function notePositions(){
  return visibleParts(documentBody).flatMap(node=>[...node.data.matchAll(/\[note((?:new)?\d+)\]/gi)].map(m=>({node,key:m[1],at:m.index,length:m[0].length})));
}
function inlineBox(...nodes){
  inline.replaceChildren(...nodes,btn('Đóng',()=>{inline.hidden=true;}));
  inline.hidden=false;inline.scrollIntoView({block:'nearest'});
}
function updateNote(key,spot){
  const text=el('textarea'),positions=notePositions().filter(s=>s.key===key);
  text.value=notes[key]||'';
  const apply=btn('Sửa chú thích',()=>{
    if(!text.value.trim()||[...text.value].length>500) throw Error('Nhập từ 1 đến 500 ký tự.');
    notes[key]=text.value;renderEditor();
  });
  const drop=btn('Xóa hẳn chú thích',()=>{
    for(const p of positions.reverse())p.node.deleteData(p.at,p.length);
    delete notes[key];renderEditor();
  },'danger');
  const actions=line(apply,drop);
  if(spot)actions.prepend(btn('Gỡ tại đây',()=>{spot.node.deleteData(spot.at,spot.length);renderEditor();}));
  inlineBox(el('small',positions.length?'Sửa nội dung tại cả '+positions.length+' chỗ gắn.':'Chưa gắn vào câu nào.'),text,actions);
}
$('#noteList').onclick=()=>{
  const keys=Object.keys(notes);
  inlineBox(el('strong',keys.length+' chú thích'),...keys.map(k=>btn((notePositions().filter(s=>s.key===k).length||'Chưa gắn')+' · '+notes[k],()=>updateNote(k))));
};
function editText(node,start,end){
  const input=el('textarea');input.value=node.data.slice(start,end);
  const existing=el('select');existing.append(new Option('Tạo chú thích mới',''),...Object.keys(notes).map(k=>new Option(notes[k],k)));
  const text=field('Nội dung chú thích');
  existing.onchange=()=>{text.hidden=!!existing.value;};
  const apply=withNote=>{
    if(/\[note(?:new)?\d+\]/i.test(input.value)) throw Error('Dùng nút Gắn chú thích.');
    let value=input.value;
    if(withNote){
      if(!existing.value&&(!text.value.trim()||[...text.value].length>500)) throw Error('Nhập chú thích từ 1 đến 500 ký tự.');
      const k=existing.value||'new'+ ++nextNote;
      if(!existing.value)notes[k]=text.value;
      const at=input.selectionEnd;
      value=value.slice(0,at)+'[note'+k+']'+value.slice(at);
    }
    node.replaceData(start,end-start,value);renderEditor();
  };
  inlineBox(input,btn('Áp dụng chữ',()=>apply(false),'secondary'),el('small','Đặt con trỏ ở chỗ gắn chú thích.'),existing,text,btn('Gắn chú thích',()=>apply(true)));
  input.focus();
}
function renderEditor(){
  inline.hidden=true;
  blocks=[...documentBody.childNodes].filter(n=>n.nodeType===1 || (n.nodeType===3 && n.data.trim()));
  const paper=$('#body');paper.replaceChildren();
  if(!documentBody.textContent.trim() && !documentBody.querySelector('img')){
    paper.append(btn('Nhập nội dung chương',()=>{
      const p=documentBody.querySelector('p') || documentBody.appendChild(el('p'));
      const node=p.appendChild(document.createTextNode(''));
      editText(node,0,0);
    },'secondary'));
  }
  const options=[new Option('Đầu chương','0')];
  const spots=notePositions(),keys=[...new Set(spots.map(p=>p.key))];
  blocks.forEach((block,index)=>{
    const paragraph=el('p');
    function view(n,parent){
      if(n.nodeType===Node.TEXT_NODE){
        let start=0;
        const piece=end=>{
          const a=start;
          if(end>a)parent.append(btn(n.data.slice(a,end),()=>editText(n,a,end)));
        };
        for(const s of spots.filter(p=>p.node===n)){
          piece(s.at);
          parent.append(btn('CT '+(keys.indexOf(s.key)+1),()=>updateNote(s.key,s),'chip'));
          start=s.at+s.length;
        }
        piece(n.length);
      }else if(n.nodeName==='IMG'){
        const button=btn('',()=>setGap(index,n)),img=el('img');
        img.alt=n.alt||'Thay ảnh';img.referrerPolicy='no-referrer';
        try{img.src=secureImage(n.getAttribute('src'));button.append(img);}
        catch{button.textContent='Ảnh cũ · Bấm để thay hoặc gỡ';button.className='oldImage';}
        parent.append(button);
      }else if(n.nodeName==='BR') parent.append(el('br'));
      else if(!n.hidden && !['SCRIPT','STYLE'].includes(n.nodeName)){
        const child=el(['EM','STRONG','B','I'].includes(n.nodeName)?n.nodeName:'span');
        for(const c of n.childNodes) view(c,child);
        parent.append(child);
      }
    }
    view(block,paragraph);paper.append(paragraph);
    options.push(new Option(index+1===blocks.length?'Cuối chương':'Sau đoạn '+(index+1),String(index+1)));
  });
  $('#gap').replaceChildren(...options);
}
$('#dropImage').onclick=()=>{
  if(!replacing)return;
  const snapshot=documentBody.cloneNode(true);
  let parent=replacing.parentElement;
  replacing.remove();
  while(parent&&parent!==documentBody&&['P','A'].includes(parent.tagName)&&!parent.textContent.trim()&&!parent.querySelector('img,br,video,svg')){
    const old=parent;parent=old.parentElement;old.remove();
  }
  replacing=null;closeTools();renderEditor();
  inlineBox(el('span','Đã gỡ ảnh khỏi bản sửa.'),btn('Hoàn tác',()=>{documentBody=snapshot;renderEditor();}));
};
const paceMenu=$('#pace'), seconds=$('#seconds');
let savedPace=0;
function readPace(){
  if(paceMenu.value==='auto') return 0;
  if(paceMenu.value!=='custom') return Number(paceMenu.value);
  const raw=seconds.value.trim().replace(',','.');
  if(!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw) || !Number.isFinite(Number(raw)*1000)) return null;
  // Numeric 0 denotes adaptive in existing jobs. Manual zero is the string "0".
  return raw.endsWith('.') ? raw.slice(0,-1) : raw;
}
function chosenPace(){
  const value=readPace();
  if(value!==null) return value;
  toggle($('#settings'),true);
  seconds.focus();
  throw Error($('#paceHint').textContent);
}
function savePace(){
  $('#customPace').hidden=paceMenu.value!=='custom';
  const value=readPace();
  $('#paceHint').hidden=value!==null;
  seconds.setAttribute('aria-invalid',String(value===null));
  if(value===null) return;
  savedPace=value;
  handle(async()=>local?.set({sendInterval:value}));
}
paceMenu.onchange=()=>{
  savePace();
  if(paceMenu.value==='custom') seconds.focus();
};
seconds.oninput=savePace;
function keyStatus(saved){
  for(const tag of document.querySelectorAll('.keyState')) tag.textContent=saved?'Đã lưu':'Chưa lưu';
  $('#settingsKey').placeholder=saved?'Dán khóa mới':'Dán khóa';
  for(const id of ['#key','#localKey']) $(id).placeholder=saved?'Để trống để dùng khóa đã lưu':'Dán khóa';
  $('#forgetKey').disabled=!saved;
}
local?.get(['sendInterval','imageKey']).then(({sendInterval,imageKey})=>{
  keyStatus(!!imageKey);
  savedPace=sendInterval??0;
  if(typeof sendInterval==='string'){
    paceMenu.value='custom';
    seconds.value=sendInterval;
    $('#customPace').hidden=false;
  }else if(sendInterval) paceMenu.value=String(sendInterval);
});
async function rememberKey(key,input){
  if(key) await local.set({imageKey:key});
  else await local.remove('imageKey');
  if(!key){
    for(const id of ['#settingsKey','#key','#localKey']) $(id).value='';
  }else if(input.value.trim()===key) input.value='';
  keyStatus(!!key);
}
async function imgbb(key,file){
  if(!globalThis.chrome?.permissions) throw Error('Mở tiện ích trong Chrome để dùng ImgBB.');
  const granted=await chrome.permissions.request({origins:['https://api.imgbb.com/*']}).catch(()=>false);
  if(!granted) throw Error('Cần cho phép tiện ích truy cập ImgBB. Bạn vẫn có thể dán liên kết ảnh.');
  const data=new FormData();
  data.set('key',key);
  if(file) data.set('image',file);
  let response, body;
  try {
    response=await fetch('https://api.imgbb.com/1/upload',{method:'POST',body:data,signal:file?undefined:AbortSignal.timeout(15000)});
    if(response.status===429 || response.status>=500) throw Error();
    body=await response.json();
  } catch {throw Error('Chưa nhận được phản hồi từ ImgBB. Kiểm tra kết nối rồi thử lại.');}
  const code=body?.error?.code;
  if(code===100) throw Error('Khóa ImgBB không hợp lệ. Hãy kiểm tra lại khóa.');
  if(!file){
    if(code===120 || code===130) return;
    throw Error('Chưa kiểm tra được khóa ImgBB. Hãy thử lại sau.');
  }
  if(!response.ok || body?.error || body?.success===false || typeof body?.data?.url!=='string')
    throw Error('Chưa tải được ảnh. Kiểm tra tệp ảnh rồi thử lại.');
  return secureImage(body.data.url);
}
$('#saveKey').onclick=()=>handle(async()=>{
  const input=$('#settingsKey'), key=input.value.trim();
  if(!key){input.focus();throw Error('Dán khóa ImgBB trước khi lưu.');}
  $('#saveKey').disabled=true;
  try {
    notice('Đang kiểm tra khóa ImgBB…');
    await imgbb(key);
    if(input.value.trim()!==key) return notice('Khóa đã đổi. Bấm Lưu để kiểm tra khóa mới.');
    await rememberKey(key,input);
    notice('Đã kiểm tra và lưu khóa ImgBB.');
  } finally {$('#saveKey').disabled=false;}
});
$('#forgetKey').onclick=()=>handle(async()=>{
  await rememberKey('');
  notice('Đã xóa khóa ImgBB trên máy.');
});
async function uploadPhoto(file,input,button){
  if(!file || !(file.type ? file.type.startsWith('image/') : /\.(jpe?g|png|gif|webp|bmp|avif)$/i.test(file.name)))
    throw Error('Chọn tệp ảnh cần tải.');
  button.disabled=true;
  try {
    const entered=input.value.trim();
    const key=entered || (await local?.get('imageKey'))?.imageKey;
    if(!key){input.focus();throw Error('Nhập khóa ImgBB để tải ảnh.');}
    notice('Đang tải ảnh, giữ bảng mở.');
    const url=await imgbb(key,file);
    if(entered && input.value.trim()===entered) await rememberKey(entered,input);
    return url;
  } finally {button.disabled=false;}
}
const version=globalThis.chrome?.runtime?.getManifest?.().version;
$('#version').textContent=version?'Hako Studio '+version:'Hako Studio';
$('#checkVersion').onclick=async event=>{
  const button=event.currentTarget, info=$('#updateInfo');
  button.disabled=true;
  info.textContent='Đang kiểm tra…';
  try {
    const repo='minseane/novel-workflow-unified';
    const response=await fetch('https://api.github.com/repos/'+repo+'/releases/latest',
      {credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(15000)});
    if(!response.ok) throw Error();
    const release=await response.json();
    const tag=release.tag_name, latest=/^v(\d+\.\d+\.\d+)$/.exec(tag)?.[1];
    if(!latest || !version) throw Error();
    if(latest.localeCompare(version,'en',{numeric:true})<=0){
      info.textContent='Bạn đang dùng bản mới nhất.';
      return;
    }
    const name='hako_extension_'+tag+'.zip';
    const url='https://github.com/'+repo+'/releases/download/'+tag+'/'+name;
    const asset=release.assets?.find(a=>a.name===name && a.browser_download_url===url);
    info.replaceChildren(el('strong','Đã có bản '+latest));
    if(asset){
      const link=el('a','Tải Hako Studio '+latest);
      link.href=url;link.target='_blank';link.rel='noopener';
      info.append(link);
    }else info.append(el('p','Chưa có gói tải riêng. Hãy kiểm tra lại sau.'));
    for(const step of $('#updateSteps').children){
      if(asset || !step.hasAttribute('data-standalone')) info.append(step.cloneNode(true));
    }
    info.scrollIntoView({block:'nearest'});
  } catch {info.textContent='Chưa kiểm tra được bản mới. Hãy thử lại sau.';}
  finally {button.disabled=false;}
};
function setGap(position, image = null) {
  closeTools();
  toggle($('#image'), true);
  gap = position;
  replacing = image;$('#dropImage').hidden=!image;
  $('#gap').value = String(position);
  $('#gap').disabled = !!image;
  $('#slot').textContent = image ? 'Vị trí ảnh cũ' : 'Vị trí chèn ảnh';
  $('#above').textContent = blocks[position - 1]?.textContent.slice(-150) || 'Đầu chương';
  $('#below').textContent = blocks[position + Number(!!image)]?.textContent.slice(0,150) || 'Cuối chương';
  $('#applyImage').textContent = image ? 'Thay ảnh trong bản sửa' : 'Chèn vào bản sửa';
  $('#address').value = image?.getAttribute('src') || '';
  $('#picture').value = '';
  previewImage();
  $('#address').focus();
  $('#insert').scrollIntoView({block:'nearest'});
}
$('#gap').onchange = () => {
  const url = $('#address').value;
  setGap(Number($('#gap').value));
  $('#address').value = url;
  previewImage();
};
function previewImage() {
  const preview = $('#preview');
  preview.hidden = true;
  $('#slot').hidden = false;
  $('#applyImage').disabled = true;
  preview.removeAttribute('src');
  if (!$('#address').value) return;
  try {
    const url = secureImage($('#address').value);
    preview.referrerPolicy = 'no-referrer';
    preview.src = url;
    preview.hidden = false;
    $('#slot').hidden = true;
    $('#applyImage').disabled = replacing?.getAttribute('src') === url;
  } catch { $('#slot').textContent = 'Cần liên kết ảnh HTTPS'; }
}
$('#address').onchange = previewImage;
$('#address').oninput = () => {
  $('#applyImage').disabled = true;
  $('#slot').textContent = 'Vị trí chèn ảnh';
  clearTimeout(previewTimer);
  previewTimer = setTimeout(previewImage, 350);
};
let previewTimer;
$('#applyImage').onclick = () => handle(async () => {
  const url = secureImage($('#address').value);
  if (replacing) replacing.src = url;
  else {
    const node = el('p'), img = el('img');
    img.src = url;
    node.append(img);
    documentBody.insertBefore(node, blocks[gap] || null);
  }
  closeTools();
  renderEditor();
  $('#body').children[gap]?.focus();
});
$('#upload').onclick=()=>handle(async()=>{
  const file=$('#picture').files[0], token=editToken;
  const url=await uploadPhoto(file,$('#key'),$('#upload'));
  if(token!==editToken || file!==$('#picture').files[0]) return;
  $('#address').value=url;
  previewImage();
  notice('Đã tải ảnh. Xem lại vị trí trước khi chèn.');
});

function visibleParts(root) {
  const parts = [], walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    if (!walker.currentNode.parentElement.closest('script,style,[hidden]')) parts.push(walker.currentNode);
  }
  return parts;
}
function findText() {
  hits = textMatches(visibleParts(documentBody), $('#query').value);
  const split=matchContext(documentBody,hits,$('#query').value,$('#replacement').value);
  const first=hits.findIndex(m=>!m.already);
  $('#hits').textContent = hits.length + ' chỗ khớp'+(split?' · '+split+' qua định dạng, sửa tại đoạn':'');
  $('#markAll').disabled = !hits.length;
  $('#examples').replaceChildren(...hits.map(({part,start,end},i) => {
    const label = el('label'), box = el('input'), lines = el('span');
    const {left,right,already}=hits[i];
    box.type = 'checkbox';
    box.checked = i === first;
    if(already) lines.append(el('small','Đã khớp đích'));
    box.onchange = countMatches;
    lines.append(el('small','Trước'),left + part.data.slice(start,end) + right,
      el('small','Sau'),left + $('#replacement').value + right);
    label.append(box,lines);
    return label;
  }));
  countMatches();
}
function countMatches() {
  const count = document.querySelectorAll('#examples input:checked').length;
  $('#applyText').disabled = !count;
  $('#applyText').textContent = count ? 'Thay ' + count + ' chỗ trong bản sửa' : 'Chọn chỗ cần thay';
  $('#markAll').textContent = count && count === hits.length ? 'Bỏ chọn tất cả' : 'Chọn tất cả';
}
$('#query').oninput = $('#replacement').oninput = findText;
$('#markAll').onclick = () => {
  const all = $('#examples input:not(:checked)') !== null;
  for (const input of document.querySelectorAll('#examples input')) input.checked = all;
  countMatches();
};
$('#applyText').onclick = () => {
  if(/\[note(?:new)?\d+\]/i.test($('#replacement').value)) return notice('Dùng nút Gắn chú thích.');
  const boxes = document.querySelectorAll('#examples input');
  for (let i = hits.length - 1; i >= 0; i--) {
    if (!boxes[i].checked) continue;
    const {part,start,end} = hits[i];
    part.replaceData(start,end - start,$('#replacement').value);
  }
  closeTools(true);
  renderEditor();
};

let connection, epoch = 0;
async function request(action, fields = {}) {
  const bound = connection;
  if (!bound) throw Error('Mở trang quản lý truyện trong Chrome để dùng thao tác này.');
  if(['editor','backup','refresh'].includes(action)) fields.pace=readPace()??savedPace;
  if(action==='createBook') fields.pace=chosenPace();
  const result = await chrome.tabs.sendMessage(bound.tab, {action, series:bound.series, ...fields});
  if (bound !== connection) throw Error('Đã chuyển truyện.');
  if (result?.error) throw Error(result.error);
  if (!result) throw Error('Mở lại trang quản lý để nối Hako Studio.');
  return result;
}
async function connect() {
  const seq = ++epoch;
  const [front] = await chrome.tabs.query({active:true,currentWindow:true});
  if (seq !== epoch || (guide.open && current)) return;
  if (connection && connection.tab === front?.id && connection.url === front?.url) return;
  connection = current = active = null;
  editToken++;
  revision++;
  rows = volumes = catalog = [];
  closeTools();
  $('#story').disabled = true;
  $('#story span').textContent = 'Hako Studio';
  $('#intro').hidden = false;
  $('#progress').hidden = true;
  $('#intro input').value = '';
  $('#intake').hidden = $('#workspace').hidden = true;
  buttons[0].click();
  buttons.slice(1).forEach(b => b.disabled = true);
  let url;
  try { url = seriesUrl(front?.url); } catch { return; }
  $('#intro input').value = url;
  if (new URL(front.url).pathname.replace(/\/$/,'') !== new URL(url).pathname) return;
  connection = {tab:front.id, url:front.url, series:url.split('/').at(-2)};
  try {
    const book = await request('inventory');
    if (seq === epoch) openBook({...book,rows:[], file:'',volume:book.volumes.at(-1)?.id || ''});
  } catch (err) {
    if (seq === epoch) {
      connection = null;
      notice('Đăng nhập rồi tải lại trang quản lý. ' + err.message);
    }
  }
}
$('#manage').onclick = () => handle(async () => {
  const url = seriesUrl($('#intro input').value.trim());
  await chrome.tabs.create({url});
});
if (globalThis.chrome?.tabs) {
  chrome.tabs.onActivated.addListener(connect);
  chrome.tabs.onUpdated.addListener((id, change, info) => {
    if (info.active && change.status === 'complete') {
      if (connection?.tab === id && !guide.open) {
        const working=active || !drawer.hidden || amendments.length || $('#amend').open || rows.length || picked.size || $('#draft').value;
        if(current && working && info.url && new URL(info.url).pathname.replace(/\/$/,'')==='/action/series/'+connection.series+'/manage'
          && new URL(info.url).origin===new URL(connection.url).origin) {
          connection.url=info.url;
          return;
        }
        connection=null;
      }
      connect();
    }
  });
  connect();
}
function intake(open) {
  closeTools();
  $('#intake').hidden = !open;
  $('#workspace').hidden = open;
  $('footer').hidden = open && $('#progress').hidden;
  $('#summary').hidden = primary.hidden = open;
  if (!open) update();
  $('#cancelLoad').hidden = !rows.length;
  if (open) $('#browse').focus();
}
$('#change').onclick = () => intake(true);
$('#cancelLoad').onclick = () => intake(false);
$('#browse').onclick = () => $('#files').click();
async function readFiles(files) {
  if (!files.length) return;
  const stamp = revision;
  notice('Đang đọc tệp, giữ bảng mở.');
  const inputs = await Promise.all(files.map(async file => ({name:file.name, text:await file.text()})));
  if (stamp !== revision) return;
  let next;
  try { next=importRows(inputs,current); }
  catch(error){
    if(error instanceof SyntaxError || error.message.includes('.json'))
      throw Error('Hãy chọn riêng một gói đăng do AI xuất. Nếu là gói sửa, vào Quản lý rồi chọn Nhập tệp chỉnh sửa.');
    throw error;
  }
  const stampKey = 'images:' + current.domain + ':' + current.id + ':' + await digest(JSON.stringify(inputs));
  if (stamp !== revision) return;
  if (local && connection) {
    const saved = (await local.get(stampKey))[stampKey] || {};
    for (const row of next) for (const image of row.images || []) {
      if (saved[image.source]) {
        try {image.url=secureImage(saved[image.source]);} catch {delete image.url;}
      }
    }
    const job = (await local.get(jobKey()))[jobKey()];
    if (stamp !== revision) return;
    if (job && job.status !== 'complete' && !job.groups && job.selection) {
      const ordered = job.selection.map(([number,volume,title]) => {
        const candidates = next.filter(r=>r.number===number && r.title===title);
        const row = candidates.length===1 ? candidates[0] : candidates.find(r=>r.volume===volume);
        if (!row) throw Error('Tệp không khớp chương ' + number + '. Chọn lại tệp gốc.');
        return {...row,volume};
      });
      const reply = await request('publish',{groups:planPosts(ordered)});
      notice(reply.message);
    }
  }
  if (stamp !== revision) return;
  openBook({...current, stampKey, catalog, file:inputs.length === 1 ? inputs[0].name : inputs.length + ' tệp',rows:next});
}
$('#files').onchange = e => {
  const files = [...e.target.files];
  e.target.value = '';
  handle(() => readFiles(files));
};
$('#drop').ondragover = e => { e.preventDefault(); $('#drop').classList.add('active'); };
$('#drop').ondragleave = () => $('#drop').classList.remove('active');
$('#drop').ondrop = e => {
  e.preventDefault();
  $('#drop').classList.remove('active');
  handle(() => readFiles([...e.dataTransfer.files]));
};
$('#parse').onclick = () => handle(() => readFiles([new File([$('#draft').value],'Chương đã dán.txt')]));
$('#emptyCreate').onclick = () => {
  closeTools();
  $('#emptyCreate').after($('#create'));
  $('#create').hidden = false;
  $('#newVolume').focus();
};
$('#cancelCreate').onclick = () => { $('#create').hidden = true; $('#volume').focus(); };
$('#create').onsubmit = event => {
  event.preventDefault();
  handle(async () => {
    const name = $('#newVolume').value.trim();
    if (!name) throw Error('Nhập tên tập.');
    const result = await request('createBook',{name});
    volumes.push(result);
    $('#create').hidden = true;
    $('#newVolume').value = '';
    $('#emptyCreate').hidden = true;
    $('.tools').after($('#create'));
    refreshBooks(result.id);
    $('#volume').dispatchEvent(new Event('change'));
    notice('Đã tạo ' + result.name);
  });
};

function download(filename, data, type) {
  const link = $('#download');
  if (link.href) URL.revokeObjectURL(link.href);
  link.href = URL.createObjectURL(new File([data], filename, {type}));
  link.download = filename;
  link.hidden = false;
  link.click();
}
window.addEventListener('pagehide', () => URL.revokeObjectURL($('#download').href));
$('#toc').onclick = () => {
  const {domain,id,section,title} = current;
  const books = volumes.map(v => ({book_id:v.id,title:v.name,
    chapters:catalog.filter(c => c.volume === v.id).map(c => ({chapter_id:c.id,title:c.title,url:c.url}))}));
  download('hako_inventory.json',JSON.stringify({series_id:id,domain,section,title,books},null,2),'application/json');
};
async function backup() {
  const stamp = revision, output = [backupHeader], warnings=[], images=[], plainNotes=[];
  for (const volume of selectedBooks()) {
    const chapters = catalog.filter(c => c.volume === volume.id);
    if (chapters.length !== volume.count) throw Error('Thiếu chương ở ' + volume.name);
    output.push('## Tập '+volume.name);
    for (const chapter of chapters) {
      if (stamp !== revision) return;
      notice('Đang lấy ' + chapter.title);
      const data=chapter.body!=null?{body:chapter.body,loose:[]}:await request('backup',{id:chapter.id,volume:volume.id});
      if(stamp!==revision)return;
      output.push('*** '+(chapter.heading||chapter.title)+'\n'+backupBody(data.body));
      if(data.unsafeImage) images.push(chapter.title);
      if(data.plainNote) plainNotes.push(chapter.title);
      if(data.loose.length) {
        output.push(...data.loose.map(t=>'## Chưa gắn '+JSON.stringify(t)));
        warnings.push(chapter.title);
      }
    }
  }
  if (stamp !== revision) return;
  download(current.title + '.txt',output.join('\n\n') + '\n','text/plain;charset=utf-8');
  notice('Đã tạo tệp TXT.'+
    (images.length?' Ảnh thiếu nguồn hoặc ngoài HTTPS, kiểm tra trước khi đăng lại: '+images.join(', ')+'.':'')+
    (plainNotes.length?' Chú thích lưu dạng chữ, cần gắn lại: '+plainNotes.join(', ')+'.':'')+
    (warnings.length?' Có chú thích chưa gắn: '+warnings.join(', '):''));
}
async function saveEditor(remove) {
  if (!active) return;
  const row = active, token = editToken;
  const title = $('#editTitle').value.trim();
  if(remove) return submit({kind:'delete',items:shortRows([row]),reason:$('#oneReason').value.trim()||'N/A'});
  const item=await editPayload(row,row,title,serialize(documentBody),undefined,true);
  if(token!==editToken)return;
  if(JSON.stringify(notes)!==JSON.stringify(row.notes)||notePositions().some(p=>p.key.startsWith('new'))||
      (item.content.match(/\[note\d+\]/gi)||[]).join()!==(row.content.match(/\[note\d+\]/gi)||[]).join()){
    Object.assign(item,{notes,original:row.notes,base:row.content});
  }
  await submit({kind:'bulk',items:[item]});
}
$('#destroy').onclick = () => handle(() => saveEditor(true));
primary.onclick = () => handle(async () => {
  const {first,ready} = publication(rows);
  if (tab === 'publish' && first && !ready.length) return jump(first);
  primary.disabled = true;
  try {
    if (tab === 'edit') await saveEditor(false);
    else if (tab === 'backup') await backup();
    else await publish(ready);
  } finally { primary.disabled = tab === "publish" && (running || !publication(rows).chosen.length); }
});
async function publish(ready) {
  if (!connection) return notice('Bản xem thử · Chưa gửi dữ liệu.');
  const missing = ready.find(unresolved);
  if (missing) return notice('Chọn ảnh ' + unresolved(missing).source + ' cho chương ' + missing.number + ' ở trên.');
  const groups = planPosts(ready);
  const result = await request('publish',{groups,pace:chosenPace()});
  notice(result.message);
}

// Read across emphasis for context only. Each edit still belongs to one text node.
function matchContext(root,hits,query,replacement){
  if(!query) return 0;
  const offsets=[],positions=new Map();
  for(let i=replacement.indexOf(query);i>=0;i=replacement.indexOf(query,i+1)) offsets.push(i);
  let count=0;
  for(const block of root.querySelectorAll('p,li')){
    const clone=block.cloneNode(true),original=visibleParts(block);
    const nodes=visibleParts(clone);
    for(const a of clone.querySelectorAll('br,img,script,style,[hidden]')) a.replaceWith('\n');
    const parts=visibleParts(clone),data=parts.map(n=>n.data).join('');
    let offset=0;
    const starts=new Map();
    const cuts=parts.map(n=>{starts.set(n,offset);return offset+=n.length;});
    nodes.forEach((n,i)=>positions.set(original[i],{data,at:starts.get(n)}));
    count+=textMatches([{data}],query).filter(m=>cuts.some(x=>m.start<x&&m.end>x)).length;
  }
  for(const m of hits){
    const {data,at=0}=positions.get(m.part)||m.part;
    const start=at+m.start,end=at+m.end;
    m.already=offsets.some(i=>start>=i && data.startsWith(replacement,start-i));
    m.left=data.slice(Math.max(0,start-38),start);
    m.right=data.slice(end,end+38);
  }
  return count;
}
async function editPayload(row,before,title,content,reason,single=false){
  if(!title.trim()||/[\r\n]/.test(title)||(!content.trim() && before.content.trim())) throw Error('Kiểm tra tiêu đề và nội dung.');
  const after=await digest(JSON.stringify([title,content,before.notes]));
  const item={id:row.id,volume:row.volume,title,reason,before:before.digest,after,baseTitle:before.title};
  if(single) return {...item,content};
  let start=0, end=before.content.length, out=content.length;
  while(start<end && before.content[start]===content[start]) start++;
  while(end>start && out>start && before.content[end-1]===content[out-1]){end--;out--;}
  return {...item,patch:[start,end,content.slice(start,out)]};
}
function findMany(items){
  openDrawer('Tìm và thay · '+items.length+' chương');
  const stamp=managerEpoch,query=field('Tìm chữ'),replacement=field('Thay bằng'),heading=field('Cả tiêu đề','1','checkbox');
  const preview=el('div'),results=el('small'),queue=[];
  const reset=()=>{preview.replaceChildren();queue.length=0;toggleAll.hidden=save.hidden=true;results.textContent='';};
  const save=btn('Lưu các thay đổi đã chọn',async()=>{
    const jobs=[];
    for(const {r,value,root,title,hits} of queue){
      const selected=hits.filter(m=>m.box.checked);
      if(!selected.length) continue;
      const copy=root.cloneNode(true),parts=visibleParts(copy),newTitle=title.cloneNode();
      for(const m of selected.reverse()){
        (m.idx<0?newTitle:parts[m.idx]).replaceData(m.start,m.end-m.start,replacement.value);
      }
      const item=await editPayload(r,value,newTitle.data,serialize(copy));
      if(item.after!==item.before) jobs.push(item);
    }
    if(jobs.length) await submit({kind:'bulk',items:jobs});
    else notice('Không có thay đổi được chọn.');
  },'secondary');
  const scan=btn('Xem trước',async button=>{
    if(!query.value) throw Error('Nhập chữ cần tìm.');
    if(/\[note(?:new)?\d+\]/i.test(replacement.value)) throw Error('Dùng nút Gắn chú thích.');
    reset();button.disabled=true;
    query.disabled=replacement.disabled=heading.disabled=true;
    try {
      let split=0,total=0;
      for(const r of items) {
        results.textContent='Đang đọc '+r.title;
        const value=await request('editor',r);
        if(stamp!==managerEpoch) return;
        const title=document.createTextNode(value.title);
        const root=new DOMParser().parseFromString(value.content,'text/html').body,parts=visibleParts(root);
        const hits=textMatches(heading.checked?[title,...parts]:parts,query.value);
        const broken=matchContext(root,hits,query.value,replacement.value);
        if(hits.length||broken) preview.append(el('strong',r.title+' · '+hits.length+' chỗ'));
        if(broken) preview.append(el('small',broken+' chỗ qua định dạng, cần sửa tại đoạn.'));
        split+=broken;total+=hits.length;
        for(const m of hits){
          m.idx=parts.indexOf(m.part);
          const {already,left:a,right:b}=m;
          m.box=el('input');m.box.type='checkbox';m.box.checked=!already;
          m.box.onchange=updateToggle;
          const label=el('label'),span=el('span');
          if(already) span.append(el('small','Đã khớp đích'));
          span.append(el('small',m.idx<0?'Tiêu đề trước':'Trước'),a+query.value+b,el('small','Sau'),a+replacement.value+b);
          label.append(m.box,span);preview.append(label);
        }
        if(hits.length) queue.push({r,value,root,title,hits});
      }
      results.textContent=total+' chỗ trong '+queue.length+' chương'+(split?' · '+split+' qua định dạng chưa thay':'');
      toggleAll.hidden=save.hidden=!total;updateToggle();
    } finally {button.disabled=query.disabled=replacement.disabled=heading.disabled=false;}
  },'secondary');
  save.hidden=true;
  query.oninput=replacement.oninput=heading.onchange=reset;
  const titles=el('label');titles.append(heading,'Cả tiêu đề');
  const anyChecked=()=>queue.some(q=>q.hits.some(m=>m.box.checked));
  function updateToggle(){
    toggleAll.textContent=anyChecked()?'Bỏ chọn tất cả':'Chọn tất cả';
  }
  const toggleAll=btn('Bỏ chọn tất cả',()=>{
    const on=!anyChecked();
    for(const q of queue) for(const m of q.hits) m.box.checked=on;
    updateToggle();
  });
  toggleAll.hidden=true;
  drawer.append(query,replacement,titles,scan,results,toggleAll,preview,save);
}
function showProgress(job){
  if(!current)return;
  running=job?.status==='running';
  $('#progress').hidden=!job;
  for(const r of rows) r.pending=false;
  if(!job){renderRows();update();return;}
  $('footer').hidden=false;
  const paused=job.status==='paused',needsFile=paused&&!job.kind&&!job.groups;
  if(job.kind && job.status==='complete')handle(async()=>syncCatalog(await request('inventory')));
  if(!job.kind){
    if(job.status!=='complete') for(const [number,volume,title] of job.selection||[]){
      const row=rows.find(r=>r.number===number&&r.volume===volume&&r.title===title);
      if(row&&!row.confirmed){row.pending=true;row.selected=false;}
    }
    if(job.done.length || job.status==='paused') handle(async()=>syncCatalog(await request('inventory')));
    renderRows();
  }
  $('#progress span').textContent=adminMessage(job.message,job.skippedOnRead,job.status)+(paused?' Đóng chỉ bỏ theo dõi tại máy.':'');
  $('#abandon').hidden=!paused;
  $('#abandon').onclick=()=>handle(async()=>{
    await request('clearJob',{stamp:job.stamp});showProgress(null);
    await syncCatalog(await request('refresh'));
  });
  const go=async retry=>{
    const reply=await request('continue',{stamp:job.stamp,retry});
    await finishAdmin(job,reply);
  };
  const retry=$('#retry');
  retry.hidden=!paused||!(job.unknown?.length||job.moving);
  retry.textContent=job.unknown?.length?'Thử xóa lại '+job.unknown.length+' chương chưa rõ':'Thử chuyển lại';
  retry.onclick=()=>handle(()=>go(true));
  const retryOnly=job.moving || (job.unknown?.length && job.sentIds.length===job.items.length);
  $('#resume').hidden=job.status==='complete'||(paused && retryOnly);
  $('#resume').textContent=running?'Tạm dừng sau bước này':job.removing?'Kiểm tra lại':job.kind?'Tiếp tục':needsFile?'Chọn tệp gốc':job.noteIds?.length?'Gắn nốt chú thích':'Kiểm tra lại';
  $('#resume').onclick=()=>handle(async()=>{
    if(running) return notice((await request('pause')).message);
    if(job.kind) return go(false);
    if(needsFile){buttons[0].click();return $('#files').click();}
    notice((await request('publish')).message);
  });
  update();
}
function jobKey() { return 'job:' + current.domain + ':' + current.id; }
globalThis.chrome?.storage?.onChanged.addListener((changes, area) => {
  if(area==='local' && changes.imageKey) keyStatus(!!changes.imageKey.newValue);
  if (current && area==='local' && changes[jobKey()]) showProgress(changes[jobKey()].newValue);
});

async function digest(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
}
function unresolved(row) {
  return row.images?.find(i=>{try{secureImage(i.url||i.source);return false;}catch{return true;}});
}
function missingImages() {
  const row = rows.find(r => !r.confirmed && unresolved(r));
  $('#missing').hidden = !row;
  if (!row) return;
  const image = unresolved(row);
  $('#missing strong').textContent = 'Chương ' + row.number + ' · Cần ảnh ' + image.source;
  const book = current;
  async function attach(value) {
    const url = secureImage(value);
    if (book !== current) return;
    for (const r of rows) for (const img of r.images || []) if (img.source===image.source) img.url = url;
    $('#photoLink').value = $('#localImage').value = '';
    missingImages();
    if (local && book.stampKey) {
      const key = book.stampKey;
      const saved = (await local.get(key))[key] || {};
      await local.set({[key]:{...saved,[image.source]:url}});
    }
  }
  $('#linkImage').onclick = () => handle(() => attach($('#photoLink').value));
  $('#localImage').onchange=()=>{
    const file=$('#localImage').files[0];
    if(file && file.name!==image.source) notice('Ảnh khác tên gợi ý. Sẽ dùng '+file.name+' thay cho '+image.source+'.');
  };
  $('#hostImage').onclick=()=>handle(async()=>{
    const file=$('#localImage').files[0];
    const url=await uploadPhoto(file,$('#localKey'),$('#hostImage'));
    if(book!==current || file!==$('#localImage').files[0]) return;
    await attach(url);
    notice('Đã ghép ảnh '+file.name);
  });
}

let amendments = [], scanId=0;
function resetChanges() {
  scanId++;
  amendments = [];
  $('#changes').replaceChildren();
  $('#saveChanges').hidden = true;
  $('#amend').open = false;
}
$('#edits').onchange = event => handle(async () => {
  const file = event.target.files[0], book = current;
  if (!file) return;
  event.target.value = '';
  resetChanges();
  const token=scanId;
  $('#amend').open = true;
  let items;
  try { items=JSON.parse(await file.text()); }
  catch { throw Error('Không đọc được tệp. Hãy chọn gói sửa do AI xuất.'); }
  if (!Array.isArray(items) || !items.length) throw Error('Hãy chọn gói sửa do AI xuất.');
  if(book!==current || token!==scanId) return;
  const batch=[], ready=el('div'), skipped=el('details'), summary=el('summary'), progress=el('small');
  skipped.append(summary);
  $('#changes').replaceChildren(progress,skipped,ready);
  progress.scrollIntoView({block:'nearest'});
  skipped.hidden=true;
  let count=0;
  function skip(reason){
    skipped.append(el('p',reason));
    skipped.hidden=false;
    summary.textContent='Bỏ qua ('+(++count)+') · Xem lý do';
  }
  const ids=new Set(), duplicates=new Set();
  const validChapter=value=>Number.isSafeInteger(value) || (typeof value==='string' && /^\d+$/.test(value.trim()) && Number.isSafeInteger(Number(value)));
  const targets=items.map(item=>{
    if(item?.id==null && item?.chapter==null) return;
    if(item.chapter!=null && !validChapter(item.chapter)) return;
    const found=catalog.filter(c=>(item.book==null || String(item.book).trim()===c.volume) &&
      (item.id==null || String(item.id).trim()===c.id) &&
      (item.chapter==null || Number(item.chapter)===Number(c.title.match(/^(?:chương|chapter|ch\.?|c|第)?\s*(\d+)(?![\d.,])/i)?.[1])));
    if(found.length!==1) return;
    const row=found[0];
    if(ids.has(row.id)) duplicates.add(row.id);
    ids.add(row.id);
    return row;
  });
  for(const [i,row] of targets.entries()){
    if(book!==current || token!==scanId) return;
    progress.textContent='Đang đọc '+(i+1)+'/'+items.length;
    const item=items[i];
    if(item?.chapter!=null && !validChapter(item.chapter)){skip('Mục '+(i+1)+' · Số chương không hợp lệ.');continue;}
    if(!row){skip('Mục '+(i+1)+(item?.chapter!=null?' · Chương '+item.chapter:'')+' · Không tìm thấy hoặc trùng số chương.');continue;}
    const {id,volume}=row;
    if(duplicates.has(id)){skip('Mục '+(i+1)+' · '+row.title+' · Lặp trong tệp sửa.');continue;}
    let before;
    try {before=await request('editor',{id,volume});}
    catch(error){
      if(error.message.includes('đã chuyển tập hoặc không còn')){skip(row.title+' · '+error.message);continue;}
      progress.textContent='Đã dừng ở mục '+(i+1)+'/'+items.length+'. Chưa lưu thay đổi.';
      throw error;
    }
    if(book!==current || token!==scanId) return;
    try {
      const preview=el('div');
      if((item.edits!=null && !Array.isArray(item.edits)) || (item.title!=null && typeof item.title!=='string')) throw Error('Kiểm tra lại danh sách sửa.');
      const root = new DOMParser().parseFromString(before.content,'text/html').body;
      if(/[\r\n]/.test(item.title||'')) throw Error('Tiêu đề phải nằm trên một dòng.');
      const title = item.title?.trim() ?? before.title;
      if (!title || /[\r\n]/.test(title)) throw Error('Kiểm tra lại tiêu đề.');
      preview.append(el('strong',label(volume)+' · '+before.title));
      if (title!==before.title) preview.append(el('small','Tên mới'),title);
      for (const step of item.edits || []) {
        if (!step || typeof step.before!=='string' || !step.before || typeof step.after!=='string' || step.occurrence!=null && (!Number.isInteger(step.occurrence)||step.occurrence<1))
          throw Error('Kiểm tra nội dung cần thay.');
        let matches = textMatches(visibleParts(root),step.before).filter(({part,start,end})=>
          (!step.left || part.data.slice(0,start).endsWith(step.left)) && (!step.right || part.data.slice(end).startsWith(step.right)));
        if (!matches.length && step.if_present) continue;
        if (step.edge) matches = matches.slice(step.edge==='last'?-1:0,step.edge==='last'?undefined:1);
        if (step.occurrence) matches = matches.slice(step.occurrence-1,step.occurrence);
        if (!matches.length || (matches.length>1 && !step.replace_all)) throw Error(matches.length?'Có nhiều chỗ khớp “'+step.before+'”.':'Không thấy “'+step.before+'”.');
        preview.append(el('small','Trước ('+matches.length+')'),step.before,el('small','Sau'),step.after || 'Bỏ đoạn chữ');
        for (const hit of matches.reverse()) {
          if (step.drop_paragraph) {
            const p = hit.part.parentElement.closest('p');
            if (!p || p.textContent.trim()!==step.before || p.querySelector('img') || step.after)
              throw Error('Không thể bỏ cả đoạn.');
            p.remove();
          } else hit.part.replaceData(hit.start,hit.end-hit.start,step.after);
        }
      }
      if(title===before.title && root.isEqualNode(new DOMParser().parseFromString(before.content,'text/html').body)){
        skip(before.title+' · Không có gì cần sửa.');continue;
      }
      const change=await editPayload({id,volume},before,title,serialize(root),item.reason?.trim()||'Cập nhật nội dung');
      batch.push(change);
      ready.append(preview);
    }catch(error){
      skip(before.title+' · '+(error instanceof TypeError?'Kiểm tra lại tệp sửa.':error.message));
    }
  }
  if(book!==current || token!==scanId) return;
  progress.textContent='Đã đọc '+items.length+' mục · '+batch.length+' chương có thay đổi.';
  amendments = batch;
  $('#saveChanges').textContent = 'Lưu '+batch.length+' chương';
  $('#saveChanges').hidden = !batch.length;
  if (!batch.length) notice('Không có thay đổi cần lưu.');
});
$('#saveChanges').onclick = () => handle(async () => {
  if(amendments.length) await submit({kind:'bulk',items:amendments});
});
