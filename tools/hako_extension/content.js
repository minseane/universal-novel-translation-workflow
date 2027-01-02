// The management tab owns requests. Never pass the session or form token to the panel.
(() => {
  const id = location.pathname.match(/^\/action\/series\/([1-9]\d*)\/manage\/?$/)?.[1];
  if (!id) return;
  const fail = message => { throw Error(message); };
  const parse = text => new DOMParser().parseFromString(text,'text/html');
  const hash = async text => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
    new TextEncoder().encode(text))),v => v.toString(16).padStart(2,'0')).join('');
  const normalized = text => text.normalize().replace(/\u00a0/g,' ');
  let next = 0;
  async function http(path, body, xhr = false, retried = false) {
    const wait = next - Date.now();
    if (wait > 0) await new Promise(resolve => setTimeout(resolve,wait));
    const start = Date.now();
    const res = await fetch(path,{method:body ? 'POST' : 'GET', body, credentials:'same-origin',
      redirect:body ? 'manual' : 'follow', cache:'no-store',
      headers:xhr ? {'X-Requested-With':'XMLHttpRequest'} : {}});
    const reset = Number(res.headers.get('X-RateLimit-Reset')) * 1000;
    const remaining = Number(res.headers.get('X-RateLimit-Remaining'));
    next = start + (pace ? pace * 1000 : reset > start && remaining > 0 ? (reset - start)/remaining : 1500 + Math.random()*500);
    if (res.headers.has('X-RateLimit-Remaining') && remaining===0 && reset>start) next=Math.max(next,reset);
    if (res.type === 'opaqueredirect' && body) return {opaque:true};
    if (res.status === 429) {
      const retry=res.headers.get('Retry-After');
      const at=retry?(/^\d+$/.test(retry)?Date.now()+Number(retry)*1000:Date.parse(retry)):reset;
      if(at>Date.now()) next=Math.max(next,at);
      if(!body && !retried && at>=Date.now()-500 && next-Date.now()<=120000) return http(path,body,xhr,true);
      fail('Hako đang giới hạn. '+(next>Date.now()?'Thử lại lúc '+new Date(next).toLocaleTimeString('vi')+'.':'Hãy đợi rồi kiểm tra lại.'));
    }
    if(res.status===413 && path==='/action/book/move-chapters') return {tooLarge:true};
    if (!res.ok) fail('Hako chưa trả kết quả. Kiểm tra lại trước khi gửi.');
    const text = await res.text();
    if (new URL(res.url).pathname.endsWith('/login') || /<form\b[^>]*action=["'][^"']*\/login|cf-chl-|<title>Just a moment/i.test(text))
      fail('Hãy đăng nhập hoặc hoàn tất xác minh trên Hako.');
    return body?{text}:text;
  }
  function inventory(doc) {
    const volumes = [], catalog = [], chapters = new Map();
    let volume, section, title, header, create=false;
    if (doc.querySelector('[rel=next], a[href*="?page="]')) fail('Chưa đọc đủ các trang mục lục.');
    for (const node of doc.querySelectorAll('a[href]')) {
      const url = new URL(node.getAttribute('href'),location.href);
      if (url.origin !== location.origin) continue;
      const path = url.pathname, text = node.textContent.trim().normalize();
      if(path.replace(/\/$/,'')==='/action/book/create/series='+id && !url.search) create=true;
      const edit = path.match(/^\/action\/(book|chapter)\/([1-9]\d*)\/edit\/?$/);
      if (edit?.[1] === 'book') {
        volume = volumes.find(v => v.id === edit[2]);
        if (!volume) {
          volume = {id:edit[2],count:0};
          volumes.push(volume);
        }
      } else if (edit) {
        if (!volume) fail('Chưa xác định tập của chương.');
        const old = catalog.find(c => c.id === edit[2]);
        if (old && old.volume !== volume.id) fail('Chương có hai tập đích.');
        if (!old) {
          catalog.push({id:edit[2],volume:volume.id});
          volume.count++;
        }
      }
      const publicLink = path.match(/^\/(truyen|ai-dich|sang-tac)\/([1-9]\d*)(?:-[^/]*)?(?:\/c([1-9]\d*)(?:-[^/]*)?)?\/?$/);
      if (publicLink?.[2] !== id) continue;
      if (!publicLink[3]) { header=publicLink[1]; if(text) title=text; continue; }
      if (section && section !== publicLink[1]) fail('Chuyên mục truyện không khớp.');
      section = publicLink[1];
      const cid = publicLink[3];
      const linked=chapters.get(cid);
      if(linked && linked.url!==url.origin+path) fail('Chương có nhiều liên kết.');
      if (cid && (!chapters.has(cid) || text)) chapters.set(cid,{title:text,url:url.origin+path});
    }
    section ||= header;
    if (!volumes.length && (!create || chapters.size || doc.querySelector('h3,form[action*="/login"],a[href*="/login"]') || /cf-chl-|captcha/i.test(doc.body.innerHTML)))
      fail('Chưa thấy quyền quản lý truyện. Kiểm tra đăng nhập.');
    const names = [...doc.querySelectorAll('h3')].map(h => h.textContent.trim());
    volumes.forEach((v,i) => { v.name = names.length === volumes.length ? names[i] : 'Tập #' + v.id; });
    for (const c of catalog) {
      Object.assign(c,chapters.get(c.id));
      if (!c.title) c.title = 'Chương #' + c.id;
    }
    return {domain:location.hostname,id,section,volumes,catalog,title:title || doc.querySelector('h1')?.textContent.trim() || 'Truyện ' + id};
  }
  let latest;
  async function complete(doc) {
    const state = inventory(doc);
    if (state.catalog.some(c => !c.title || c.title === 'Chương #' + c.id)) {
      const section = state.section;
      if (!section) fail('Chưa nhận diện chuyên mục truyện.');
      const page = parse(await http('/'+section+'/'+id));
      const links = new Map();
      for (const a of page.querySelectorAll('a[href]')) {
        const url = new URL(a.getAttribute('href'),location.href);
        const m = url.pathname.match(/^\/([^/]+)\/(\d+)(?:-[^/]*)?\/c(\d+)(?:-[^/]*)?\/?$/);
        const text = a.textContent.trim().normalize();
        if (url.origin===location.origin && m?.[1]===section && m[2]===id && text)
          links.set(m[3],{title:text,url:url.href});
      }
      for (const c of state.catalog) if (c.title === 'Chương #' + c.id) {
        if (!links.has(c.id)) fail('Mục lục chưa có tên chương #' + c.id + '. Kiểm tra lại sau.');
        Object.assign(c,links.get(c.id));
      }
    }
    for(const v of state.volumes) {
      if(v.name!=='Tập #'+v.id) continue;
      const fields=form(parse(await http('/action/book/'+v.id+'/edit')),'/action/book/update',{book_id:v.id});
      v.name=fields.get('title')?.trim();
      if(!v.name) fail('Chưa đọc được tên tập.');
    }
    latest = state;
    return state;
  }
  const refresh = async () => complete(parse(await http(location.pathname)));
  function form(doc, action, scope) {
    const node = [...doc.forms].find(f => new URL(f.getAttribute('action'),location.href).href === location.origin + action);
    const fields = node && new FormData(node);
    if (!fields?.get('_token')) fail('Không thấy biểu mẫu Hako. Kiểm tra đăng nhập.');
    for (const [key,value] of Object.entries(scope)) if (fields.get(key) !== value) fail('Đích trên Hako đã thay đổi.');
    return fields;
  }
  async function editor(cid) {
    const text = await http('/action/chapter/' + cid + '/edit');
    const fields = form(parse(text),'/action/chapter/update',{chapter_id:cid});
    let raw = text.match(/^\s*notes:\s*([^\r\n]+)/m)?.[1].trim().replace(/,$/,'');
    if (!raw) fail('Không xác minh được chú thích của chương ' + cid);
    if (raw.startsWith("JSON.parse('") && raw.endsWith("')")) raw = JSON.parse('"' + raw.slice(12,-2) + '"');
    const notes = Object.fromEntries(JSON.parse(raw).map(n => [String(n.id),n.content]));
    const content = fields.get('content'), title = fields.get('title');
    if (content==null || !title) fail('Không đọc đủ nội dung chương ' + cid);
    const digest = await hash(JSON.stringify([title,content,notes]));
    return {fields, value:{title,content,notes,digest}};
  }
  function plain({content,notes}, title, backup=false) {
    const doc = parse(content), seen = new Set();
    const unsafeImage = [...doc.images].some(pic=>!/^https:\/\//i.test(pic.getAttribute('src')||''));
    if (!backup && unsafeImage) fail('Thiếu liên kết ảnh ở ' + title);
    let plainNote=false;
    for (const pic of [...doc.images]) pic.replaceWith(pic.getAttribute('src')||'[Ảnh thiếu nguồn]');
    for (const node of doc.querySelectorAll('br,p,div,li')) node.after('\n');
    const body = doc.body.textContent.trim().replace(/\[note(\d+)\]/gi,(_,key) => {
      if (!notes[key]?.trim()) {
        if (!backup) fail('Chú thích thiếu hoặc sai ở ' + title);
        plainNote=true;
        return _;
      }
      seen.add(key);
      if (notes[key].includes(']]') || (backup && notes[key].endsWith(']'))) {
        if (!backup) fail('Chú thích thiếu hoặc sai ở ' + title);
        plainNote=true;
        return '(Chú thích: '+notes[key]+')';
      }
      return '[[note: ' + notes[key] + ']]';
    });
    if(backup) return {body,unsafeImage,plainNote,loose:Object.keys(notes).filter(n=>!seen.has(n)).map(n=>notes[n])};
    if (!body || seen.size !== Object.keys(notes).length) fail('Thiếu nội dung hoặc chú thích mất chỗ gắn ở ' + title);
    return body;
  }

  const key = 'job:' + location.host + ':' + id;
  const store = chrome.storage.local;
  let busy = false, pause = false, pace = 0, payload;
  async function persist(job, message) {
    job.message = message;
    const data = {[key]: job};
    try {
      const free = store.QUOTA_BYTES - await store.getBytesInUse(null) + await store.getBytesInUse(key);
      if (new TextEncoder().encode(JSON.stringify(data)).length + 8192 > free) delete job.groups;
    } catch { /* The actual write below still handles quota errors. */ }
    try { await store.set(data); }
    catch {
      delete job.groups;
      try { await store.set(data); }
      catch { fail('Chưa lưu được tiến độ trên máy. Giữ tab mở và kiểm tra bộ nhớ.'); }
    }
  }
  function sameContent(actual, expected) {
    const before = parse(expected), after = parse(actual);
    for (const kind of ['p','img']) {
      const a = after.querySelectorAll(kind), b = before.querySelectorAll(kind);
      if (a.length !== b.length) return false;
      a.forEach((node,i) => {
        if (kind === 'p' && !b[i].hasAttribute('id') && /^\d+$/.test(node.id)) node.removeAttribute('id');
        if (kind === 'img' && !b[i].hasAttribute('alt') && node.alt && node.alt===node.getAttribute('src')?.split(/[?#]/)[0].split('/').pop())
          node.removeAttribute('alt');
      });
    }
    return before.body.outerHTML === after.body.outerHTML;
  }
  async function finishSingle(task, chapter, job, auto) {
    const {parts,notes} = task.single;
    const {fields,value} = await editor(chapter.id);
    const ids = job.noteIds ||= [];
    if (value.title !== chapter.title || ids.some((nid,i) => value.notes[nid] !== notes[i]))
      fail('Tên hoặc chú thích không còn khớp.');
    const withNotes = () => parts.map((s,i) => i ? '[note' + ids[i-1] + ']' + s : s).join('');
    if (ids.length === notes.length && sameContent(value.content,withNotes())) return;
    if (!sameContent(value.content,parts.join('')) || (job.updating && auto)) fail('Kiểm tra nội dung chương vừa tạo.');
    if (job.priorNotes) {
      const found = Object.keys(value.notes).filter(n => !job.priorNotes.includes(n) && value.notes[n]===notes[ids.length]);
      if (found.length !== 1) fail('Chưa xác nhận được chú thích mới.');
      ids.push(found[0]);
      delete job.priorNotes;
    }
    const token = fields.get('_token');
    while (ids.length < notes.length) {
      if (pause) fail('Đã tạm dừng trước chú thích kế tiếp.');
      const text = notes[ids.length];
      job.priorNotes = Object.keys(value.notes);
      await persist(job,'Chương ' + task.entries[0].number + ' đã tạo · còn ' + (notes.length-ids.length) + ' chú thích');
      const ack=await noteCall('store',token,{chapter_id:chapter.id,content:text});
      const nid = String(ack.note_id);
      if (ack.status !== 'success' || !/^[1-9]\d*$/.test(nid) || nid in value.notes) fail('Kiểm tra lại chú thích.');
      ids.push(nid);
      value.notes[nid] = text;
      delete job.priorNotes;
      await persist(job,'Đã thêm ' + ids.length + '/' + notes.length + ' chú thích');
    }
    if (!notes.length) fail('Nội dung hoặc ảnh chưa khớp.');
    const check = await editor(chapter.id);
    if (!sameContent(check.value.content,parts.join('')) || ids.some((n,i)=>check.value.notes[n]!==notes[i]))
      fail('Nội dung đã thay đổi trước khi gắn chú thích.');
    job.updating = true;
    await persist(job,'Đang gắn chú thích');
    check.fields.set('content',withNotes());
    check.fields.set('reason','Gắn chú thích');
    await http('/action/chapter/update',new URLSearchParams(check.fields));
    const final = await editor(chapter.id);
    if (!sameContent(final.value.content,withNotes()) || ids.some((n,i)=>final.value.notes[n]!==notes[i]))
      fail('Kiểm tra lại chú thích.');
  }
  async function run(job,auto) {
    try {
      const groups = payload || job.groups;
      if (!groups) fail('Chọn lại tệp gốc để kiểm tra tiếp.');
      let state = await refresh();
      if (job.rejoining) {
        delete job.rejoining;
        if (job.done.some(c => !state.catalog.some(x=>x.id===c.id && x.volume===c.volume && x.title===c.title)))
          fail('Chương đã đăng vừa đổi tên hoặc tập. Đối lại mục lục.');
      }
      for (;job.index < groups.length;) {
        const task = groups[job.index];
        const {volume,entries,single,txt} = task;
        if (!state.volumes.some(v=>v.id===volume)) fail('Không còn tập đích.');
        const previous = state.catalog.filter(c => c.volume === volume);
        const checkBody = job.sent;
        if (!job.sent) {
          if (pause) fail('Đã tạm dừng.');
          if (entries.some(e => previous.some(c => normalized(c.title) === normalized(e.title))))
            fail('Chương đã có trong mục lục. Kiểm tra trước khi đăng.');
          const route = '/action/chapter/' + (single ? '' : 'batch-');
          const data = form(parse(await http(route + 'create/book=' + volume)),route + 'store',{book_id:volume});
          if (single) {
            data.set('title',entries[0].title);
            data.set('content',single.parts.join(''));
            data.set('complete','1');
          } else data.set('chapters_file',new File([txt],'chapters.txt',{type:'text/plain'}));
          job.sent = true;
          job.prior = previous.map(c => c.id);
          await persist(job,'Đã xác nhận ' + job.done.length + '/' + job.total + ' · Đang gửi đợt ' + (job.index + 1));
          const res=await http(route+'store',single ? new URLSearchParams(data) : data);
          let queued=false;
          if(!single && res.text?.trim().startsWith('{')) {
            const ack=JSON.parse(res.text);
            queued=ack.action==='batch_queue';
            if(queued && (ack.status!=='success'||ack.count!==entries.length)) fail('Đối lại số chương đang chờ.');
          }
          const waits=single?[0]:queued?[0,2000,3000,5000,5000,8000,12000]:[0,2000,3000,5000];
          let retriedRead=false;
          for(const [i,ms] of waits.entries()) {
            if(ms) await delay(ms);
            try { state=await refresh(); }
            catch(e) {
              if(e instanceof TypeError && !retriedRead){
                retriedRead=true;
                state=await refresh();
              }else if(i+1<waits.length && e.message.includes('chưa có tên')) continue;
              else throw e;
            }
            if(state.catalog.filter(c=>c.volume===volume&&!job.prior.includes(c.id)).length>=entries.length) break;
          }
        }
        const added = state.catalog.filter(c=>c.volume===volume && !job.prior.includes(c.id));
        if (added.length !== entries.length || entries.some((e,i)=>normalized(e.title)!==normalized(added[i].title)))
          fail('Chờ Hako xác nhận. Giữ tab quản lý mở.');
        if (single) await finishSingle(task,added[0],job,auto);
        else if (checkBody) {
          const source = txt.slice(4).trimEnd().split(/\n\n\*\*\* /);
          for (const [i,c] of added.entries()) {
            const {value} = await editor(c.id);
            const clean = s => normalized(s).split(/\r?\n/).map(line=>line.trim()).filter(Boolean).join('\n');
            if (!source[i] || clean(value.title)!==clean(c.title) || clean(plain(value,c.title))!==clean(source[i].split('\n').slice(1).join('\n')))
              fail('Cần đối lại nội dung ' + c.title);
          }
        }
        for (const c of added) job.done.push({id:c.id,title:c.title,volume:c.volume,url:c.url});
        job.index++;
        for (const field of ['sent','prior','noteIds','priorNotes','updating']) delete job[field];
        if (job.index===groups.length) {
          delete job.groups;
          job.status='complete';
          payload = null;
        }
        await persist(job,'Hako đã xác nhận ' + job.done.length + '/' + job.total + ' chương.');
      }
    } catch (err) {
      job.status='paused';
      await persist(job,err.message);
    } finally { busy=false; }
  }
  async function publish(msg) {
    if (busy) fail('Đang đăng chương.');
    busy = true;
    pause = false;
    let release = () => {};
    try {
      const held = new Promise(done => { release = done; });
      await new Promise((resolve,reject) => {
        navigator.locks.request(key,{ifAvailable:true},lock => {
          if (!lock) return reject(Error('Đang đăng ở tab khác.'));
          resolve();
          return held;
        }).catch(reject);
      });
      let job = (await store.get(key))[key];
      if (job && job.status !== 'complete') {
        if(job.kind) fail('Còn việc quản lý đang dở.');
        job.rejoining = true;
        if (msg.groups) {
          if (await hash(JSON.stringify(msg.groups)) !== job.fingerprint) fail('Đang có việc dở. Chọn lại đúng tệp và dải đã giao.');
          payload = msg.groups;
        }
        if (!payload && !job.groups) fail('Chọn lại tệp gốc và dải chương trước đó.');
      } else {
        if (!msg.groups?.length) fail('Không có chương đang chờ.');
        payload = msg.groups;
        job = {stamp:crypto.randomUUID(),index:0,done:[],groups:payload,fingerprint:await hash(JSON.stringify(payload)),
          selection:payload.flatMap(t=>t.entries.map(e=>[e.number,t.volume,e.title])),
          total:payload.reduce((n,t)=>n+t.entries.length,0),pace:msg.pace};
      }
      pace=job.pace;
      job.status='running';
      await persist(job,'Đang đối chiếu mục lục.');
      run(job,msg.auto).finally(release).catch(()=>{busy=false;});
      return {message:job.groups ? 'Có thể đóng bảng, hãy giữ tab quản lý mở.' :
        'Giữ tab quản lý mở. Nếu tải lại, có thể cần chọn lại tệp gốc.'};
    } catch (error) { release(); busy=false; throw error; }
  }

  const delay = ms => new Promise(resolve=>setTimeout(resolve,ms));
  const chapterIn = (s,r) => s.catalog.find(c=>c.id===r.id && c.volume===r.volume);
  const checkStop = () => { if(pause) fail('Đã tạm dừng.'); };
  async function removeOne(kind, target, reason, mark) {
    const action='/action/'+kind+'/destroy';
    const modal=parse(await http('/action/'+kind+'/'+target+'/delete',undefined,true));
    const data=form(modal,action,{[kind+'_id']:target});
    data.set('delete_reason',reason);
    checkStop();
    await mark();
    await http(action,new URLSearchParams(data));
  }
  async function manage(job,retry) {
    let state=await refresh();
    const {items,book,dest,kind}=job;
    const byBook=()=>state.volumes.find(v=>v.id===book);
    const remaining=()=>state.catalog.filter(c=>c.volume===book);
    if (kind==='bulk') return bulk(job,state);
    if (kind==='rename' || kind==='order') {
      if (kind==='rename') {
        if(byBook()?.name===job.name) return;
        const data=form(parse(await http('/action/book/'+book+'/edit')),'/action/book/update',{book_id:book});
        if(data.get('title')!==job.old) fail('Tên tập đã thay đổi.');
        data.set('title',job.name);
        await http('/action/book/update',new URLSearchParams(data));
        state=await refresh();
        if(byBook()?.name!==job.name) fail('Chưa xác nhận tên mới.');
      } else {
        const ids=()=> (book?remaining():state.volumes).map(v=>v.id);
        const scope=book?'book':'series', target=book||id;
        const action='/action/order/'+(book?'chapter':'book');
        if(ids().join()===job.order.join()) return;
        const data=form(parse(await http('/action/'+scope+'/'+target+'/order')),action,{[scope+'_id']:target});
        if(ids().join()!==job.old.join() || data.getAll('order[]').join()!==ids().join() ||
            [...ids()].sort().join()!==[...job.order].sort().join()) fail('Danh sách đã đổi. Mở lại thứ tự.');
        data.delete('order[]');
        for(const v of job.order) data.append('order[]',v);
        await http(action,new URLSearchParams(data));
        state=await refresh();
        if(ids().join()!==job.order.join()) fail('Chưa xác nhận thứ tự mới.');
      }
      return;
    }
    if (dest) {
      if(job.removing && items.some(r=>!state.catalog.some(c=>c.id===r.id && c.volume===dest))) fail('Chương đã đổi tập sau khi chuyển. Kiểm tra lại.');
      if(!state.volumes.some(v=>v.id===dest)) fail('Tập đích không còn.');
      const atDest=r=>state.catalog.some(c=>c.id===r.id && c.volume===dest);
      const todo=items.filter(r=>!atDest(r));
      if(job.moving && todo.length && !retry) fail('Kiểm tra lại các chương chưa chuyển.');
      let chunk=todo.length;
      while(todo.length) {
        const action='/action/book/move-chapters';
        const doc=parse(await http('/action/book/'+dest+'/move-chapters'));
        const data=form(doc,action,{book_id:dest});
        const limit=doc.querySelector('[name=chapter_links]')?.maxLength;
        const group=todo.slice(0,chunk),links=[];
        let size=0;
        for(const r of group) {
          const link=chapterIn(state,r)?.url;
          if(!link) fail('Cần kiểm tra liên kết hoặc tập gốc.');
          if(limit>0 && size+link.length>limit) break;
          links.push(link);size+=link.length+1;
        }
        if(!links.length) fail('Liên kết dài hơn giới hạn của Hako.');
        data.set('chapter_links',links.join('\n'));
        checkStop();
        job.moving=true;
        await persist(job,'Đang chuyển '+links.length+' chương');
        const result=await http(action,new URLSearchParams(data));
        state=await refresh();
        if(result.tooLarge && links.length>1) {
          chunk=Math.floor(links.length/2);
          for(let i=todo.length-1;i>=0;i--) if(atDest(todo[i])) todo.splice(i,1);
          continue;
        }
        if(!group.slice(0,links.length).every(atDest)) fail('Chưa xác nhận đủ chương ở tập đích.');
        todo.splice(0,links.length);
        job.moving=false;
      }
      if(!items.every(atDest)) fail('Kiểm tra lại tập đích.');
      job.moving=false;
    } else if(!book && items.length) {
      const reconcile=()=>{
        const live=new Map(state.catalog.map(c=>[c.id,c]));
        job.unknown=items.filter(r=>job.sentIds.includes(r.id)&&live.get(r.id)?.volume===r.volume).map(r=>r.id);
        job.done=job.sentIds.filter(cid=>!live.has(cid));
        job.skipped=items.filter(r=>!job.done.includes(r.id)&&live.get(r.id)?.volume!==r.volume).map(r=>r.title);
      };
      reconcile();
      const attempted=new Set(job.sentIds);
      if(retry && job.unknown.length===0 && job.done.length!==items.length) fail('Đã đối lại. Bấm Tiếp tục để xử lý phần chưa gửi.');
      const todo=items.filter(r=>chapterIn(state,r) && (retry?job.unknown.includes(r.id):!attempted.has(r.id)));
      for(const r of todo) {
        checkStop();
        await removeOne('chapter',r.id,job.reason,async()=>{
          if(!attempted.has(r.id)) job.sentIds.push(r.id);
          await persist(job,'Đang gửi '+job.sentIds.length+'/'+items.length+' · '+r.title);
        });
      }
      if(todo.length) state=await refresh();
      reconcile();
      if(job.unknown.length || job.skipped.length || job.done.length!==items.length)
        fail('Đã xác nhận xóa '+job.done.length+'/'+items.length+'. '+(job.unknown.length?job.unknown.length+' chưa rõ. ':'')+
          (job.skipped.length?'Đã đổi tập hoặc thiếu: '+job.skipped.join(', '):''));
    }
    if(!book) return;
    const direct=!dest, expected=new Set(direct?items.map(r=>r.id):[]);
    if(byBook()) {
      checkStop();
      if(job.removing) fail('Đã gửi yêu cầu xóa tập nhưng tập vẫn còn. Hãy kiểm tra lại sau.');
      const actual=remaining();
      if(byBook().name!==job.old || actual.length!==expected.size || actual.some(r=>!expected.has(r.id)))
        fail('Tên tập hoặc danh sách chương đã thay đổi. Kiểm tra lại trước khi xóa tập.');
      await removeOne('book',book,job.reason,async()=>{
        job.removing=true;
        await persist(job,'Đang gửi yêu cầu xóa '+job.old);
      });
      state=await refresh();
      if(byBook()) fail('Tập vẫn còn trong mục lục. Chưa xác nhận xóa, có thể đang chờ duyệt.');
    }
    if(state.catalog.some(r=>expected.has(r.id))) fail('Tập không còn nhưng còn chương trong mục lục. Kiểm tra lại.');
  }
  async function noteCall(op,token,fields) {
    const data=new FormData();
    data.set('_token',token);
    for(const [k,v] of Object.entries(fields)) data.set(k,v);
    const reply=await http('/action/note/'+op,data,true);
    if(!reply.text?.trim()) fail('Kiểm tra đăng nhập và đối lại chú thích.');
    let ack;
    try { ack=JSON.parse(reply.text); } catch { fail('Hako chưa xác nhận chú thích.'); }
    if(ack?.status!=='success') fail('Hako chưa xác nhận chú thích.');
    return ack;
  }
  async function editItem(job,r) {
    let {fields,value}=await editor(r.id);
    const token=fields.get('_token');
    const notes=r.notes, original=r.original;
    if(notes && r.started && Object.entries(r.ids||{}).some(([k,id])=>value.notes[id]!==notes[k])) return false;
    if(!notes && r.after===value.digest) return true;
    if(!r.started && value.digest!==r.before) return false;
    if(notes) {
      r.ids ||= {};
      for(const [key,text] of Object.entries(notes)) {
        if(!key.startsWith('new')||r.ids[key]) continue;
        let nid;
        if(r.pending) {
          const found=Object.keys(value.notes).filter(n=>!r.pending.includes(n)&&value.notes[n]===text);
          if(found.length!==1) fail('Đối lại chú thích mới trong '+r.title);
          nid=found[0];
        } else {
          r.pending=Object.keys(value.notes);
          r.started=true;
          await persist(job,'Đang thêm chú thích');
          nid=String((await noteCall('store',token,{chapter_id:r.id,content:text})).note_id);
          if(!/^[1-9]\d*$/.test(nid)||nid in value.notes) fail('Chưa rõ mã chú thích.');
          value.notes[nid]=text;
        }
        r.ids[key]=nid;
        delete r.pending;
        await persist(job,'Đã thêm chú thích');
      }
    }
    if (r.patch && value.digest!==r.before) return false;
    const source=r.patch?value.content.slice(0,r.patch[0])+r.patch[2]+value.content.slice(r.patch[1]):r.content;
    if(!notes && /\[notenew\d+\]/i.test(source)) fail('Cần dùng nút Gắn chú thích.');
    const target=source.replace(/\[note(new\d+)\]/g,(_,k)=>'[note'+r.ids[k]+']');
    const markers=s=>(s.match(/\[note\d+\]/gi)||[]).join();
    if(!notes && markers(target)!==markers(value.content)) fail('Mã chú thích đã thay đổi.');
    const matches=v=>v.title===r.title && sameContent(v.content,target);
    if(!matches(value)) {
      if(notes && r.started && (value.title!==r.baseTitle||!sameContent(value.content,r.base))) return false;
      fields.set('content',target);
      fields.set('title',r.title);
      fields.set('reason',r.reason||'Cập nhật nội dung');
      r.started=true;
      await persist(job,'Đang lưu '+r.title);
      await http('/action/chapter/update',new URLSearchParams(fields));
      const after=await editor(r.id);
      if(!matches(after.value)) fail('Chưa xác nhận nội dung '+r.title);
      if(!notes && JSON.stringify(after.value.notes)!==JSON.stringify(value.notes)) fail('Chú thích đã đổi.');
      value=after.value;
    }
    if(notes) {
      for(const [nid,text] of Object.entries(original)) {
        if(value.notes[nid]===notes[nid]) continue;
        if(value.notes[nid]!==text) return false;
        if(!r.started) {
          r.started=true;
          await persist(job,'Đang lưu chú thích');
        }
        if(nid in notes) await noteCall('update',token,{note_id:nid,content:notes[nid]});
        else {
          if(new RegExp('\\[note'+nid+'\\]','i').test(target)) fail('Chú thích vẫn còn gắn.');
          await noteCall('destroy',token,{note_id:nid});
        }
      }
      const final=(await editor(r.id)).value;
      const expected=Object.entries(notes).map(([k,v])=>[r.ids[k]||k,v]);
      if(!matches(final)||expected.length!==Object.keys(final.notes).length||expected.some(([k,v])=>final.notes[k]!==v))
        fail('Kiểm tra lại chú thích đã lưu.');
    }
    return true;
  }
  async function bulk(job,state) {
    job.skipped=[];
    for(const r of job.items) {
      if(job.done.includes(r.id)) continue;
      checkStop();
      if(!chapterIn(state,r) || !await editItem(job,r)) job.skipped.push(r.title);
      else job.done.push(r.id);
      await persist(job,'Đã lưu '+job.done.length+'/'+job.items.length);
    }
    await refresh();
  }
  async function admin(msg) {
    return navigator.locks.request(key,{ifAvailable:true},async lock=>{
      if(!lock) fail('Đang xử lý ở tab khác.');
      const old=(await store.get(key))[key];
      if(msg.action==='clearJob') {
        if(old?.status!=='paused'||msg.stamp!==old.stamp) fail('Việc đã thay đổi.');
        payload=null;
        await store.remove(key);
        return {closed:true};
      }
      if(msg.action==='continue') {
        if(!old?.kind || old.status!=='paused'||msg.stamp!==old.stamp) fail('Việc đã thay đổi.');
      } else if(old && old.status!=='complete') fail('Hãy nối hoặc đóng việc dở trước.');
      if(msg.action==='createBook') return createBook(msg);
      const job=msg.action==='continue'?old:{...msg,stamp:crypto.randomUUID(),sentIds:[],done:[]};
      if(job.kind==='delete'||job.book) job.reason=job.reason?.trim()||'N/A';
      busy=true; pause=false; pace=job.pace||0;
      try {
        job.status='running';
        await persist(job,'Đang đối chiếu mục lục');
        await manage(job,msg.retry);
        job.status='complete';
        const skipped=job.skipped||[];
        job.items=[];
        await persist(job,skipped.length?'Đã lưu '+job.done.length+' · Bỏ qua do thay đổi: '+skipped.join(', '):'Đã đối chiếu xong trên Hako.');
      } catch(e) {
        job.status='paused';
        const left=job.kind==='delete' && !job.book && job.items.length-job.sentIds.length;
        await persist(job,e.message+(left?' Còn '+left+' chương chưa gửi.':''));
      } finally { busy=false; }
      return {message:job.message,status:job.status,done:job.done.length,skipped:job.skipped?.length||0};
    });
  }
  async function createBook(msg) {
      const before = await refresh();
      if (before.volumes.some(v => v.name === msg.name)) fail('Tên tập đã có.');
      const doc = parse(await http('/action/book/create/series=' + id));
      const data = form(doc,'/action/book/store',{series_id:id});
      data.set('title',msg.name);
      data.set('download','');
      await http('/action/book/store',new URLSearchParams(data));
      const created = (await refresh()).volumes.filter(v => v.name === msg.name && !before.volumes.some(old => old.id === v.id));
      if (created.length !== 1) fail('Chưa xác nhận được tập mới. Tải lại mục lục.');
      return created[0];
    }
  async function dispatch(msg) {
    if(msg.series!==id) fail('Trang quản lý đã đổi truyện.');
    if(!busy && msg.pace!=null) pace=msg.pace;
    if(msg.action==='inventory') return latest || complete(document);
    if(msg.action==='refresh') return refresh();
    if(msg.action==='pause') {pause=true;return {message:'Tạm dừng sau bước này.'};}
    if(msg.action==='publish') return publish(msg);
    if(['admin','continue','clearJob','createBook'].includes(msg.action)) return admin(msg);
    const target=chapterIn(latest||await complete(document),msg);
    if(!target) fail('Chương đã chuyển tập hoặc không còn.');
    const {value}=await editor(msg.id);
    return msg.action==='backup'?plain(value,target.title,true):value;
  }
  store.get(key).then(data => {
    const job = data[key];
    if (job?.status !== 'running' || busy) return;
    if (job.groups && !job.kind) publish({auto:true}).catch(() => {});
    else navigator.locks.request(key,{ifAvailable:true},lock => {
      if (lock) return persist({...job,status:'paused'},job.kind?'Kiểm tra lại để tiếp tục.':'Chọn lại tệp gốc để kiểm tra tiếp.');
    });
  });
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (sender.id !== chrome.runtime.id) return false;
    dispatch(msg).then(reply, e => reply({error:e.message}));
    return true;
  });
})();
