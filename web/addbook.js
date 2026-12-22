/* Adding a book (hardcover.add_book, bookfiles.py): Books → Add a book searches Hardcover by title,
   author or ISBN; each result says what Daf and Hardcover already have of it. Picking one puts it on
   Hardcover (Want to read or Reading, or not at all) and in Daf at once, with its file if you give it
   one, which goes into Calibre with the book's Hardcover id and ISBN inside. A book without its file
   has "Find with Shelfmark" and "Add the file" on its page, and says how the file it was sent is getting on. */
(function(){
const C = window.DafCore, { $, esc, api, toast, closeModal } = C;
const A = { hits: [], pick: null, timer: 0, file: null, shelves: null, src: 'hc', free: [], freeN: 0, lib: null,
  sm: [], smN: 0, smBook: null, smReleases: [] };

// The Kindle's shelves (its home folder's folders, as its plugin reported them), Books first.
async function kindleShelves(){
  if (!A.shelves) { try { A.shelves = (await api('/api/kindle/shelves')).shelves; } catch(e){ A.shelves = ['Books']; } }
  return A.shelves;
}
const shelfOptions = (list, pick) => list.map(s => '<option' + (s === pick ? ' selected' : '') + '>' + esc(s) + '</option>').join('');

const srcButton = x => '<button type="button" role="radio" aria-checked="' + (A.src === x[0]) + '" class="' + (A.src === x[0] ? 'on' : '') + '" data-absrc="' + x[0] + '">' + esc(x[1]) + '</button>';
// Another Calibre library on the server (otherlibrary.py) is one more place to look, under its own name.
async function otherLibrary(){
  if (A.lib !== null) return;
  try { A.lib = (await api('/api/otherlibrary')).name || ''; } catch(e){ return; }
  const seg = $('#modal .absrc');
  if (A.lib && seg && !seg.querySelector('[data-absrc="lib"]')) seg.insertAdjacentHTML('beforeend', srcButton(['lib', A.lib]));
}

function open(q, src, paper){
  if (src) A.src = src;
  A.pick = null; A.file = null; A.paper = !!paper;        // paper: from On paper's Add a paper book
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false; m.classList.add('wide');
  m.innerHTML = '<h2>Add a book</h2>' +
    '<div class="seg absrc" role="radiogroup" aria-label="Where">' + [['hc', 'Hardcover'], ['free', 'Public domain'], ['sm', 'Shelfmark']].concat(A.lib ? [['lib', A.lib]] : []).map(srcButton).join('') + '</div>' +
    '<input class="field" id="abq" placeholder="' + (A.src === 'free' || A.src === 'lib' ? 'Title or author' : 'Title, author or ISBN') + '" autocomplete="off" value="' + esc(q || '') + '">' +
    '<div id="abres" class="abres"></div>' +
    '<div style="display:flex;justify-content:flex-end;gap:8px"><button class="btn" data-ab="close">Cancel</button></div>';
  const inp = $('#abq'); inp.focus();
  otherLibrary();
  if (q) find(q);
}

async function find(q){
  const box = $('#abres'); if (!box) return;
  if (!q.trim()) { box.innerHTML = ''; return; }
  if (A.src === 'free') return findFree(q);
  if (A.src === 'sm') return findShelf(q);
  if (A.src === 'lib') return findLib(q);
  box.innerHTML = '<p class="mute tiny" style="margin:0">Searching…</p>';
  try {
    const r = await api('/api/books/find?q=' + encodeURIComponent(q.trim()));
    if (($('#abq') || {}).value !== q) return;            // typed on since
    A.hits = r.hits;
    box.innerHTML = r.hits.length ? r.hits.map((h, i) => {
      const have = h.book_id ? (h.has_file ? 'In your library' : 'In Daf, no file yet') : '';
      const shelf = h.status ? 'On Hardcover: ' + h.status : '';
      return '<button class="abhit" data-abi="' + i + '">' +
        (h.image ? '<img src="' + esc(h.image) + '" alt="" loading="lazy" referrerpolicy="no-referrer">' : '<span class="abnoimg"></span>') +
        '<span class="abt"><b>' + esc(h.title) + '</b><span class="mute tiny">' + esc([h.author, h.year].filter(Boolean).join(' · ')) + '</span>' +
        '<span class="tiny">' + [have && esc(have), shelf && esc(shelf), h.readers && '<span class="mute">' + h.readers.toLocaleString() + (h.readers === 1 ? ' reader' : ' readers') + '</span>'].filter(Boolean).join(' · ') + '</span></span></button>';
    }).join('') : '<p class="mute" style="margin:0">Nothing found</p>';
  } catch(e){ box.innerHTML = '<p class="mute" style="margin:0">' + esc(e.message) + '</p>'; }
}

// Public domain (freebooks.py): Standard Ebooks and Project Gutenberg, each book straight into Calibre.
const SRC = { se: 'Standard Ebooks', pg: 'Project Gutenberg' };
const freeRow = (x, i) => '<div class="abhit fbhit">' +
  (x.cover ? '<img src="' + esc(x.cover) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'),{className:\'abnoimg\'}))">' : '<span class="abnoimg"></span>') +
  '<span class="abt"><b>' + esc(x.title) + '</b><span class="mute tiny">' + esc([x.author, SRC[x.source] || x.format].filter(Boolean).join(' · ')) + '</span></span>' +
  (x.have ? '<a class="btn sm" href="#book/' + encodeURIComponent(x.have) + '" data-ab="close">Open</a>' : '<button type="button" class="btn sm" data-fbadd="' + i + '">Add</button>') +
  '</div>';
async function findFree(q){
  const box = $('#abres'), n = ++A.freeN, by = { se: null, pg: null }, failed = [];
  box.innerHTML = '<p class="mute tiny" style="margin:0">Searching…</p>';
  const draw = () => {
    if (n !== A.freeN || ($('#abq') || {}).value !== q || A.src !== 'free') return;
    const se = by.se || [], keys = new Set(se.map(x => x.key));
    const list = se.concat((by.pg || []).filter(x => !keys.has(x.key))).map((x, i) => [x, i]).sort((a, b) => a[0].rank - b[0].rank || a[1] - b[1]).map(p => p[0]);
    const waiting = !by.se || !by.pg;
    A.free = list;
    box.innerHTML = (failed.length ? '<p class="mute tiny" style="margin:0">' + esc(failed.join(' and ')) + ' didn’t answer</p>' : '') +
      list.map(freeRow).join('') +
      (waiting ? '<p class="mute tiny" style="margin:0">Searching…</p>' : list.length ? '' : '<p class="mute" style="margin:0">Nothing found</p>');
  };
  for (const site of ['pg', 'se']) {
    api('/api/free/search?site=' + site + '&q=' + encodeURIComponent(q.trim()))
      .then(r => { by[site] = r.results; failed.push(...r.failed); }, e => { by[site] = []; failed.push(SRC[site]); })
      .then(draw);
  }
}
async function findLib(q){
  const box = $('#abres'), n = ++A.freeN, mine = () => n === A.freeN && ($('#abq') || {}).value === q && A.src === 'lib';
  box.innerHTML = '<p class="mute tiny" style="margin:0">Searching…</p>';
  try {
    const r = await api('/api/otherlibrary?q=' + encodeURIComponent(q.trim()));
    if (!mine()) return;
    A.free = r.results.map(x => Object.assign(x, { source: 'lib' }));
    box.innerHTML = A.free.map(freeRow).join('') || '<p class="mute" style="margin:0">Nothing found</p>';
  } catch(e){ if (mine()) box.innerHTML = '<p class="mute" style="margin:0">' + esc(e.message) + '</p>'; }
}
async function addFree(btn, force){
  const x = A.free[+btn.dataset.fbadd]; if (!x) return;
  btn.disabled = true; btn.textContent = 'Adding…';
  try {
    const r = await fetch(x.source === 'lib' ? '/api/otherlibrary/add' : '/api/free/add', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source: x.source, id: x.id, title: x.title, author: x.author, force: !!force }) });
    const j = await r.json().catch(() => ({}));
    if (r.status === 409) {
      if (confirm(j.detail + '.\n\nAdd this edition too?')) return addFree(btn, true);
      btn.disabled = false; btn.textContent = 'Add'; return;
    }
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : r.statusText);
    btn.textContent = 'Added'; toast('Added');
  } catch(e){ btn.disabled = false; btn.textContent = 'Add'; toast(e.message); }
}

// Shelfmark (shelfmark.py): its book search, then one of the releases it can send to Calibre.
function drawShelf(){
  const box = $('#abres'); if (!box || A.src !== 'sm') return;
  box.innerHTML = A.sm.length ? A.sm.map((x, i) => {
    const detail = [x.format, x.language, x.size, x.source, x.downloads > 0 && x.downloads.toLocaleString() + ' downloads']
      .filter(v => v !== false && v != null && v !== '').join(' · ');
    const body = (x.cover ? '<img src="' + esc(x.cover) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'),{className:\'abnoimg\'}))">' : '<span class="abnoimg"></span>') +
      '<span class="abt"><b>' + esc(x.title) + '</b><span class="mute tiny">' + esc([x.author, x.year].filter(Boolean).join(' · ')) + '</span>' +
      (detail ? '<span class="mute tiny">' + esc(detail) + '</span>' : '') + '</span>';
    return x.have ? '<div class="abhit fbhit">' + body + '<a class="btn sm" href="#book/' + encodeURIComponent(x.have) + '" data-ab="close">Open</a></div>'
      : x.release_id ? '<div class="abhit fbhit">' + body + '<button class="btn sm" data-smquick="' + i + '">Download</button></div>'
      : '<button class="abhit" data-smbook="' + i + '">' + body + '</button>';
  }).join('') : '<p class="mute" style="margin:0">Nothing found</p>';
}
async function findShelf(q){
  const box = $('#abres'), n = ++A.smN;
  box.innerHTML = '<p class="mute tiny" style="margin:0">Searching…</p>';
  try {
    const r = await api('/api/shelfmark/search?q=' + encodeURIComponent(q.trim()));
    if (n !== A.smN || ($('#abq') || {}).value !== q || A.src !== 'sm') return;
    A.sm = r.hits; A.smBook = null; drawShelf();
  } catch(e){ if (n === A.smN && A.src === 'sm') box.innerHTML = '<p class="mute" style="margin:0">' + esc(e.message) + '</p>'; }
}
const releaseHead = b => '<div style="display:flex;align-items:center;gap:10px"><button class="btn sm" data-smback>Back</button>' +
  '<span class="abt"><b>' + esc(b.title) + '</b><span class="mute tiny">' + esc(b.author) + '</span></span></div>';
async function showReleases(i){
  const b = A.sm[i]; if (!b) return;
  A.smBook = b; A.smReleases = [];
  const box = $('#abres'), n = ++A.smN;
  box.innerHTML = releaseHead(b) + '<p class="mute tiny" style="margin:0">Finding releases…</p>';
  try {
    const r = await api('/api/shelfmark/releases?provider=' + encodeURIComponent(b.provider) + '&book_id=' + encodeURIComponent(b.id) +
      '&title=' + encodeURIComponent(b.title) + '&author=' + encodeURIComponent(b.author));
    if (n !== A.smN || A.smBook !== b || A.src !== 'sm') return;
    A.smReleases = r.releases;
    box.innerHTML = releaseHead(b) + (r.errors.length ? '<p class="mute tiny" style="margin:0">Some sources didn’t answer</p>' : '') +
      (r.releases.length ? r.releases.map((x, j) => '<div class="abhit fbhit smrel"><span class="abt"><b>' + esc(x.title) + '</b>' +
        '<span class="mute tiny">' + esc([x.format, x.language, x.size, x.source, x.seeders != null && x.seeders + ' seeders',
          x.downloads > 0 && x.downloads.toLocaleString() + ' downloads'].filter(v => v !== false && v != null && v !== '').join(' · ')) + '</span></span>' +
        '<button class="btn sm" data-smadd="' + j + '">Download</button></div>').join('') : '<p class="mute" style="margin:0">Nothing found</p>');
  } catch(e){ if (n === A.smN && A.smBook === b && A.src === 'sm') box.innerHTML = releaseHead(b) + '<p class="mute" style="margin:0">' + esc(e.message) + '</p>'; }
}
async function downloadShelf(btn, x){
  if (!x) return;
  btn.disabled = true; btn.textContent = 'Queueing…';
  try {
    await api('/api/shelfmark/download', { method: 'POST', body: JSON.stringify({ id: x.release_id || x.id }) });
    btn.textContent = 'Queued'; toast('Queued in Shelfmark');
  } catch(e){ btn.disabled = false; btn.textContent = 'Download'; toast(e.message); }
}

// A paper copy on my shelves (paperbooks.py), for the book that's being added.
const paperRow = () => '<div class="prow"><div class="d"><b>Paper copy</b></div><div class="seg" role="radiogroup" aria-label="Paper copy">' +
  [[true, 'Yes'], [false, 'No']].map(x => '<button type="button" role="radio" aria-checked="' + (x[0] === A.paper) + '" class="' + (x[0] === A.paper ? 'on' : '') + '" data-abpaper="' + x[0] + '">' + x[1] + '</button>').join('') + '</div></div>';
async function paperOn(bid){
  if (A.paper) await api('/api/books/' + encodeURIComponent(bid) + '/paper', { method: 'PUT', body: JSON.stringify({ on: true }) });
}

function choose(i){
  const h = A.hits[i]; if (!h) return;
  if (h.book_id && h.has_file) {
    if (A.paper) { paperOn(h.book_id).then(() => { closeModal(); toast('On paper'); location.hash = 'book/' + encodeURIComponent(h.book_id); }, e => toast(e.message)); return; }
    closeModal(); location.hash = 'book/' + encodeURIComponent(h.book_id); return;
  }
  A.pick = h;
  const m = $('#modal');
  const st = h.status_id ? 0 : 1;                          // already on a Hardcover shelf: leave it there
  m.innerHTML = '<h2>' + esc(h.title) + '</h2><span class="mute">' + esc([h.author, h.year].filter(Boolean).join(' · ')) + '</span>' +
    (h.status ? '<p class="mute tiny" style="margin:0">On Hardcover: ' + esc(h.status) + '</p>' :
      '<div class="prow"><div class="d"><b>On Hardcover</b></div>' +
      '<div class="seg" role="radiogroup" aria-label="On Hardcover">' + [[1, 'Want to read'], [2, 'Reading'], [0, 'Not on Hardcover']].map(x =>
        '<button type="button" role="radio" aria-checked="' + (x[0] === st) + '" class="' + (x[0] === st ? 'on' : '') + '" data-abst="' + x[0] + '">' + x[1] + '</button>').join('') + '</div></div>') +
    '<div class="prow"><div class="d"><b>The book’s file</b></div>' +
      '<label class="btn sm">' + '<span id="abfname">Choose a file</span><input type="file" id="abfile" accept=".epub,.kepub,.mobi,.azw3,.fb2,.cbz,.pdf" hidden></label></div>' +
    '<div class="prow" id="abkindle" hidden><div class="d"><b>Put it on the Kindle</b></div>' +
      '<select class="field" id="abshelf" style="width:auto"><option value="">Not now</option></select></div>' + paperRow() +
    '<div style="display:flex;justify-content:flex-end;gap:8px"><button class="btn" data-ab="back">Back</button><button class="btn primary" data-ab="add">' + (h.book_id ? 'Add the file' : 'Add to Daf') + '</button></div>';
  A.status = h.status ? 0 : st;
}

async function add(btn){
  const h = A.pick; if (!h) return;
  btn.disabled = true; btn.textContent = 'Adding…';
  try {
    const shelf = A.file ? (($('#abshelf') || {}).value || '') : '';
    const bid = h.book_id || (await api('/api/books/add', { method: 'POST', body: JSON.stringify({ hc_book_id: h.id, status: A.status, kindle_shelf: shelf || null }) })).book_id;
    if (A.file) await upload(bid, A.file, false, shelf);
    await paperOn(bid);
    closeModal();
    toast(A.file ? 'Added' : 'Added to Daf' + (A.status === 1 ? ' and Want to read' : A.status === 2 ? ' and Reading' : ''));
    location.hash = 'book/' + encodeURIComponent(bid);
  } catch(e){ toast(e.message); btn.disabled = false; btn.textContent = 'Add to Daf'; }
}

// The file to Calibre for this Daf book. Calibre having it already asks before sending another.
async function upload(bookId, file, force, shelf){
  const fd = new FormData(); fd.append('file', file); if (force) fd.append('force', '1'); if (shelf) fd.append('kindle_shelf', shelf);
  const r = await fetch('/api/books/' + encodeURIComponent(bookId) + '/file', { method: 'POST', body: fd, credentials: 'same-origin' });
  const j = await r.json().catch(() => ({}));
  if (r.status === 409) {
    if (confirm(j.detail + '.\n\nSend this file to Calibre anyway?')) return upload(bookId, file, true, shelf);
    throw new Error(j.detail);
  }
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : r.statusText);
  return j;
}

// On a book's page: its file (when it has none), and the Kindle.
function sections(b){
  return b.kind === 'book' ? fileSection(b) + kindleSection(b) : '';
}
function kindleSection(b){
  const k = b.kindle;
  const on = b.on_kindle, waiting = k && !k.delivered && !k.error;
  if (!b.has_file && !(b.file && !b.file.error) && !k && !on) return '';
  let state, acts = '';
  if (on && !waiting) { state = 'On the Kindle, in ' + esc(on.shelf || 'its home folder') + '.';
    acts = '<select class="field" id="kshelf" style="width:auto"><option>' + esc(on.shelf || 'Books') + '</option></select><button class="btn sm" data-kput="' + esc(b.id) + '">Move</button>';
    kindleShelves().then(list => { const sel = $('#kshelf'); if (sel) sel.innerHTML = shelfOptions(list, list.includes(on.shelf) ? on.shelf : list[0]); }); }
  else if (k && k.delivered) { state = 'On the Kindle, in ' + esc(k.shelf) + ', since ' + esc(C.ago(k.delivered)) + '.'; acts = '<button class="btn sm" data-kput="' + esc(b.id) + '" data-again="' + esc(k.shelf) + '">Send it again</button>'; }
  else if (k && k.after_file) { state = 'Waiting for Calibre · ' + esc(k.shelf); acts = '<button class="btn sm" data-kcancel="' + esc(b.id) + '">Don’t</button>'; }
  else if (k && k.error) { state = 'The Kindle couldn’t take it: ' + esc(k.error) + '.'; acts = '<button class="btn sm" data-kput="' + esc(b.id) + '" data-again="' + esc(k.shelf) + '">Try again</button><button class="btn sm" data-kcancel="' + esc(b.id) + '">Forget it</button>'; }
  else if (k) { state = 'Waiting for the Kindle · ' + esc(k.shelf); acts = '<button class="btn sm" data-kcancel="' + esc(b.id) + '">Cancel</button>'; }
  else { state = '';
    acts = '<select class="field" id="kshelf" style="width:auto"><option>Books</option></select><button class="btn sm primary" data-kput="' + esc(b.id) + '">Put it on the Kindle</button>';
    kindleShelves().then(list => { const sel = $('#kshelf'); if (sel) sel.innerHTML = shelfOptions(list, list.includes('Books') ? 'Books' : list[0]); }); }
  return '<section class="card" id="bkindle"><div class="cardh"><h2>The Kindle</h2></div>' + (state ? '<p class="mute" style="margin:0">' + state + '</p>' : '') +
    '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' + acts + '</div></section>';
}
// When it has no file: add one, and how the last one is getting on.
function fileSection(b){
  if (b.has_file) return '';
  const f = b.file;
  const state = !f ? 'No file'
    : f.error ? 'The file didn’t make it: ' + esc(f.error)
    : f.cal_id ? 'In Calibre'
    : 'Sent ' + esc(C.ago(f.created)) + ' · “' + esc(f.name) + '”';
  return '<section class="card" id="bfile"><div class="cardh"><h2>The book’s file</h2></div><p class="mute" style="margin:0">' + state + '</p>' +
    '<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm" data-smfind="' + esc([b.title, b.author].filter(Boolean).join(' ')) + '">Find with Shelfmark</button>' +
    '<label class="btn sm">Add the file<input type="file" data-bfile="' + esc(b.id) + '" accept=".epub,.kepub,.mobi,.azw3,.fb2,.cbz,.pdf" hidden></label></div></section>';
}

document.addEventListener('input', e => {
  if (e.target.id !== 'abq') return;
  clearTimeout(A.timer); const q = e.target.value; A.timer = setTimeout(() => find(q), 350);
});
document.addEventListener('keydown', e => {
  if (e.target.id === 'abq' && e.key === 'Enter') { e.preventDefault(); clearTimeout(A.timer); find(e.target.value); }
});
document.addEventListener('change', async e => {
  if (e.target.id === 'abfile' && e.target.files[0]) {
    A.file = e.target.files[0]; $('#abfname').textContent = A.file.name;
    const row = $('#abkindle'); if (row) { row.hidden = false; const list = await kindleShelves(); $('#abshelf').innerHTML = '<option value="">Not now</option>' + shelfOptions(list, list.includes('Books') ? 'Books' : list[0]); }
    return;
  }
  const bid = e.target.dataset && e.target.dataset.bfile;
  if (bid && e.target.files[0]) {
    try { await upload(bid, e.target.files[0]); toast('Sent to Calibre'); C.load(true); }
    catch(err){ toast(err.message); }
  }
});
document.addEventListener('click', async e => {
  const k = e.target.closest && e.target.closest('[data-kput],[data-kcancel]');
  if (k) {
    try {
      if (k.dataset.kcancel) { await api('/api/books/' + encodeURIComponent(k.dataset.kcancel) + '/kindle', { method: 'DELETE' }); toast('Cancelled'); }
      else { const shelf = k.dataset.again || (($('#kshelf') || {}).value || 'Books');
        const r = await api('/api/books/' + encodeURIComponent(k.dataset.kput) + '/kindle', { method: 'POST', body: JSON.stringify({ shelf }) });
        toast(r.moved ? 'Moving it to ' + r.moved : r.there ? 'It’s on the Kindle already' : r.kindle && r.kindle.after_file ? 'Waiting for Calibre' : 'Queued for the Kindle'); }
      C.load(true);
    } catch(err){ toast(err.message); }
    return;
  }
  const sw = e.target.closest && e.target.closest('[data-absrc]');
  if (sw) {
    A.src = sw.dataset.absrc;
    sw.parentNode.querySelectorAll('button').forEach(b => { const on = b === sw; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    const inp = $('#abq'); inp.placeholder = A.src === 'free' || A.src === 'lib' ? 'Title or author' : 'Title, author or ISBN'; inp.focus();
    find(inp.value); return;
  }
  const smf = e.target.closest && e.target.closest('[data-smfind]');
  if (smf) { open(smf.dataset.smfind, 'sm'); return; }
  const smback = e.target.closest && e.target.closest('[data-smback]');
  if (smback) { A.smBook = null; A.smReleases = []; A.smN++; drawShelf(); return; }
  const smb = e.target.closest && e.target.closest('[data-smbook]');
  if (smb) { showReleases(+smb.dataset.smbook); return; }
  const sma = e.target.closest && e.target.closest('[data-smadd]');
  if (sma) { downloadShelf(sma, A.smReleases[+sma.dataset.smadd]); return; }
  const smq = e.target.closest && e.target.closest('[data-smquick]');
  if (smq) { downloadShelf(smq, A.sm[+smq.dataset.smquick]); return; }
  const fb = e.target.closest && e.target.closest('[data-fbadd]');
  if (fb) { addFree(fb); return; }
  const ap = e.target.closest && e.target.closest('[data-abpaper]');
  if (ap) { A.paper = ap.dataset.abpaper === 'true'; ap.parentNode.querySelectorAll('[data-abpaper]').forEach(x => { const on = x === ap; x.classList.toggle('on', on); x.setAttribute('aria-checked', on); }); return; }
  const t = e.target.closest && e.target.closest('[data-ab],[data-abi],[data-abst],[data-act="addbook"]'); if (!t) return;
  if (t.dataset.act === 'addbook') { open(''); return; }
  if (t.dataset.abi != null) { choose(+t.dataset.abi); return; }
  if (t.dataset.abst != null) { A.status = +t.dataset.abst; t.parentNode.querySelectorAll('[data-abst]').forEach(x => { const on = x === t; x.classList.toggle('on', on); x.setAttribute('aria-checked', on); }); return; }
  const a = t.dataset.ab;
  if (a === 'close') closeModal();
  else if (a === 'back') open(($('#abq') || {}).value || (A.pick && A.pick.title) || '', null, A.paper);
  else if (a === 'add') add(t);
});

C.AddBook = { open, fileSection, sections };
})();
