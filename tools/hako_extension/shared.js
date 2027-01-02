// Selection is by row identity. Chapter numbers can repeat in another volume.
export function publication(rows) {
  const chosen = rows.filter(row => row.selected && !row.confirmed);
  const blocked = chosen.findIndex(row => !row.volume || row.pending);
  const ready = blocked < 0 ? chosen : chosen.slice(0, blocked);
  const counts = new Map();
  for (const row of ready) counts.set(row.volume, (counts.get(row.volume) || 0) + 1);
  return {chosen, ready, counts, first: chosen[blocked], waiting: chosen.length - ready.length};
}

export function matches(row, filter) {
  switch (filter) {
    case 'todo': return !row.confirmed;
    case 'issues': return !row.confirmed && (!row.volume || row.pending);
    case 'selected': return row.selected && !row.confirmed;
    default: return true;
  }
}

export function seriesUrl(value) {
  const url = new URL(value);
  const found = url.pathname.match(/^\/(?:action\/series\/([1-9]\d*)\/manage|(?:truyen|ai-dich|sang-tac)\/([1-9]\d*)(?:-[^/]*)?)\/?$/);
  if (!found || url.protocol !== 'https:' || !['ln.hako.vn','docln.net','docln.sbs'].includes(url.host))
    throw Error('Dán liên kết truyện hoặc trang quản lý Hako.');
  return url.origin + '/action/series/' + (found[1] || found[2]) + '/manage';
}

export function secureImage(value) {
  try {
    const u = new URL(value);
    if (u.protocol === 'https:' && u.hostname !== 'preview.invalid') return u.href;
  } catch {}
  throw Error('Chọn ảnh hoặc nhập liên kết HTTPS.');
}

export function parseChapters(text, filename = '') {
  const source = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
  if (!source) throw Error('Chưa có nội dung chương.');
  const marked = /^\*{3}[ \t]+/.test(source);
  const heading = marked ? /^\*{3}[ \t]+([^\n]+)/gm :
    /^((?:Chương|Chapter|Ch\.?)\s*[0-9]+(?![0-9]|[.,]\d)[^\n]*)$/gimu;
  const entries = [...source.matchAll(heading)];
  if (!entries.length && filename && /\d/.test(filename)) {
    const number = Number(filename.match(/\d+/)[0]);
    return [{number, title:filename.replace(/\.txt$/i,''), body:source}];
  }
  if (!entries.length || entries[0].index !== 0) throw Error('Mở đầu bằng tiêu đề như “Chương 1: Khởi đầu”.');
  return entries.map((m, i) => {
    const title = m[1].trim();
    const number = Number(title.match(/^(?:(?:Chương|Chapter|Ch\.?|C|第)\s*)?(\d+)(?!\d|[.,]\d)/iu)?.[1]);
    const body = source.slice(m.index + m[0].length, entries[i+1]?.index).trim();
    if (!Number.isSafeInteger(number) || !body) throw Error('Kiểm tra số chương và nội dung của “' + title + '”.');
    return {number, title, body};
  });
}

export function importRows(files, book) {
  const rows = [];
  let packed = false;
  for (const file of files) {
    if(file.text.replace(/^\uFEFF/,'').split(/\r?\n/)[0]===backupHeader) {
      packed=true;
      rows.push(...readBackup(file.text,book));
    } else if (/\.json$/i.test(file.name)) {
      const job = JSON.parse(file.text);
      if (files.length !== 1 || !Array.isArray(job.chapters) || !job.chapters.length)
        throw Error('Chọn riêng một gói hako_job.json.');
      if (job.series_id && String(job.series_id) !== book.id) throw Error('Gói thuộc truyện khác.');
      packed = true;
      for (const item of job.chapters) {
        const {chapter_num:number, title, text:body, book_id, images = []} = item;
        if (!Number.isSafeInteger(number) || number < 1 || !title?.trim() || !body?.trim() || !Array.isArray(images))
          throw Error('Gói thiếu số, tên hoặc nội dung chương.');
        rows.push({number, title, body, images, assigned:!!book_id, sourceVolume:String(book_id || '')});
      }
    } else rows.push(...parseChapters(file.text, file.name));
  }
  if (!packed) rows.sort((a,b) => a.number - b.number);
  const known = new Set(book.volumes.map(v => v.id));
  for (const r of rows) {
    r.volume = r.assigned ? (known.has(r.sourceVolume) ? r.sourceVolume : '') : book.volume;
    const same = (book.catalog || []).filter(c => c.volume === r.volume && c.title.normalize() === r.title.normalize());
    r.confirmed = same.length === 1;
    r.selected = rows.length === 1 && !!r.volume && !r.confirmed;
  }
  return rows;
}

export function textMatches(parts, needle) {
  if (!needle) return [];
  const hits = [];
  for (const part of parts) {
    const text = part.data;
    const blocked = [...text.matchAll(/\[note(?:new)?\d+\]|\[\[note:[\s\S]*?\]\]|https?:\/\/[^\s]+/gi)];
    let start = 0;
    while ((start = text.indexOf(needle, start)) >= 0) {
      const end = start + needle.length;
      if (!blocked.some(m => m.index < end && m.index + m[0].length > start))
        hits.push({part, start, end});
      start = end;
    }
  }
  return hits;
}

const sizeOf = s => new TextEncoder().encode(s).byteLength;
const limit = 5_000_000;
function singleBody(row) {
  const lines = row.body.replace(/\[\[note:([\s\S]*?)\]\]/gi,(_,note) =>
    '[[note:' + note.replace(/\s*\r?\n\s*/g,' ') + ']]').split(/\r?\n/).filter(s=>s.trim());
  const parts = [''], notes = [];
  function append(text) { parts[parts.length-1] += text; }
  const escape = text => text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const positions = (row.images || []).map(img => {
    const url = secureImage(img.url || img.source);
    const indices = [];
    for (let i=0;i<=lines.length;i++) {
      if ((img.after ? lines[i-1]?.trim().endsWith(img.after) : i===0) &&
          (img.before ? lines[i]?.trim().startsWith(img.before) : i===lines.length)) indices.push(i);
    }
    if (indices.length !== 1) throw Error('Chưa xác định vị trí ảnh chương ' + row.number);
    return {index:indices[0],url};
  });
  for (let i=0;i<=lines.length;i++) {
    for (const item of positions) if (item.index===i)
      append('<p><img src="' + escape(item.url) + '"></p>');
    if (i===lines.length) break;
    let at = 0;
    append('<p>');
    for (const note of lines[i].matchAll(/\[\[note:([\s\S]*?)\]\]/gi)) {
      const content = note[1].trim();
      if (!content || [...content].length > 500) throw Error('Kiểm tra độ dài chú thích chương ' + row.number);
      append(escape(lines[i].slice(at,note.index)));
      notes.push(content);
      parts.push('');
      at = note.index + note[0].length;
    }
    append(escape(lines[i].slice(at)) + '</p>');
  }
  if (/\[+note/i.test(parts.join(''))) throw Error('Kiểm tra chú thích chương ' + row.number);
  return {parts,notes};
}

export function planPosts(rows) {
  const groups = [], seen = new Set();
  for (const row of rows) {
    const {title,number,volume,body} = row;
    const key = volume + ':' + (row.unnumbered ? title : number);
    if (seen.has(key) || !volume || !body.trim() || !title.trim() || /\r|\n|\[+note/i.test(title))
      throw Error('Kiểm tra tên, số chương hoặc tập của chương ' + number);
    seen.add(key);
    const entry = {number,title};
    const txt = '*** ' + title + '\n' + body + '\n';
    const bytes = sizeOf(txt);
    if (bytes > limit) throw Error('Chương ' + number + ' vượt 5 MB.');
    if (row.images?.length || /^\s*\*{3}|<[a-z/]|^\s*<|\[+note/im.test(body) || title.includes('***')) {
      groups.push({volume,entries:[entry],single:singleBody(row)});
      continue;
    }
    let group = groups.at(-1);
    if (!group || group.single || group.volume!==volume || group.entries.length===20 || group.bytes+bytes+1>limit) {
      group = {volume,entries:[],txt:'',bytes:0};
      groups.push(group);
    }
    const sep = group.entries.length ? '\n' : '';
    group.entries.push(entry);
    group.txt += sep + txt;
    group.bytes += sep.length + bytes;
  }
  return groups;
}

export const backupHeader='# Hako Studio TXT 1';
export function backupBody(text) {
  return text.replace(/^(?=\\|## Tập |[*]{3} |## Chưa gắn )/gm,'\\');
}
export function readBackup(text,book) {
  const rows=[];
  let volume,entry;
  for(const line of text.replace(/\r\n?/g,'\n').split('\n').slice(1)){
    if(line.startsWith('## Tập ')){
      const matches=book.volumes.filter(v=>v.name===line.slice(7));
      volume=matches.length===1?matches[0].id:'';
      entry=null;
    } else if(line.startsWith('*** ')){
      const title=line.slice(4).trim();
      const number=chapterNumber(title);
      entry={title,number:number??rows.length+1,unnumbered:number==null,body:'',assigned:true,sourceVolume:volume};
      rows.push(entry);
    } else if(entry && !line.startsWith('## Chưa gắn ')) entry.body+=line.replace(/^\\/,'')+'\n';
  }
  for(const r of rows) r.body=r.body.trim();
  if(!rows.length || rows.some(r=>!r.title||!r.body)) throw Error('Kiểm tra tên và nội dung chương trong bản sao.');
  return rows;
}
export function chapterNumber(title) {
  const match=title.match(/^(?:(?:Chương|Chapter|Ch\.?|C|第)\s*)?(\d+)(?!\d|[.,]\d)/iu);
  return match?Number(match[1]):null;
}
