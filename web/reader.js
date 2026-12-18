/* Daf reader (Phases 4–5): the Feed (FreshRSS, or Daf's own reading of the feeds), the Library (Daf's own; Karakeep's before), the reading
   view with highlights, notes, Ask and read-aloud, and ⌘K search. */
(function(){
'use strict';
// Daf reads the feeds itself (rss.py) once it's been moved off FreshRSS; the counts say which.
const byDaf = () => !!(R.counts && R.counts.feed_reader === 'daf');
const C = window.DafCore, H = C.HL, K = C.Keys;
const { api, esc, toast, $, $$, epochDate, ago, shortTitle, I } = C;
const R = { tabs: { feed: 'unseen', library: 'inbox' }, list: null, sel: null, multi: new Set(), anchor: null, selecting: false, filters: { feed: {}, library: {} }, doc: null, focus: 0, panel: 'info', toc: true,
            lastActive: Date.now(), tts: { on: false, playing: false, i: 0, audio: null }, counts: null, progT: 0 };
const KIND = { article: 'Articles', email: 'Emails', video: 'Videos', tweet: 'Tweets', pdf: 'PDFs', podcast: 'Podcasts' };
const ICON = {
  feed: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 15.5h.01M4.5 10a5.5 5.5 0 0 1 5.5 5.5M4.5 4.5a11 11 0 0 1 11 11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  article: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 3.5h7l3 3v10H5z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M7.5 10h5M7.5 13h5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  video: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="5" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M8.5 7.8v4.4l3.6-2.2z" fill="currentColor"/></svg>',
  tweet: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 5h12v8H9l-3 3v-3H4z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>',
  pdf: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 3.5h7l3 3v10H5z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M12 3.5v3h3" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>',
  search: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="5.5" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M13 13l4 4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  later: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M10 6v4l2.5 2" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  trash: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 6h12M8 6V4.5h4V6M5.5 6l.8 10h7.4l.8-10M8.5 9v4.5M11.5 9v4.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  done: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4" width="14" height="4" rx="1" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M4.5 8v7.5h11V8M8 11h4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  save: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 3.5h9v13l-4.5-3-4.5 3z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  ext: '<svg width="15" height="15" viewBox="0 0 20 20" aria-hidden="true"><path d="M11 4h5v5M16 4l-7 7M14 12v4H4V6h4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  listen: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 8h3l4-3.5v11L7 12H4z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M14 7.5a3.5 3.5 0 0 1 0 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  panel: '<svg width="17" height="17" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4" width="14" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M12.5 4v12" stroke="currentColor" stroke-width="1.6"/></svg>',
  play: '<svg width="15" height="15" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5v11l9-5.5z" fill="currentColor"/></svg>',
  pause: '<svg width="15" height="15" viewBox="0 0 14 14" aria-hidden="true"><rect x="2.2" y="1.5" width="3.4" height="11" rx="1" fill="currentColor"/><rect x="8.4" y="1.5" width="3.4" height="11" rx="1" fill="currentColor"/></svg>',
  chev: '<svg class="chev" width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 8l4.5 4.5L14.5 8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  dots: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="5" cy="10" r="1.5" fill="currentColor"/><circle cx="10" cy="10" r="1.5" fill="currentColor"/><circle cx="15" cy="10" r="1.5" fill="currentColor"/></svg>',
  check: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  refresh: '<svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 6.5A6.2 6.2 0 1 0 16.2 11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M16 2.8v4h-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  close: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
  email: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4.5" width="14" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M3.5 6l6.5 5 6.5-5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>',
  star: on => '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.8l2.2 4.6 5 .7-3.6 3.5.9 5-4.5-2.4-4.5 2.4.9-5L2.8 8.1l5-.7z" fill="' + (on ? 'currentColor' : 'none') + '" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  up: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 12.5l5-5 5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  down: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 7.5l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  area: '<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M2.5 8 10 4.5 17.5 8 10 11.5zM5.5 9.6v3.6c1.4 1.3 2.9 2 4.5 2s3.1-.7 4.5-2V9.6M17.5 8v4.2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
};
const KIND_STAR = 'starred';
const rtl = t => { const s = String(t || ''); const h = (s.match(/[֐-׿]/g) || []).length; return h > 0 && h > s.replace(/\s/g, '').length * 0.3; };
const dirAttr = t => rtl(t) ? ' dir="rtl" lang="he"' : '';
const hue = s => [...String(s || '?')].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 11);
const store = { get(k, d){ try { const v = localStorage.getItem('daf.' + k); return v == null ? d : JSON.parse(v); } catch(e){ return d; } }, set(k, v){ try { localStorage.setItem('daf.' + k, JSON.stringify(v)); } catch(e){} } };

/* ---------- typography preferences (Aa) ---------- */
function applyType(){
  const r = document.documentElement, t = store.get('type', {});
  r.dataset.font = t.font === 'book' ? 'serif' : (t.font || 'serif');
  if (C.Themes) r.style.setProperty('--read', C.Themes.stack(r.dataset.font));      // any of the typefaces, your own too
  r.style.setProperty('--read-size', (t.size || 20) + 'px');
  r.style.setProperty('--measure', (t.measure || 38) + 'rem');
  r.style.setProperty('--read-lh', String(t.spacing || 1.6));
  window.dispatchEvent(new Event('daf-type'));
}
applyType();

// Bold word starts (Aa; hl.js H.bionic) over an article's words, and again as its text changes (a
// transcript coming in, a highlight made).
let bioObs = null, bioT = null;
function bionicDoc(){
  if (bioObs) { bioObs.disconnect(); bioObs = null; }
  const el = document.querySelector('#main .rv .doc'), on = !!store.get('type', {}).bionic;
  if (!H || !H.bionic) return;
  if (!el) { H.bionic(document.body, false); return; }
  H.bionic(el, on);
  if (!on) return;
  bioObs = new MutationObserver(() => { clearTimeout(bioT); bioT = setTimeout(() => { const e = document.querySelector('#main .rv .doc'); if (e && store.get('type', {}).bionic) H.bionic(e, true); }, 250); });
  bioObs.observe(el, { childList: true, subtree: true, characterData: true });
}
window.addEventListener('daf-type', bionicDoc);

/* ---------- sidebar sections ---------- */
// The sidebar's counts: the kept ones at once, then the network's.
async function refreshCounts(){
  if (!R.counts) try { const m = window.caches && await (await caches.open('daf-data-v1')).match(new URL('/api/docs/counts', location.href).href); if (m) { R.counts = await m.json(); C.renderSide(); } } catch(e){}
  try { R.counts = await api('/api/docs/counts'); C.renderSide(); } catch(e){}
}
C.navSearch = () => '<button class="nv" data-act="palette">' + ICON.search + '<span>Search</span><span class="ct"><span class="kbd">⌘K</span></span></button>';
// The sidebar's Library and Feed rows (app.js renderSide): each opens to its kinds or its folders, as
// plain rows under it; the arrow beside it keeps that open or shut on this device.
const CHEV = open => '<svg width="14" height="14" viewBox="0 0 20 20" aria-hidden="true"><path d="' + (open ? 'M5 8l5 5 5-5' : 'M8 5l5 5-5 5') + '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const LIB_ICON = '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4.5 4v12M8.5 4v12M12 4.8l3.6 11"/></svg>';
const navOn = (a, b) => { const rt = C.S.route || []; return rt[0] === a && (b == null || decodeURIComponent(rt[1] || '') === b) ? ' on' : ''; };
C.navLibrary = () => {
  const rt = C.S.route || [], k = R.counts || { feed: {}, library: {}, feed_total: '' };
  const kinds = ['article', ...(k.emails_on || (k.library || {}).email ? ['email'] : []), 'video', 'tweet', 'pdf'];
  const open = store.get('libOpen', false);
  const total = kinds.reduce((a, x) => a + (+(k.library || {})[x] || 0), 0);
  return '<div class="nvrow"><button class="nv' + (rt[0] === 'library' && !rt[1] ? ' on' : '') + '" data-go="library">' + LIB_ICON + '<span>Library</span><span class="ct">' + (total || '') + '</span></button>' +
      '<button class="nvx" data-act="libopen" aria-expanded="' + open + '" aria-label="' + (open ? 'Hide' : 'Show') + ' the kinds" title="Articles, videos and the rest">' + CHEV(open) + '</button></div>' +
    (open ? kinds.map(x => '<button class="nv sub' + navOn('library', x) + '" data-go="library/' + x + '"><span>' + KIND[x] + '</span><span class="ct">' + ((k.library || {})[x] || '') + '</span></button>').join('') +
      (R.views || []).map(v => '<button class="nv sub' + navOn('view', v.id) + '" data-go="view/' + encodeURIComponent(v.id) + '" title="A saved view"><span>' + esc(v.name) + '</span></button>').join('') : '');
};
// Under Feed: what's pinned there (the Feeds page, feeds.js), folders and single feeds, in their order;
// with FreshRSS still reading the feeds, every folder.
C.navFeed = () => {
  const rt = C.S.route || [], k = R.counts || { feed: {}, library: {}, feed_total: '' };
  const pins = Array.isArray(k.feed_pins) ? k.feed_pins.filter(p => !k.feed_pins_hide_empty || p.count || navOn('feed', p.key.startsWith('folder:') ? p.key.slice(7) : p.key))
    : Object.keys(k.feed || {}).filter(Boolean).sort().map(c => ({ key: 'folder:' + c, name: c, count: k.feed[c] }));
  const open = store.get('catsOpen', true);
  const row = p => { const arg = p.key.startsWith('folder:') ? p.key.slice(7) : p.key;
    return '<button class="nv sub' + (p.key.startsWith('feed/') ? ' subfeed' : '') + navOn('feed', arg) + '" data-go="feed/' + encodeURIComponent(arg) + '" data-fkey="' + esc(p.key) + '">' +
      (p.key.startsWith('feed/') ? srcIcon({ title: p.name, icon: p.icon }) : '') + '<span' + dirAttr(p.name) + '>' + esc(p.name) + '</span><span class="ct">' + (p.count || '') + '</span></button>'; };
  return '<div class="nvrow"><button class="nv' + (rt[0] === 'feed' && !rt[1] ? ' on' : '') + '" data-go="feed">' + ICON.feed + '<span>Feed</span><span class="ct">' + (k.feed_total || '') + '</span></button>' +
      (pins.length ? '<button class="nvx" data-act="cats" aria-expanded="' + open + '" aria-label="' + (open ? 'Hide' : 'Show') + ' the folders" title="Folders">' + CHEV(open) + '</button>' : '') + '</div>' +
    (open ? pins.map(row).join('') : '');
};

/* ---------- Add: a link, a book or a PDF, as in Readwise's Add menu ---------- */
function openAdd(file, url){
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false;
  m.innerHTML = '<h2>Add to Daf</h2>' +
    '<form id="addlink" class="addrow"><input class="field" id="addurl" type="url" inputmode="url" placeholder="Paste a link" autocomplete="off" value="' + esc(url || '') + '"><button class="btn primary" type="submit">Save</button></form>' +
    '<div class="addfeed"><span class="mute tiny">Feed folder</span><select class="field sm" id="addfolder" aria-label="Feed folder"><option value="">no folder</option></select><button class="btn sm" type="button" id="addfollow">Follow</button></div>' +
    '<label class="adddrop" id="adddrop"><input type="file" id="addfile" accept=".epub,.kepub,.mobi,.azw3,.azw,.fb2,.cbz,.pdf" multiple hidden><b>Drop books or PDFs here</b><span class="mute tiny">or click to choose</span></label>' +
    '<div id="addstatus" class="tiny" role="status"></div><div style="display:flex;justify-content:flex-end"><button class="btn" data-act="close">Close</button></div>';
  if (C.Learn) C.Learn.addPicker(m);                 // Learn: which area it goes into (learn.js)
  if (file) uploadFiles(Array.isArray(file) ? file : [file]); else $('#addurl').focus();
  api('/api/feed/folders?hidden=1').then(r => { const s = $('#addfolder'); if (s) s.innerHTML = '<option value="">no folder</option>' + r.folders.filter(f => f !== 'Uncategorized').map(f => '<option>' + esc(f) + '</option>').join(''); }).catch(() => {});
}
document.addEventListener('click', async e => {
  if (e.target.id !== 'addfollow') return;
  const url = $('#addurl').value.trim(), st = $('#addstatus');
  if (!url) { st.textContent = 'Paste a link first'; $('#addurl').focus(); return; }
  st.textContent = byDaf() ? 'Looking for its feed…' : 'Asking FreshRSS…'; e.target.disabled = true;
  try { const r = await api('/api/add/feed', { method:'POST', body:JSON.stringify({ url, folder:$('#addfolder').value }) }); st.innerHTML = 'Following <b>' + esc(r.name) + '</b>';
    const area = C.Learn && C.Learn.chosen(); if (area) await C.Learn.put(area, { feed: url }).catch(() => {});
    $('#addurl').value = ''; }
  catch(err){ st.textContent = err.message; }
  e.target.disabled = false;
});
// Several dropped at once go one after another, each with its own line.
async function uploadFiles(files){
  const st = $('#addstatus'); if (!st) return;
  if (files.length === 1) return uploadFile(files[0]);
  st.innerHTML = '';
  for (const f of files) {
    const line = document.createElement('div'); st.appendChild(line);
    await uploadFile(f, line);
  }
}
async function uploadFile(f, line){
  const st = line || $('#addstatus'); if (!st) return;
  st.textContent = 'Uploading ' + f.name + '…';
  const fd = new FormData(); fd.append('file', f);
  try {
    const r = await fetch('/api/add/file', { method:'POST', body:fd, credentials:'same-origin' });
    const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || r.statusText);
    if (j.where === 'books') st.innerHTML = '<b>' + esc(j.name) + '</b> · on its way into Calibre';
    else { st.innerHTML = 'Saved to the Library. ' + (j.id ? '<a href="#read/' + encodeURIComponent(j.id) + '" data-act="close">Open it</a>' : ''); refreshCounts(); }
  } catch(e){ st.textContent = e.message; }
}
document.addEventListener('submit', async e => {
  if (e.target.id !== 'addlink') return; e.preventDefault();
  const url = $('#addurl').value.trim(), st = $('#addstatus'); if (!url) return;
  st.textContent = 'Saving…';
  try {
    const r = await api('/api/add/link', { method:'POST', body:JSON.stringify({ url }) });
    const area = C.Learn && C.Learn.chosen(); if (area) await C.Learn.put(area, r.id ? { ref: 'doc:' + r.id } : { url }).catch(() => {});
    st.innerHTML = r.where === 'library' ? 'Saved to the Library. ' + (r.id ? '<a href="#read/' + encodeURIComponent(r.id) + '" data-act="close">Open it</a>' : '') : 'Saves on the next sync';
    $('#addurl').value = ''; refreshCounts();
    if (R.list && R.list.where === 'library') listView(R.list.where, R.list.arg);
  } catch(err){ st.textContent = err.message; }
});
document.addEventListener('change', e => { if (e.target.id === 'addfile' && e.target.files.length) uploadFiles([...e.target.files]); });
// Drop files anywhere on Daf (several at once), or a link dragged from another tab; or paste a link
// outside a text field. A drag that starts inside Daf (text, a picture) isn't one.
let dragN = 0, dragInside = false;
document.addEventListener('dragstart', () => { dragInside = true; });
document.addEventListener('dragend', () => { dragInside = false; });
const dropKind = e => { const t = [...((e.dataTransfer && e.dataTransfer.types) || [])]; return dragInside ? null : t.includes('Files') ? 'files' : t.includes('text/uri-list') ? 'link' : null; };
window.addEventListener('dragenter', e => { if (!dropKind(e)) return; dragN++; document.body.classList.add('dropping'); });
window.addEventListener('dragleave', e => { if (!dropKind(e)) return; if (--dragN <= 0) { dragN = 0; document.body.classList.remove('dropping'); } });
window.addEventListener('dragover', e => { if (dropKind(e)) e.preventDefault(); });
// Any drop ends the drag, even one a drop zone keeps for itself (Preferences → Import): the count and the overlay reset first.
window.addEventListener('drop', () => { dragN = 0; document.body.classList.remove('dropping'); }, true);
window.addEventListener('drop', e => {
  const kind = dropKind(e); if (!kind) return; e.preventDefault(); dragN = 0; document.body.classList.remove('dropping');
  if ($('#app').classList.contains('loggedout')) return;
  if (kind === 'link') {
    const urls = [...new Set((e.dataTransfer.getData('text/uri-list') || '').split(/\r?\n/).map(l => l.trim()).filter(l => /^https?:\/\//.test(l)))];
    if (!urls.length) return;
    if (urls.length === 1) { openAdd(null, urls[0]); const f = $('#addlink'); if (f && f.requestSubmit) f.requestSubmit(); return; }
    // Several links at once (a selection of tabs): each is saved, one after another.
    openAdd(); const st = $('#addstatus');
    (async () => { let n = 0; for (const url of urls) { try { await api('/api/add/link', { method:'POST', body:JSON.stringify({ url }) }); n++; } catch(err){} if (st) st.textContent = 'Saved ' + n + ' of ' + urls.length + '…'; }
      if (st) st.textContent = 'Saved ' + n + ' of ' + urls.length + ' links to the Library.'; refreshCounts(); })();
    return;
  }
  const files = [...e.dataTransfer.files]; if (!files.length) return;
  if ($('#adddrop') && !$('#modal').hidden) uploadFiles(files); else openAdd(files);
});
document.addEventListener('paste', e => {
  const tag = (e.target.tagName || '').toLowerCase(); if (tag === 'input' || tag === 'textarea' || e.target.isContentEditable) return;
  if (!$('#modal').hidden || $('#app').classList.contains('loggedout')) return;
  const t = (e.clipboardData && e.clipboardData.getData('text') || '').trim();
  if (/^https?:\/\/\S+$/.test(t)) { e.preventDefault(); openAdd(null, t); }
});

/* ---------- lists ---------- */
// A row's square: the post's picture, else (a Feed row) its site's icon, else a coloured letter. A
// picture or an icon that won't load gives way to the next one.
function thumb(d){
  const letter = rtl(d.title) ? 'ע' : (d.source || d.title || '?').replace(/^(the |r\/)/i, '').charAt(0).toUpperCase();
  const tile = '<span class="thumb" style="background:hsl(' + hue(d.source || d.title) + ' 34% 42%)">' + esc(letter) + '</span>';
  const img = (src, next, more) => '<img src="' + esc(src) + '" alt="" loading="lazy"' + (more || '') + ' data-next="' + esc(next) + '" onerror="this.parentNode.outerHTML=this.dataset.next">';
  const icon = d.feed_icon ? '<span class="thumb ficon">' + img('/api/feed/icon/' + d.feed_icon, tile, ' class="fi"') + '</span>' : tile;
  return d.thumb ? '<span class="thumb">' + img(d.thumb, icon, ' referrerpolicy="no-referrer"') + '</span>' : icon;
}
// The site's icon by its name, on a Feed row whose square shows the post's picture.
const srcName = d => d.source ? (d.thumb && d.feed_icon ? '<img class="mico fi" src="/api/feed/icon/' + esc(d.feed_icon) + '" alt="" loading="lazy" onerror="this.remove()">' : '') + '<bdi>' + esc(d.source) + '</bdi>' : '';
// A dark icon on a clear ground (GitHub's) all but vanishes on a dark theme: it gets a light plate
// there, as NetNewsWire does. Each icon is looked at once, from its pixels.
const darkIcons = new Map();
document.addEventListener('load', e => {
  const im = e.target;
  if (!im.classList || !im.classList.contains('fi')) return;
  const src = im.getAttribute('src');
  if (!darkIcons.has(src)) {
    let dark = false;
    try {
      const n = 24, cv = document.createElement('canvas'); cv.width = cv.height = n;
      const cx = cv.getContext('2d', { willReadFrequently: true }); cx.drawImage(im, 0, 0, n, n);
      const p = cx.getImageData(0, 0, n, n).data; let clear = 0, a = 0, lum = 0;
      for (let i = 0; i < p.length; i += 4) {
        if (p[i + 3] < 40) { clear++; continue; }
        a += p[i + 3]; lum += p[i + 3] * (0.2126 * p[i] + 0.7152 * p[i + 1] + 0.0722 * p[i + 2]);
      }
      dark = clear > n * n * 0.15 && a > 0 && lum / a < 60;
    } catch(err){}
    darkIcons.set(src, dark);
  }
  im.classList.toggle('dk', darkIcons.get(src));
}, true);
function rowHTML(d){
  const feed = d.where_ === 'feed';
  const tip = (label, a) => label + K.tip('list', a);
  const acts = (feed ? [['save', tip('Save to Library', 'save'), ICON.save], ['seen', d.status === 'seen' ? 'Mark unseen' : tip('Mark seen', 'archive'), ICON.done]]
    : [['star', tip(d.starred ? 'Off the Shortlist' : 'Shortlist', 'star'), ICON.star(!!d.starred)], ['later', tip('Later', 'later'), ICON.later], ['archive', d.status === 'archive' ? 'Back to Inbox' : tip('Archive', 'archive'), ICON.done]])
    .concat([['delete', tip('Delete', 'delete'), ICON.trash]]);
  // the words after the folder in one run, so they wrap as a line of text (the site's icon with them); a
  // Hebrew name is set apart, so "· 4 min" stays after it
  const words = [srcName(d), d.author && d.author !== d.source ? '· <bdi>' + esc(d.author) + '</bdi>' : '',
    d.kind === 'podcast' ? '· episode' : d.mins ? '· ' + d.mins + ' min' : '', d.progress >= 1 ? '· ' + Math.round(d.progress) + '%' : '',
    d.highlights ? '· ' + d.highlights + ' highlight' + (d.highlights > 1 ? 's' : '') : '', d.expired ? '· <span class="mute">expired</span>' : ''].filter(Boolean).join(' ');
  const meta = [feed && d.category ? '<span class="pill"' + dirAttr(d.category) + '>' + esc(d.category) + '</span>' : '', words ? '<span>' + words + '</span>' : ''].filter(Boolean).join(' ');
  const picked = R.multi.has(d.id);
  return '<div class="row' + (d.id === R.sel ? ' on' : '') + (d.starred ? ' starred' : '') + (picked ? ' picked' : '') + '" data-doc="' + esc(d.id) + '" role="option" aria-selected="' + (d.id === R.sel) + '">' +
    '<span class="pick" data-pick="' + esc(d.id) + '" role="checkbox" aria-checked="' + picked + '" aria-label="Select" title="Select (x)"></span>' +
    (feed && d.status === 'unseen' && !d.expired ? '<span class="dot" aria-hidden="true"></span>' : '') + thumb(d) +
    '<div class="rowb"><div class="rowt"><span' + dirAttr(d.title) + '>' + esc(d.kind === 'tweet' && tweetParts(d).lead ? tweetParts(d).title + ': ' + tweetParts(d).lead : d.title) + '</span><span class="when">' + esc(epochDate(d.added)) + '</span></div>' +
    snipHTML(d) + '<div class="meta">' + meta + '</div></div>' +
    '<div class="hov">' + acts.map(a => '<button class="ib" data-dact="' + a[0] + '" data-id="' + esc(d.id) + '" title="' + a[1] + '" aria-label="' + a[1] + '">' + a[2] + '</button>').join('') + '</div></div>';
}
// The line under a row's title: the summary, or, for a row a search found in its text, the words around the find.
const snipHTML = d => d.found ? '<div class="snip found"' + dirAttr(d.found) + '>' + esc(d.found).replace(/\u0002/g, '<mark>').replace(/\u0003/g, '</mark>') + '</div>'
  : (d.ai_summary || d.summary) ? '<div class="snip"' + dirAttr(d.ai_summary || d.summary) + '>' + esc(d.ai_summary || d.summary) + '</div>' : '';
const tagsOf = d => { try { return d && d.tags ? (typeof d.tags === 'string' ? JSON.parse(d.tags) : d.tags) : []; } catch(e){ return []; } };
function infoHTML(d){
  if (!d) return '<div class="pbody mute">Nothing selected.</div>';
  const kv = [['Type', (KIND[d.kind] || 'Article').replace(/s$/, '') + (d.where_ === 'feed' ? ' · RSS' : '')], ['Source', d.source], d.category ? ['Folder', d.category] : null,
    d.url ? ['Domain', d.url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0]] : null, d.published ? ['Published', epochDate(d.published)] : null,
    ['Added', epochDate(d.added)], d.mins ? ['Length', d.mins + ' min (' + (d.words || 0).toLocaleString() + ' words)'] : null, ['Progress', Math.round(d.progress || 0) + '%'],
    ['Stored in', d.where_ === 'feed' && !byDaf() ? 'FreshRSS' : d.id.startsWith('kk:') ? 'Daf (saved first in Karakeep)' : 'Daf']].filter(Boolean);
  return '<div class="pbody"><div style="display:flex;flex-direction:column;gap:4px"><b style="font-size:16px;line-height:1.3"' + dirAttr(d.title) + '>' + esc(d.title) + '</b>' +
    (d.author ? '<span class="mute tiny">' + esc(d.author) + '</span>' : '') + '</div>' +
    (d.ai_summary ? '<div class="isum"><span class="lbl">Summary</span><p' + dirAttr(d.ai_summary) + '>' + esc(d.ai_summary) + '</p><span class="mute tiny">Written by AI</span></div>'
      : '<div class="isum">' + (d.summary ? '<span class="lbl">Opening</span><p' + dirAttr(d.summary) + '>' + esc(d.summary) + '</p>' : '') +
        (d.kind !== 'podcast' ? '<button class="linkbtn tiny" data-summ="' + esc(d.id) + '">Summarize</button>' : '') + '</div>') +
    '<div class="itags">' + tagsOf(d).map(t => '<button class="dtag" data-dtag="' + esc(t) + '">' + esc(t) + '</button>').join('') +
      '<button class="dtag add" data-dtagedit="' + esc(d.id) + '" title="Tags">' + (tagsOf(d).length ? 'Edit' : '+ Tag') + '</button></div>' +
    '<div class="kv">' + kv.map(x => '<span>' + esc(x[0]) + '</span><span>' + esc(x[1] || '') + '</span>').join('') + '</div>' +
    '<div style="display:flex;gap:8px;flex-wrap:wrap"><a class="btn primary" href="#read/' + encodeURIComponent(d.id) + '">' + (d.kind === 'video' ? 'Watch' : 'Read') + '</a>' +
    (d.where_ === 'feed' ? '<button class="btn" data-dact="save" data-id="' + esc(d.id) + '">' + ICON.save + 'Save to Library</button>' : '') +
    (C.Learn ? '<button class="btn" data-toarea="' + esc(d.id) + '">' + ICON.area + 'Add to an area</button>' : '') +
    '<button class="btn" data-dact="delete" data-id="' + esc(d.id) + '" title="Delete' + K.tip('list', 'delete') + '">' + ICON.trash + 'Delete</button></div></div>';
}
function tagSelect(L){
  if (!L || L.where !== 'library') return '<span id="tagf"></span>';
  const n = {}; L.items.forEach(d => tagsOf(d).forEach(t => { n[t] = (n[t] || 0) + 1; }));
  const list = Object.keys(n).sort((a, b) => n[b] - n[a] || a.localeCompare(b));
  if (!list.length && !R.tag) return '<span id="tagf"></span>';
  return '<select class="field sm" id="tagf" aria-label="Tag"><option value="">All tags</option>' + list.map(t => '<option value="' + esc(t) + '"' + (t === R.tag ? ' selected' : '') + '>' + esc(t) + ' (' + n[t] + ')</option>').join('') + '</select>';
}
/* ---------- filters, like Readwise's filtered views ---------- */
const LENS = [['', 'Any length'], ['0-10', 'Under 10 min'], ['10-30', '10 to 30 min'], ['30-', 'Over 30 min']];
const SINCE = [[0, 'Any time'], [1, 'Today'], [7, 'This week'], [30, 'This month']];
function curFilter(){
  if (R.view) return R.view.filter || (R.view.filter = {});
  const key = R.list ? (R.list.where === 'feed' ? 'feed' : 'library') : (C.S.route[0] === 'feed' ? 'feed' : 'library');
  return R.filters[key] || (R.filters[key] = {});
}
function filterQuery(f){ return Object.entries(f).map(([k, v]) => '&' + k + '=' + encodeURIComponent(v === true ? 1 : v)).join(''); }
function lenOf(f){ return f.minlen || f.maxlen ? (f.minlen || 0) + '-' + (f.maxlen || '') : ''; }
function filterLabels(f){
  const out = [];
  if (f.source) out.push(['source', f.source]);
  if (f.author) out.push(['author', 'by ' + f.author]);
  if (f.minlen || f.maxlen) out.push(['len', (LENS.find(l => l[0] === lenOf(f)) || [0, (f.minlen ? f.minlen + '+' : 'up to ' + f.maxlen) + ' min'])[1]]);
  if (f.since) out.push(['since', 'Added ' + (SINCE.find(x => x[0] === +f.since) || [0, 'in ' + f.since + ' days'])[1].toLowerCase()]);
  if (f.hl) out.push(['hl', 'Highlighted']);
  if (f.fresh) out.push(['fresh', 'Not started']);
  return out;
}
function filterChips(){
  const ls = filterLabels(curFilter());
  return '<div class="fchips" id="fchips"' + (ls.length ? '' : ' hidden') + '>' + ls.map(l => '<button class="fchip" data-funset="' + l[0] + '" title="Remove this filter">' + esc(l[1]) + ' <span aria-hidden="true">×</span></button>').join('') +
    (R.view && R.viewDirty ? '<button class="btn sm primary" data-ract="updview">Save to the view</button>' : '') + '</div>';
}
function drawFChips(){ const el = $('#fchips'); if (el) el.outerHTML = filterChips(); }
function setFilter(change){
  const f = curFilter();
  for (const [k, v] of Object.entries(change)) { if (v === '' || v == null || v === 0 || v === false) delete f[k]; else f[k] = v; }
  if (R.view) R.viewDirty = true;
  if (R.list) listView(R.list.where, R.list.arg);
}
function openFilter(anchor){
  const f = curFilter(), L = R.list, p = $('#pop'), r = anchor.getBoundingClientRect();
  const sources = [...new Set((L ? L.items : []).map(d => d.source).filter(Boolean).concat(f.source ? [f.source] : []))].sort((a, b) => a.localeCompare(b));
  const seg = (name, list, cur) => '<div class="seg fseg" role="radiogroup">' + list.map(x => '<button type="button" role="radio" aria-checked="' + (String(x[0]) === String(cur)) + '" class="' + (String(x[0]) === String(cur) ? 'on' : '') + '" data-f' + name + '="' + x[0] + '">' + x[1] + '</button>').join('') + '</div>';
  p.onclick = p.oninput = p.onkeydown = null;
  p.innerHTML = '<div class="fpop"><span class="lbl">Source</span><select class="field sm" id="fsource"><option value="">Any source</option>' + sources.map(x => '<option' + (x === f.source ? ' selected' : '') + '>' + esc(x) + '</option>').join('') + '</select>' +
    '<span class="lbl">Author</span><input class="field sm" id="fauthor" placeholder="Any author" value="' + esc(f.author || '') + '" autocomplete="off">' +
    '<span class="lbl">Length</span>' + seg('len', LENS, lenOf(f)) + '<span class="lbl">Added</span>' + seg('since', SINCE, f.since || 0) +
    '<label class="aaline"><input type="checkbox" id="fhl"' + (f.hl ? ' checked' : '') + '> With highlights</label><label class="aaline"><input type="checkbox" id="ffresh"' + (f.fresh ? ' checked' : '') + '> Not started</label>' +
    '<div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn sm" data-fclear>Clear</button><button class="btn sm primary" data-fdone>Done</button></div></div>';
  p.hidden = false; p.style.left = Math.max(8, Math.min(window.innerWidth - 320, r.right - 300)) + 'px'; p.style.top = (r.bottom + 8) + 'px';
  p.onclick = e => {
    const len = e.target.closest('[data-flen]'), since = e.target.closest('[data-fsince]');
    if (len) { const [a, b] = len.dataset.flen.split('-'); setFilter({ minlen: +a || 0, maxlen: +b || 0 }); openFilter(anchor); }
    else if (since) { setFilter({ since: +since.dataset.fsince }); openFilter(anchor); }
    else if (e.target.closest('[data-fclear]')) { for (const k of Object.keys(f)) delete f[k]; if (R.view) R.viewDirty = true; p.hidden = true; if (R.list) listView(R.list.where, R.list.arg); }
    else if (e.target.closest('[data-fdone]')) p.hidden = true;
  };
  p.onchange = e => {
    if (e.target.id === 'fsource') setFilter({ source: e.target.value });
    else if (e.target.id === 'fhl') setFilter({ hl: e.target.checked ? 1 : 0 });
    else if (e.target.id === 'ffresh') setFilter({ fresh: e.target.checked ? 1 : 0 });
    else if (e.target.id === 'fauthor') setFilter({ author: e.target.value.trim() });
  };
  p.onkeydown = e => { if (e.target.id === 'fauthor' && e.key === 'Enter') { e.preventDefault(); setFilter({ author: e.target.value.trim() }); } };
}
async function listView(where, arg){
  const key = where === 'feed' ? 'feed' : 'library';
  const tab = R.tabs[key];
  const tabs = where === 'feed' ? [['unseen', 'UNSEEN'], ['seen', 'SEEN']] : [['inbox', 'INBOX'], ['later', 'LATER'], ['archive', 'ARCHIVE']];
  const one = where === 'feed' && isFeedId(arg);
  const title = R.view ? R.view.name : where === 'feed' ? (one ? feedTitle(arg) : arg || 'Feed') : arg === KIND_STAR ? 'Shortlist' : KIND[arg] || 'Library';
  const sort = R.view && R.view.sort ? R.view.sort : store.get('sort.' + key, 'new');
  $('#main').innerHTML = '<div class="lv"><div class="lvmain"><div class="top"><h1' + dirAttr(title) + '>' +
    (where === 'feed' && !R.view ? '<button class="srcpick" data-ract="sources" aria-haspopup="dialog" title="Choose a folder or a feed"><span id="ltitle">' + esc(title) + '</span>' + ICON.chev + '</button>' : esc(title)) + '</h1><div class="tabs" role="tablist">' +
    (arg === KIND_STAR ? '' : tabs.map(t => '<button class="tab' + (tab === t[0] ? ' on' : '') + '" role="tab" aria-selected="' + (tab === t[0]) + '" data-tab="' + t[0] + '">' + t[1] + '</button>').join('')) +
    '</div><span class="spacer"></span>' + (where === 'library' ? '<span id="tagf"></span>' : '') +
    (R.view ? '<button class="btn sm" data-ract="rmview" title="Remove this saved view">Remove view</button>' : '<button class="btn sm" data-ract="saveview" title="Keep this list, with its tab, tag and order, in the sidebar">Save view</button>') +
    '<button class="btn sm' + (Object.keys(curFilter()).length ? ' on' : '') + '" data-ract="lfilter" title="Filter by source, author, length, date">Filter' + (Object.keys(curFilter()).length ? ' · ' + Object.keys(curFilter()).length : '') + '</button>' +
    '<button class="btn sm' + (R.selecting ? ' on' : '') + '" data-ract="selmode" title="Select several (x)">' + (R.selecting ? 'Done' : 'Select') + '</button>' +
    '<select class="field sm" id="lsort" aria-label="Order">' + [['new', 'Newest'], ['old', 'Oldest'], ['published', 'Published'], ['short', 'Shortest'], ['long', 'Longest'], ['progress', 'Started first']].map(o => '<option value="' + o[0] + '"' + (sort === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('') + '</select>' +
    C.Find.html(findKey(where, arg), 'Search ' + (R.view ? R.view.name : where === 'feed' && !arg ? 'the Feed' : title), findRows, 300) +
    '<button class="ib" data-ract="lmore" aria-label="More for this list" title="More">' + ICON.dots + '</button></div>' + filterChips() + (arg === KIND_STAR ? '<div class="shthings" id="shthings"></div>' : '') + '<div class="lrows" id="rows"><span class="mute" style="padding:20px">Loading…</span></div><div class="bulkbar" id="bulkbar" hidden></div></div><aside class="lvinfo" id="lvinfo"></aside></div>';
  if (arg === KIND_STAR) drawShThings();
  // The list the bar is for, at once: a search typed while it loads is for this one (findRows).
  const me = R.listing = { where, arg }, url = listURL(where, arg), fq = C.Find.q(findKey(where, arg));
  // A search isn't kept on the device: every word typed is a new address.
  const r = await (fq ? api : C.swr)(url);
  if (R.listing !== me || listURL(where, arg) !== url) return;        // another list since, or the search's answer draws it
  if (one && !R.view && r.items[0] && !feedTitle(arg, true) && $('#ltitle')) $('#ltitle').textContent = r.items[0].source || 'Feed';
  R.counts = r.counts; C.renderSide();
  R.list = { where, arg, items: r.items, found: r.found };
  if (!r.items.find(d => d.id === R.sel)) R.sel = r.items[0] ? r.items[0].id : null;
  drawRows();
  if (where === 'library' && tab !== 'archive' && !fq) prefetchDocs(r.items);
}
/* ---------- the Shortlist's books and audiobooks (shortlist.py) ---------- */
// Their star is on a book's page (app.js) and an audiobook's (abshelf.js); the Shortlist shows them in a
// row of covers above its documents, the last starred first.
C.Shortlist = {
  btn: (kind, id, on) => '<button class="btn shstar' + (on ? ' on' : '') + '" data-shstar="' + kind + '" data-id="' + esc(id) + '" aria-pressed="' + !!on + '">' +
    ICON.star(!!on) + '<span>Shortlist</span></button>',
};
document.addEventListener('click', async e => {
  const b = e.target.closest && e.target.closest('[data-shstar]'); if (!b || b.disabled) return;
  const kind = b.dataset.shstar, id = b.dataset.id, on = b.getAttribute('aria-pressed') !== 'true';
  b.disabled = true;
  try {
    const r = await api('/api/shortlist', { method: 'PUT', body: JSON.stringify({ kind, id, on }) });
    b.outerHTML = C.Shortlist.btn(kind, id, r.on);
    window.dispatchEvent(new CustomEvent('daf-shortlist', { detail: { kind, id, on: r.on } }));
    toast(r.on ? 'On the Shortlist' : 'Off the Shortlist');
  } catch(err){ b.disabled = false; toast(err.message); }
});
const shHue = t => [...String(t || '')].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
async function drawShThings(){
  let r; try { r = await api('/api/shortlist'); } catch(e){ return; }
  const box = $('#shthings'); if (!box) return;
  const pic = t => t.kind === 'audiobook' ? '<img class="shcv sq" src="/api/abs/cover/' + encodeURIComponent(t.id) + '" alt="" loading="lazy">'
    : t.has_cover ? '<img class="shcv" src="/api/cover/' + encodeURIComponent(t.id) + '" alt="" loading="lazy">'
    : '<span class="shcv tile" style="background:hsl(' + shHue(t.title) + ' 32% 42%)">' + esc(shortTitle(t.title)) + '</span>';
  box.innerHTML = r.things.map(t => '<a class="shthing" href="#' + (t.kind === 'book' ? 'book/' : 'podcasts/audiobooks/') + encodeURIComponent(t.id) + '">' + pic(t) +
    '<b dir="auto">' + esc(shortTitle(t.title)) + '</b><span class="mute tiny" dir="auto">' + esc(t.author) + '</span></a>').join('');
  if (R.list && R.list.arg === KIND_STAR && !R.list.items.length && r.things.length) { const e = $('#rows .empty'); if (e) e.remove(); }
}

// A list's address: its kind, folder or feed, its tab, order and filters, and what its search asks.
function listURL(where, arg){
  const key = where === 'feed' ? 'feed' : 'library', tab = R.tabs[key], fk = findKey(where, arg), fq = C.Find.q(fk);
  const sort = R.view && R.view.sort ? R.view.sort : store.get('sort.' + key, 'new');
  const q = where === 'feed' && isFeedId(arg) ? '&feed=' + encodeURIComponent(arg) : where === 'feed' ? '&cat=' + encodeURIComponent(arg || '') : '&kind=' + encodeURIComponent(arg || 'article');
  return '/api/docs?where=' + where + '&tab=' + tab + q + '&sort=' + sort + '&limit=200' + filterQuery(curFilter()) +
    (fq ? '&q=' + encodeURIComponent(fq) + (C.Find.state(fk).every ? '&every=1' : '') : '');
}

/* ---------- a list's search (find.js): on the server, which also reads the text ---------- */
// Within the kind, the folder or the feed and the tab, with the filters; the tabs say how many it finds
// in each, and "All of the Library" or "All feeds" widens it past the kind or the folder.
const findKey = (where, arg) => R.view ? 'view:' + R.view.id : where + ':' + (arg || '');
async function findRows(){
  const W = R.listing; if (!W || !$('#rows')) return;
  const url = listURL(W.where, W.arg), q = C.Find.q(findKey(W.where, W.arg));
  const r = await (q ? api : C.swr)(url);
  if (R.listing !== W || listURL(W.where, W.arg) !== url) return;   // typed on, or went elsewhere, since
  R.list = { where: W.where, arg: W.arg, items: r.items, found: r.found };
  if (!r.items.find(d => d.id === R.sel)) R.sel = r.items[0] ? r.items[0].id : null;
  drawRows();
  $('#main').scrollTop = 0;
}
function findScope(){
  const L = R.list; if (!L) return '';
  const fk = findKey(L.where, L.arg); if (!C.Find.q(fk)) return '';
  const here = R.view ? R.view.name : L.where === 'feed' ? (isFeedId(L.arg) ? feedTitle(L.arg) : L.arg || '') : L.arg === KIND_STAR ? 'Shortlist' : KIND[L.arg] || '';
  if (!here) return '';                       // the whole Feed already
  const all = !!C.Find.state(fk).every;
  return '<div class="findscope" role="radiogroup" aria-label="Where to search">' + [[false, here], [true, L.where === 'feed' ? 'All feeds' : 'All of the Library']].map(x =>
    '<button class="chip' + (all === x[0] ? ' on' : '') + '" role="radio" aria-checked="' + (all === x[0]) + '" data-findevery="' + (x[0] ? 1 : '') + '">' + esc(x[1]) + '</button>').join('') + '</div>';
}
// The tabs' counts while a search is on: INBOX 3 · LATER 0 · ARCHIVE 12.
function drawTabCounts(){
  const L = R.list, f = L && C.Find.q(findKey(L.where, L.arg)) ? L.found : null;
  $$('.lvmain .tabs .tab[data-tab]').forEach(b => {
    let n = b.querySelector('.tabn');
    if (!f) { if (n) n.remove(); return; }
    if (!n) { n = document.createElement('span'); n.className = 'tabn'; b.appendChild(n); }
    const v = f[b.dataset.tab] || 0; n.textContent = v; n.classList.toggle('zero', !v);
  });
}
document.addEventListener('click', e => {
  const b = e.target.closest && e.target.closest('[data-findevery]'); if (!b || !R.listing) return;
  C.Find.state(findKey(R.listing.where, R.listing.arg)).every = !!b.dataset.findevery; findRows().catch(err => toast(err.message));
});
function drawRows(){
  const L = R.list; if (!L) return;
  const rows = $('#rows'); if (!rows) return;
  drawTabCounts();
  const sh = $('#shthings'); if (sh) sh.hidden = !!C.Find.q(findKey(L.where, L.arg));      // a search is through the documents only
  if (!L.items.length && C.Find.q(findKey(L.where, L.arg))) { rows.innerHTML = findScope() + C.Find.none(); $('#lvinfo').innerHTML = ''; drawBulk(); return; }
  if (!L.items.length) {
    const c = R.counts || {};
    rows.innerHTML = sh && sh.childElementCount ? '' : '<div class="empty"><b>' + (L.where === 'feed' && R.tabs.feed === 'unseen' ? 'All caught up' : 'Nothing here') + '</b></div>';
    $('#lvinfo').innerHTML = '';
    return;
  }
  let extra = '';
  if (L.where === 'feed' && R.tabs.feed === 'seen' && R.counts && R.counts.freshrss_unread > (R.counts.feed_total || 0)) {
    extra = '<div class="notice" style="margin:10px 12px"><span style="flex:1">' + R.counts.freshrss_unread.toLocaleString() + ' unread in FreshRSS</span><button class="btn sm" data-act="expirefr">Mark read in FreshRSS</button></div>';
  }
  const items = R.tag ? L.items.filter(d => tagsOf(d).includes(R.tag)) : L.items;
  const tf = $('#tagf'); if (tf) tf.outerHTML = tagSelect(L);
  if (R.tag) extra += '<div class="notice" style="margin:10px 12px"><span style="flex:1">Tagged <b>' + esc(R.tag) + '</b> · ' + items.length + '</span><button class="btn sm" data-dtag="">Show all</button></div>';
  for (const id of [...R.multi]) if (!items.find(d => d.id === id)) R.multi.delete(id);
  rows.classList.toggle('picking', R.selecting || R.multi.size > 0);
  rows.innerHTML = findScope() + extra + items.map(rowHTML).join('') + (L.items.length >= 200 ? '<p class="mute tiny" style="text-align:center">' + (C.Find.q(findKey(L.where, L.arg)) ? 'Showing the first 200.' : 'Showing the newest 200.') + '</p>' : '');
  markOnDevice();
  drawBulk();
  if (!items.find(d => d.id === R.sel)) R.sel = items[0] ? items[0].id : null;
  $('#lvinfo').innerHTML = infoHTML(items.find(d => d.id === R.sel));
}
/* ---------- articles on this device (the Android app keeps them for no network) ---------- */
const deviceKeeps = () => !!(window.dafShell && dafShell.can && dafShell.can('offline'));
async function deviceList(fresh){
  if (!deviceKeeps()) return null;
  if (!fresh && R.onDevice && Date.now() - R.onDevice.at < 30000) return R.onDevice;
  try {
    const l = await dafShell.offline({ op: 'list' });
    const docs = l.docs || [];
    R.onDevice = { at: Date.now(), all: new Set(docs.map(x => x.id)), pinned: new Set(docs.filter(x => x.pinned).map(x => x.id)) };
  } catch(e){}
  return R.onDevice;
}
async function markOnDevice(){
  const on = await deviceList(); if (!on) return;
  $$('#rows .row[data-doc]').forEach(r => r.classList.toggle('ondevice', on.all.has(r.dataset.doc)));
}
async function keepOnDevice(id, on){
  toast(on ? 'Keeping it on this device…' : 'Removing it from this device…');
  if (R.onDevice) {                       // a list drawn while the pictures are still coming shows it already
    R.onDevice.all[on ? 'add' : 'delete'](id); R.onDevice.pinned[on ? 'add' : 'delete'](id);
  }
  try {
    await dafShell.offline({ op: 'doc', id, on });
    await deviceList(true);
    toast(on ? 'Kept on this device' : 'Removed from this device');
  } catch(e){ await deviceList(true); toast(e.message); }
  markOnDevice();
}

/* ---------- the full article, for a feed that sends a summary (daf/fulltext.py) ---------- */
async function loadFull(id, btn){
  if (btn) { btn.disabled = true; btn.textContent = 'Reading the page…'; }
  try {
    const r = await api('/api/docs/' + encodeURIComponent(id) + '/full', { method: 'POST' });
    toast('The full article · ' + r.words.toLocaleString() + ' words');
    if (R.doc && R.doc.id === id) { const y = $('#main').scrollTop; await readView(id); $('#main').scrollTop = y; }
  } catch(e){
    toast(e.message);
    if (btn) { btn.disabled = false; btn.textContent = 'Load the full article'; }
  }
}

/* ---------- the Feed's sources: folders and single feeds, as a feed reader has them ---------- */
// A single feed's list is #feed/feed%2F12 (FreshRSS's id for it); a folder's is #feed/<name>.
const isFeedId = a => /^feed\/\d+$/.test(a || '');
function feedTitle(id, strict){
  for (const f of (R.sources && R.sources.folders) || []) for (const x of f.feeds) if (x.id === id) return x.title;
  return strict ? null : 'Feed';
}
const buzz = kind => { try { if (window.dafShell && dafShell.can && dafShell.can('haptic')) dafShell.haptic(kind).catch(() => {}); } catch(e){} };
// Undo: the last few things done to documents, newest last. The toast's Undo and z take back the
// newest; a delete can be taken back for ten minutes (reader.py purge_deleted).
const UNDO = [];
function pushUndo(label, run){ UNDO.push({ label, run }); if (UNDO.length > 20) UNDO.shift(); }
async function undoLast(){
  const u = UNDO.pop(); if (!u) { toast('Nothing to undo'); return; }
  try {
    await u.run(); toast('Undone');
    refreshCounts();
    const v = C.S.route[0]; if (R.list && (v === 'feed' || v === 'library' || v === 'view')) listView(R.list.where, R.list.arg);
    else if (v === 'read' && R.doc) readView(R.doc.id);
  } catch(e){ toast(e.message); }
}
function undoToast(msg, undo){
  if (undo) pushUndo(msg, undo);
  const t = $('#toast'), key = K.label('list', 'undo');
  t.innerHTML = '<span>' + esc(msg) + '</span><button class="tundo" type="button"' + (key ? ' title="Undo (' + esc(key) + ')"' : '') + '>Undo</button>'; t.hidden = false;
  t.querySelector('.tundo').onclick = () => { t.hidden = true; undoLast(); };
  clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 6000);
}
const PINI = on => '<svg width="15" height="15" viewBox="0 0 20 20" aria-hidden="true"><path d="M7 3h6l-1 5 3 3H5l3-3zM10 11v6" fill="' + (on ? 'currentColor' : 'none') + '" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>';
const CHEVR = '<svg width="14" height="14" viewBox="0 0 20 20" aria-hidden="true"><path d="M8 5l5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function srcIcon(x){
  const letter = esc((x.title || '?').replace(/^(the |r\/|")/i, '').charAt(0).toUpperCase());
  const tile = '<span class="sico" style="background:hsl(' + hue(x.title) + ' 34% 42%)">' + letter + '</span>';
  return x.icon ? '<img class="sico fi" src="/api/feed/icon/' + esc(x.icon) + '" alt="" loading="lazy" onerror="this.outerHTML=this.dataset.tile" data-tile="' + esc(tile) + '">' : tile;
}
function sourcesHTML(s){
  const L = R.list, cur = L && L.where === 'feed' && !R.view ? (L.arg || '') : null;
  const open = store.get('srcOpen', {}), hide = store.get('srcHideEmpty', false);
  const ct = n => '<span class="ct">' + (n || '') + '</span>';
  return '<div class="srow' + (cur === '' ? ' on' : '') + '"><button class="sgo" data-src="">' + ICON.feed + '<span class="sn">All feeds</span>' + ct(s.total) + '</button></div>' +
    s.folders.map(f => {
      const isOpen = open[f.name] != null ? open[f.name] : f.feeds.some(x => x.id === cur);
      const feeds = f.feeds.filter(x => !hide || x.count || x.id === cur);
      const pin = k => s.hidden ? '<button class="ib spin' + ((k.startsWith('folder:') ? f.pinned : (f.feeds.find(x => x.id === k) || {}).pinned) ? ' on' : '') + '" data-fpin="' + esc(k) + '" aria-label="Pin">' + PINI((k.startsWith('folder:') ? f.pinned : (f.feeds.find(x => x.id === k) || {}).pinned)) + '</button>' : '';
      return '<div class="sfold' + (isOpen ? ' open' : '') + '"><div class="srow' + (cur === f.name && f.name ? ' on' : '') + '"' + (f.name && s.hidden ? ' data-fkey="folder:' + esc(f.name) + '"' : '') + '>' +
        '<button class="ib sfx" data-srcfold="' + esc(f.name) + '" aria-expanded="' + isOpen + '" aria-label="Show the feeds in ' + esc(f.name || 'no folder') + '">' + ICON.chev + '</button>' +
        (f.name ? '<button class="sgo" data-src="' + esc(f.name) + '"><span class="sn"' + dirAttr(f.name) + '>' + esc(f.name) + '</span>' + (f.show === 'folder' ? '<span class="stag">Its folder</span>' : '') + ct(f.count) + '</button>' + pin('folder:' + f.name)
          : '<span class="sgo mute"><span class="sn">No folder</span>' + ct(f.count) + '</span>') + '</div>' +
        '<div class="sfeeds">' + (feeds.length ? feeds.map(x => '<div class="srow feed' + (x.id === cur ? ' on' : '') + (x.count ? '' : ' zero') + '"' + (s.hidden ? ' data-fkey="' + esc(x.id) + '"' : '') + '>' +
          '<button class="sgo" data-src="' + esc(x.id) + '">' + srcIcon(x) + '<span class="sn"' + dirAttr(x.title) + '>' + esc(x.title) + '</span>' + ct(x.count) + '</button>' +
          '<button class="ib" data-srcedit="' + esc(x.id) + '" aria-label="Edit ' + esc(x.title) + '" title="Rename, move or unfollow">' + ICON.dots + '</button></div>').join('')
          : '<span class="mute tiny" style="padding:6px 52px">Nothing new in these feeds</span>') + '</div></div>';
    }).join('') +
    (s.hidden && s.hidden.length ? '<div class="srow"><a class="sgo mute" href="#feeds/hidden" data-act="close">' + CHEVR + '<span class="sn">Hidden</span><span class="ct">' + s.hidden.length + (s.hidden.length === 1 ? ' folder' : ' folders') + '</span></a></div>' : '') +
    '<div class="sfoot"><label class="shide"><input type="checkbox" data-srchide' + (hide ? ' checked' : '') + '> Hide feeds with nothing new</label>' +
    '<button class="btn sm" data-act="add">Follow a site</button></div>' +
    (s.stale && !byDaf() ? '<p class="mute tiny">FreshRSS didn’t answer</p>' : '');
}
async function openSources(){
  const m = $('#modal'); $('#scrim').hidden = false; m.hidden = false; m.classList.add('sheet');
  m.innerHTML = '<div class="srchead"><h2>Sources</h2><span class="spacer"></span>' + (byDaf() ? '<a class="btn sm" href="#feeds" data-act="close">Manage</a>' : '') + '<button class="ib" data-act="close" aria-label="Close">' + ICON.close + '</button></div><div class="srcs" id="srcs">' +
    (R.sources ? sourcesHTML(R.sources) : '<span class="mute" style="padding:12px">Loading…</span>') + '</div>';
  try {
    R.sources = await api('/api/feed/sources');
    if (!m.hidden && $('#srcs') && !$('#fename')) { const y = m.scrollTop; $('#srcs').innerHTML = sourcesHTML(R.sources); m.scrollTop = y; }
  } catch(e){ if (!R.sources && $('#srcs')) $('#srcs').innerHTML = '<span class="mute">' + esc(e.message) + '</span>'; }
  const on = m.querySelector('.srow.on'); if (on && on.offsetTop > m.clientHeight * .6) on.scrollIntoView({ block: 'center' });
}
function openFeedEdit(id){
  const s = R.sources; let feed = null;
  for (const f of (s && s.folders) || []) for (const x of f.feeds) if (x.id === id) feed = x;
  if (!feed) return;
  const folders = s.folders.map(f => f.name).filter(Boolean);
  let host = ''; try { host = new URL(feed.site || feed.url).hostname.replace(/^www\./, ''); } catch(e){}
  const m = $('#modal'); m.classList.add('sheet');
  m.innerHTML = '<div class="srchead"><h2>Edit the feed</h2><button class="ib" data-act="close" aria-label="Close">' + ICON.close + '</button></div>' +
    '<label class="fl">Name<input class="field" id="fename" value="' + esc(feed.title) + '" autocomplete="off"></label>' +
    '<label class="fl">Folder<select class="field" id="fefolder">' + folders.map(f => '<option' + (f === feed.folder ? ' selected' : '') + '>' + esc(f) + '</option>').join('') +
    '<option value="" ' + (feed.folder ? '' : 'selected') + '>No folder</option><option value="" data-new="1">A new folder…</option></select></label>' +
    '<input class="field" id="fenew" placeholder="Folder name" hidden autocomplete="off">' +
    '<label class="shide fsw"><input type="checkbox" id="fefull"' + (feed.full ? ' checked' : '') + '> Always load the full article</label>' +
    '<label class="shide fsw"><input type="checkbox" id="fenotify"' + (feed.notify ? ' checked' : '') + '> Notify me of new posts' +
      '</label>' +
    (host ? '<p class="mute tiny">From <a href="' + esc(feed.site || feed.url) + '" target="_blank" rel="noopener">' + esc(host) + '</a>' + (feed.count ? ' · ' + feed.count + ' unseen' : '') + '</p>' : '') +
    '<div class="ferow"><button class="btn primary" data-fe="save" data-id="' + esc(id) + '">Save</button><button class="btn" data-fe="back">Back</button><span class="spacer"></span>' +
    '<button class="btn" data-fe="unfollow" data-id="' + esc(id) + '">Unfollow</button></div>';
}
async function feedEditAct(a, id){
  if (a === 'back') { openSources(); return; }
  if (a === 'save') {
    const sel = $('#fefolder'), isNew = !!sel.selectedOptions[0].dataset.new, folder = isNew ? $('#fenew').value.trim() : sel.value;
    if (isNew && !folder) { $('#fenew').focus(); return; }
    try {
      const notify = $('#fenotify').checked;
      const r = await api('/api/feed/sources', { method: 'PUT', body: JSON.stringify({ feed: id, title: $('#fename').value, folder, full: $('#fefull').checked, notify }) });
      // the apps ask for permission to notify, and start looking for new posts
      if (notify && window.dafShell && dafShell.can && dafShell.can('alerts')) dafShell.alerts().then(ok => { if (!ok) toast('Notifications are off for Daf in the system settings'); }).catch(() => {});
      R.sources = null; toast('Saved: ' + r.title + (r.folder ? ' · ' + r.folder : ''));
      refreshCounts(); openSources();
      if (R.list && R.list.arg === id && $('#ltitle')) $('#ltitle').textContent = r.title;
    } catch(e){ toast(e.message); }
    return;
  }
  if (a === 'unfollow') {
    const name = feedTitle(id);
    if (!confirm('Unfollow “' + name + '”?')) return;
    try {
      await api('/api/feed/sources?feed=' + encodeURIComponent(id), { method: 'DELETE' });
      R.sources = null; toast('Unfollowed ' + name); refreshCounts();
      if (R.list && R.list.arg === id) { C.closeModal(); location.hash = 'feed'; } else openSources();
    } catch(e){ toast(e.message); }
  }
}
// The list's … menu: on a phone it holds what the header has no room for (order, select, views).
function openListMore(anchor){
  const L = R.list; if (!L) return;
  const feed = L.where === 'feed', phone = matchMedia('(max-width:600px)').matches, one = feed && isFeedId(L.arg);
  const key = feed ? 'feed' : 'library', sort = R.view && R.view.sort ? R.view.sort : store.get('sort.' + key, 'new');
  const it = (act, label, on) => '<button data-lm="' + act + '"' + (on ? ' aria-checked="true"' : '') + '><span>' + label + '</span>' + (on ? ICON.check : '') + '</button>';
  const unseen = feed && R.tabs.feed === 'unseen' && L.items.length;
  const p = $('#pop'), r = anchor.getBoundingClientRect();
  p.innerHTML = '<div class="menu">' +
    (unseen ? '<span class="mh">Mark seen</span>' + it('seen:', 'All ' + L.items.length + (L.items.length >= 200 ? '+' : '') + ' in this list') +
      it('seen:86400', 'Older than a day') + it('seen:259200', 'Older than three days') + it('seen:604800', 'Older than a week') + '<hr>' : '') +
    it('refresh', feed ? 'Check for new posts' : 'Sync now') +
    (one ? it('editfeed', 'Rename or move this feed') : '') +
    (phone ? '<hr>' + it('select', R.selecting ? 'Stop selecting' : 'Select several') +
      (R.view ? it('rmview', 'Remove this view') : it('saveview', 'Save as a view')) +
      '<hr><span class="mh">Order</span>' + [['new', 'Newest'], ['old', 'Oldest'], ['published', 'Published'], ['short', 'Shortest'], ['long', 'Longest'], ['progress', 'Started first']].map(o => it('sort:' + o[0], o[1], sort === o[0])).join('') : '') +
    '</div>';
  p.hidden = false; p.style.left = Math.max(8, Math.min(window.innerWidth - 288, r.right - 280)) + 'px'; p.style.top = (r.bottom + 6) + 'px';
}
async function listMoreAct(a){
  const L = R.list; if (!L) return;
  $('#pop').hidden = true;
  if (a.startsWith('seen:')) return markScopeSeen(a.slice(5) || null);
  if (a === 'refresh') return refreshList();
  if (a === 'editfeed') { await openSources(); openFeedEdit(L.arg); return; }
  if (a === 'select' || a === 'saveview' || a === 'rmview') { const b = $('[data-ract="' + (a === 'select' ? 'selmode' : a) + '"]'); if (b) b.click(); return; }
  if (a.startsWith('sort:')) { const sel = $('#lsort'); if (sel) { sel.value = a.slice(5); sel.dispatchEvent(new Event('change', { bubbles: true })); } }
}
async function markScopeSeen(older){
  const L = R.list, one = isFeedId(L.arg);
  try {
    const r = await api('/api/feed/seen', { method: 'POST', body: JSON.stringify(Object.assign(one ? { feed: L.arg } : { cat: L.arg || '' }, older ? { older: +older } : {})) });
    await listView(L.where, L.arg); refreshCounts(); R.sources = null;
    if (!r.ids.length) { toast(older ? 'Nothing that old here' : 'Nothing to mark'); return; }
    buzz('confirm');
    undoToast(r.ids.length + ' marked seen', () => api('/api/docs/bulk', { method: 'POST', body: JSON.stringify({ ids: r.ids, status: 'unseen' }) })
      .then(() => { toast('Back in Unseen'); refreshCounts(); if (R.list) listView(R.list.where, R.list.arg); }).catch(e => toast(e.message)));
  } catch(e){ toast(e.message); }
}
async function refreshList(){
  const L = R.list; if (!L || refreshList.busy) return;
  refreshList.busy = true; pullShow(70, true);
  try {
    if (L.where === 'feed') { const r = await api('/api/feed/refresh', { method: 'POST' }); toast(r.busy ? 'Already syncing' : r.new ? r.new + ' new' : 'Nothing new'); }
    else { await api('/api/sync', { method: 'POST' }); toast('Synced'); }
    R.sources = null;
    if (R.list === L) await listView(L.where, L.arg);
    refreshCounts();
  } catch(e){ toast(e.message); }
  finally { refreshList.busy = false; pullShow(0); }
}

/* ---------- a phone: swipe a row, hold it to select, pull the list down to refresh ---------- */
// Feed: right marks seen, left saves to the Library. Library: right archives, left is Later.
const swipeActs = (feed, dx) => feed ? (dx > 0 ? ['seen', R.tabs.feed === 'seen' ? 'Unseen' : 'Seen'] : ['save', 'Save']) : (dx > 0 ? ['archive', R.tabs.library === 'archive' ? 'Inbox' : 'Archive'] : ['later', R.tabs.library === 'later' ? 'Inbox' : 'Later']);
const SW = { row: null, ate: 0 };
function swipeEnd(row, keep){
  row.classList.add('settle'); row.style.setProperty('--sx', '0px');
  setTimeout(() => { row.classList.remove('swiping', 'settle', 'armed'); const b = row.querySelector('.swbg'); if (b && !keep) b.remove(); }, 200);
}
document.addEventListener('pointerdown', e => {
  if (e.pointerType !== 'touch' || !R.list) return;
  const row = e.target.closest('#rows .row[data-doc]'); if (!row) return;
  Object.assign(SW, { row, x: e.clientX, y: e.clientY, dx: 0, on: false, id: e.pointerId, armed: false });
  clearTimeout(SW.long);
  SW.long = setTimeout(() => {      // held still: start selecting, as a phone's lists do
    if (SW.row !== row || SW.on) return;
    SW.row = null; SW.ate = Date.now();
    if (!R.selecting) { R.selecting = true; const b = $('[data-ract=selmode]'); if (b) { b.classList.add('on'); b.textContent = 'Done'; } }
    pick(row.dataset.doc, true); drawRows(); buzz('long');
  }, 520);
}, { passive: true });
document.addEventListener('pointermove', e => {
  const s = SW; if (!s.row || e.pointerId !== s.id) return;
  const dx = e.clientX - s.x, dy = e.clientY - s.y;
  if (!s.on) {
    if (Math.abs(dy) > 10) { s.row = null; clearTimeout(s.long); return; }
    if (Math.abs(dx) < 14 || R.selecting || R.multi.size) { if (Math.abs(dx) >= 14) { s.row = null; clearTimeout(s.long); } return; }
    s.on = true; clearTimeout(s.long);
    s.row.classList.add('swiping');
    s.row.insertAdjacentHTML('afterbegin', '<span class="swbg" aria-hidden="true"><b></b></span>');
  }
  const w = s.row.offsetWidth, act = swipeActs(R.list.where === 'feed', dx), armed = Math.abs(dx) > w * .3;
  s.dx = dx;
  s.row.style.setProperty('--sx', dx + 'px');
  const bg = s.row.querySelector('.swbg');
  bg.className = 'swbg ' + (dx > 0 ? 'r' : 'l') + ' sw-' + act[0]; bg.firstChild.textContent = act[1];
  if (armed !== s.armed) { s.armed = armed; s.row.classList.toggle('armed', armed); if (armed) buzz('tick'); }
}, { passive: true });
function swipeUp(e){
  const s = SW; if (!s.row || e.pointerId !== s.id) return;
  clearTimeout(s.long);
  const row = s.row; s.row = null;
  if (!s.on) return;
  s.ate = Date.now();
  const L = R.list, id = row.dataset.doc, d = L && L.items.find(x => x.id === id);
  if (e.type === 'pointercancel' || !s.armed || !d) { swipeEnd(row); return; }
  const feed = L.where === 'feed', act = swipeActs(feed, s.dx)[0];
  row.classList.add('settle', 'gone'); row.style.setProperty('--sx', (s.dx > 0 ? 1 : -1) * row.offsetWidth + 'px');
  buzz('confirm');
  setTimeout(async () => {
    await docAct(act, id);
    if (L.items.find(x => x.id === id)) swipeEnd(row);       // it didn't go: docAct said why (it gave the Undo too)
  }, 170);
}
document.addEventListener('pointerup', swipeUp, { passive: true });
document.addEventListener('pointercancel', swipeUp, { passive: true });
// A swipe or a hold isn't a tap: don't open the row under the finger.
document.addEventListener('click', e => { if (Date.now() - SW.ate < 450 && e.target.closest && e.target.closest('#rows')) { e.preventDefault(); e.stopPropagation(); } }, true);
document.addEventListener('contextmenu', e => { if (e.target.closest && e.target.closest('#rows .row') && matchMedia('(pointer:coarse)').matches) e.preventDefault(); });

const PR = { y: null };
function pullShow(d, spin){
  let p = $('#ptr');
  if (!p) { document.body.insertAdjacentHTML('beforeend', '<div class="ptr" id="ptr" aria-hidden="true">' + ICON.refresh + '</div>'); p = $('#ptr'); }
  p.style.setProperty('--pd', d + 'px'); p.style.setProperty('--pr', (d * 4) + 'deg');
  p.classList.toggle('on', d > 0); p.classList.toggle('spin', !!spin); p.classList.toggle('ready', d >= 60);
}
document.addEventListener('touchstart', e => {
  PR.y = null;
  const m = $('#main');
  if (!R.list || !['feed', 'library', 'view'].includes(C.S.route[0]) || !m || m.scrollTop > 0 || e.touches.length !== 1 || !$('#modal').hidden || refreshList.busy) return;
  if (!e.target.closest('#main')) return;
  PR.y = e.touches[0].clientY; PR.x = e.touches[0].clientX; PR.on = false; PR.d = 0;
}, { passive: true });
document.addEventListener('touchmove', e => {
  if (PR.y == null) return;
  const dy = e.touches[0].clientY - PR.y, dx = e.touches[0].clientX - PR.x;
  if (!PR.on) {
    if (dy < 10 || Math.abs(dx) > dy || SW.on) { if (dy < -4 || Math.abs(dx) > 10 || SW.on) PR.y = null; return; }
    if ($('#main').scrollTop > 0) { PR.y = null; return; }
    PR.on = true;
  }
  if (e.cancelable) e.preventDefault();
  PR.d = Math.min(96, (dy - 10) * .5); pullShow(PR.d);
}, { passive: false });
document.addEventListener('touchend', () => {
  if (PR.on) { if (PR.d >= 60) { buzz('tick'); refreshList(); } else pullShow(0); }
  PR.y = null; PR.on = false;
}, { passive: true });

/* ---------- several at once ---------- */
function drawBulk(){
  const bar = $('#bulkbar'), L = R.list; if (!bar || !L) return;
  const n = R.multi.size;
  $('#rows') && $('#rows').classList.toggle('picking', R.selecting || n > 0);
  if (!n) { bar.hidden = true; bar.innerHTML = ''; return; }
  const tab = R.tabs[L.where === 'feed' ? 'feed' : 'library'];
  const acts = L.where === 'feed' ? (tab === 'seen' ? [['unseen', 'Mark unseen']] : [['seen', 'Mark seen']]).concat([['save', 'Save to Library']])
    : (tab === 'inbox' ? [['later', 'Later'], ['archive', 'Archive']] : tab === 'later' ? [['inbox', 'Inbox'], ['archive', 'Archive']] : [['inbox', 'Back to Inbox']]).concat([['star', 'Shortlist'], ['kindle', 'Send to Kindle']]);
  if (C.Learn) acts.push(['area', 'Add to an area']);
  acts.push(['deleted', 'Delete']);
  bar.innerHTML = '<b>' + n + ' selected</b><span class="spacer"></span>' + acts.map(a => '<button class="btn sm' + (a[0] === 'archive' || a[0] === 'seen' ? ' primary' : '') + '" data-bulk="' + a[0] + '">' + a[1] + '</button>').join('') +
    '<button class="btn sm" data-bulk="all">Select all</button><button class="btn sm" data-bulk="none">Clear</button>';
  bar.hidden = false;
}
function pick(id, on){
  if (on === undefined) on = !R.multi.has(id);
  on ? R.multi.add(id) : R.multi.delete(id);
  const r = $('.row[data-doc="' + CSS.escape(id) + '"]');
  if (r) { r.classList.toggle('picked', on); const p = r.querySelector('.pick'); if (p) p.setAttribute('aria-checked', on); }
  R.anchor = id; drawBulk();
}
// Send to the Kindle: one EPUB (a digest for several) into the folder Syncthing shares with it.
async function sendToKindle(ids){
  toast('Making the EPUB…');
  try {
    const r = await api('/api/kindle/send', { method:'POST', body:JSON.stringify({ ids }) });
    toast((r.count > 1 ? 'A digest of ' + r.count + ' on its way to the Kindle' : 'On its way to the Kindle') + (r.skipped.length ? ' · ' + r.skipped.length + ' had no text yet' : ''));
    return r;
  } catch(e){ toast(e.message); return null; }
}
async function bulkAct(act){
  const L = R.list; if (!L) return;
  if (act === 'none') { R.multi.clear(); R.selecting = false; drawRows(); return; }
  if (act === 'all') { visibleItems().forEach(d => R.multi.add(d.id)); drawRows(); return; }
  if (act === 'kindle') { const r = await sendToKindle([...R.multi]); if (r) { R.multi.clear(); R.selecting = false; drawRows(); } return; }
  if (act === 'area') { const n = R.multi.size; toArea([...R.multi], n > 1 ? n + ' selected' : (L.items.find(x => R.multi.has(x.id)) || {}).title); return; }
  const ids = [...R.multi]; if (!ids.length) return;
  const bar = $('#bulkbar'); if (bar) bar.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try {
    if (act === 'star' || act === 'save') {
      let n = 0;
      for (const id of ids) {
        try {
          if (act === 'star') { await api('/api/docs/' + encodeURIComponent(id) + '/star', { method:'PUT', body:JSON.stringify({ starred:true }) }); const d = L.items.find(x => x.id === id); if (d) d.starred = 1; }
          else await api('/api/docs/' + encodeURIComponent(id) + '/save', { method:'POST' });
          n++;
        } catch(e){}
      }
      toast(act === 'star' ? n + ' on the Shortlist' : n + ' saved to Library');
    } else {
      const before = {}; ids.forEach(id => { const d = L.items.find(x => x.id === id); if (d) before[id] = d.status; });
      const r = await api('/api/docs/bulk', { method:'POST', body:JSON.stringify({ ids, status: act }) });
      const gone = new Set(r.done);
      // Undo puts each one back where it was.
      const back = {}; r.done.forEach(id => { if (before[id]) (back[before[id]] = back[before[id]] || []).push(id); });
      pushUndo(({ deleted: 'Deleted ', archive: 'Archived ', later: 'Moved to Later ', seen: 'Marked seen ', unseen: 'Back in Unseen ', inbox: 'Back in Inbox ' }[act] || '') + r.done.length,
        () => Promise.all(Object.entries(back).map(([st, xs]) => api('/api/docs/bulk', { method:'POST', body:JSON.stringify({ ids: xs, status: st }) }))));
      L.items = L.items.filter(d => !gone.has(d.id));
      if (!L.items.find(d => d.id === R.sel)) R.sel = L.items[0] ? L.items[0].id : null;
      undoToast({ seen:'Marked seen', unseen:'Back in Unseen', later:'Moved to Later', archive:'Archived', inbox:'Back in Inbox', deleted:'Deleted' }[act] + ': ' + r.done.length + (r.failed.length ? ' · ' + r.failed.length + ' didn’t go through' : ''));
    }
    R.multi.clear(); R.selecting = false; drawRows(); refreshCounts();
  } catch(e){ toast(e.message); drawBulk(); }
}
function selectRow(id){
  R.sel = id;
  $$('.row').forEach(r => { const on = r.dataset.doc === id; r.classList.toggle('on', on); r.setAttribute('aria-selected', on); });
  const d = R.list && R.list.items.find(x => x.id === id);
  const info = $('#lvinfo'); if (info) info.innerHTML = infoHTML(d);
}
async function docAct(act, id){
  const L = R.list, d = (L && L.items.find(x => x.id === id)) || (R.doc && R.doc.id === id ? R.doc : null);
  if (!d) return;
  try {
    if (act === 'star') {
      const on = !d.starred; await api('/api/docs/' + encodeURIComponent(id) + '/star', { method:'PUT', body:JSON.stringify({ starred:on }) });
      for (const x of [d, R.doc, ...(L ? L.items : [])]) if (x && x.id === id) x.starred = on ? 1 : 0;
      undoToast(on ? 'On the Shortlist' : 'Off the Shortlist', () => api('/api/docs/' + encodeURIComponent(id) + '/star', { method:'PUT', body:JSON.stringify({ starred:!on }) })); refreshCounts();
      if (R.doc && R.doc.id === id) drawReaderTop();
      if (L && !(L.arg === KIND_STAR && !on)) { drawRows(); return; }
    }
    else if (act === 'save') { const r = await api('/api/docs/' + encodeURIComponent(id) + '/save', { method:'POST' }); toast('Saved to the Library');
      if (R.doc && R.doc.id === id) { if (Pl.cur && Pl.cur.doc === id) { Pl.cur.doc = r.id; Pl.cur.open = '#read/' + encodeURIComponent(r.id); } location.hash = 'read/' + encodeURIComponent(r.id); return; } }
    else {
      const status = act === 'seen' ? (d.status === 'seen' ? 'unseen' : 'seen') : act === 'later' ? (d.status === 'later' ? 'inbox' : 'later') : act === 'archive' ? (d.status === 'archive' ? 'inbox' : 'archive') : act === 'delete' ? 'deleted' : act;
      const before = d.status;
      await api('/api/docs/' + encodeURIComponent(id) + '/status', { method:'POST', body:JSON.stringify({ status }) });
      const hls = (R.doc && R.doc.id === id ? R.doc.highlights.length : d.highlights) || 0;
      undoToast({ seen:'Marked seen', unseen:'Back in Unseen', later:'Moved to Later', archive:'Archived', inbox:'Back in Inbox', deleted: 'Deleted' }[status],
        () => api('/api/docs/' + encodeURIComponent(id) + '/status', { method:'POST', body:JSON.stringify({ status: before }) }));
      if (R.doc && R.doc.id === id && (status === 'seen' || status === 'archive' || status === 'deleted' || (status === 'later' && store.get('autoAdvance', false)))) {
        stopTTS();
        const nx = store.get('autoAdvance', false) && neighbor(id, 1);
        if (L) { const i = L.items.findIndex(x => x.id === id); if (i >= 0) L.items.splice(i, 1); }
        if (nx) location.hash = 'read/' + encodeURIComponent(nx.id); else leaveDoc(d);
        return;
      }
      if (R.doc && R.doc.id === id) { R.doc.status = status; drawReaderTop(); }
    }
    if (L) {
      const i = L.items.findIndex(x => x.id === id);
      L.items.splice(i, 1);
      if (R.sel === id) R.sel = L.items[Math.min(i, L.items.length - 1)] ? L.items[Math.min(i, L.items.length - 1)].id : null;
      drawRows();
    }
    refreshCounts();
  } catch(e){ toast(e.message); }
}

// Add to an area (learn.js L.pick), for one doc or the rows picked. A Feed item is saved to the Library as it
// goes in: the reader moves to the saved copy (as Save to Library does), a list shows it gone from the Feed.
function toArea(ids, title){
  let again = 0;
  C.Learn.pick(ids.map(id => 'doc:' + id), title, (was, now) => {
    const id = was.slice(4), nid = now.slice(4);
    if (R.doc && R.doc.id === id) {
      if (Pl.cur && Pl.cur.doc === id) { Pl.cur.doc = nid; Pl.cur.open = '#read/' + encodeURIComponent(nid); }
      C.swap('#read/' + encodeURIComponent(nid));
    }
    if (R.multi.delete(id)) R.multi.add(nid);
    clearTimeout(again);
    again = setTimeout(() => { refreshCounts(); if (R.list && R.list.where === 'feed' && !R.doc) listView(R.list.where, R.list.arg); }, 300);
  });
}

/* ---------- the reading view ---------- */
// Back from an article: to the page before it in Daf, or, opened straight from a link (the
// extension's Open in Daf, a Signal message), to its list.
function leaveDoc(d){
  if ((C.S.navs || 0) > 1) history.back();
  else location.hash = d && d.where_ === 'feed' ? 'feed' : d && d.where_ === 'podcast' ? 'podcasts' :
    d && d.kind === 'torah' ? (d.sefaria && d.sefaria.book && !d.sefaria.parasha ? 'torah/book/' + encodeURIComponent(d.sefaria.book) : 'torah') :
    d && d.kind && KIND[d.kind] ? 'library/' + d.kind : 'library/article';
}
C.leaveDoc = leaveDoc;
C.keepBar = () => { R.keepBar = Date.now() + 900; };   // a scroll that isn't reading on (sefaria.js)
// For the Feeds page and its menu (feeds.js): edit a feed, the counts again, the Sources list again.
C.FeedSrc = { edit: id => openFeedEdit(id), refresh: () => refreshCounts(), invalidate: () => { R.sources = null; } };   // the PDF's pages leave the same way (pdfview.js)
const fmtT = t => { t = Math.max(0, Math.floor(t || 0)); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), x = t % 60; return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0'); };
// X saves a tweet's title as '(2) Name on X: "first tweet" / X'. Show "Name" and the tweet apart.
function tweetParts(d){
  const m = d && d.kind === 'tweet' ? /^(?:\(\d+\)\s*)?(.+?) on X:\s*["“]([\s\S]*)["”]\s*\/\s*X$/.exec(d.title || '') : null;
  return m ? { title: m[1] + ' on X', lead: m[2] } : { title: d ? d.title : '', lead: '' };
}
const TLNAME = { both: 'עב · EN', he: 'עברית', en: 'English' };
function setTL(v){
  const main = $('#main'), top = main.getBoundingClientRect().top + 70;
  const at = $$('#docbody .verse').find(x => x.getBoundingClientRect().bottom > top), off = at ? at.getBoundingClientRect().top : 0;
  store.set('torahLang', v); document.body.dataset.tl = v;
  if (at) { R.keepBar = Date.now() + 900; main.scrollTop += at.getBoundingClientRect().top - off; }
  $$('[data-tlang]').forEach(x => { x.classList.toggle('on', x.dataset.tlang === v); x.setAttribute('aria-checked', x.dataset.tlang === v); });
  const c = $('[data-tlcycle]'); if (c) c.textContent = TLNAME[v];
}
// X's login wall, which Karakeep saves along with the tweets. Hidden, never removed (highlights count blocks).
const XJUNK = /^(Don’t miss what’s happening|Don't miss what's happening|People on X are the first to know\.?|Log in|Sign up|Trending now|Post|Conversation|Relevant people|What’s happening|New to X\?|Sign up now to get your own personalized timeline!|Terms of Service|Privacy Policy|Cookie Policy|Show more|@\w+)$/i;
function blockHTML(b, i){
  if (R.junk && R.junk.has(i)) return '';
  if (b.t === 'pg') return '<div class="pgmark" aria-label="Page ' + esc(b.h) + '"><span>' + esc(b.h) + '</span></div>';
  // (a text from Sefaria's library may have only one language: it shows in every view; hh keeps its bold, sefaria.py)
  if (b.t === 'verse') return '<div class="verse' + (i === R.focus ? ' focus' : '') + (!b.he ? ' enonly' : !b.h ? ' heonly' : '') + (/:1$/.test(b.n || '') ? ' vgroup' : '') + '" data-i="' + i + '"><span class="vn">' + esc(b.n) + '</span><p class="vhe" dir="rtl" lang="he">' + (b.hh || esc(b.he || '')) + '</p><p class="ven">' + b.h + '</p></div>';
  if (b.t === 'cue') return '<div class="tl" data-li="' + i + '"><button class="ts" data-seek="' + b.ts + '" aria-label="Play from ' + fmtT(b.ts) + '">' + fmtT(b.ts) + '</button><p data-i="' + i + '" class="cue' + (i === R.focus ? ' focus' : '') + '"' + dirAttr(b.x) + '>' + (b.spk ? '<span class="spk">' + esc(b.spk) + '</span> ' : '') + b.h + '</p></div>';
  if (b.t === 'h3' && b.ts != null) return '<h3 data-i="' + i + '" class="chap"><button class="ts" data-seek="' + b.ts + '">' + fmtT(b.ts) + '</button> ' + b.h + '</h3>';
  if (b.t === 'img' && R.avatars && R.avatars.has(b.src)) return '';
  if (b.t === 'img') return '<figure class="fig" data-img="' + i + '"><img src="' + esc(b.src) + '" alt="' + esc(b.alt || '') + '" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></figure>';
  const tag = b.t === 'h2' || b.t === 'h3' ? b.t : b.t === 'blockquote' ? 'blockquote' : b.t === 'pre' ? 'pre' : 'p';
  const cls = (b.t === 'li' ? 'li ' : '') + (R.avatars && b.t === 'p' ? 'tw ' : '') + (i === R.focus ? 'focus' : '');
  return '<' + tag + ' data-i="' + i + '" class="' + cls.trim() + '"' + dirAttr(b.x) + '>' + b.h + '</' + tag + '>';
}
// Code shape (Aa; hl.js H.shape): an article's paragraphs, list items and quotations as lines of code. On
// opening, before the highlights are marked; switched on or off, each of those blocks drawn again from
// the article's own HTML (shaped or not), its highlights marked again, and the page kept where it was.
const SHAPED = b => b && !['h2', 'h3', 'pre', 'img', 'pg', 'verse', 'cue'].includes(b.t);
function shapeBlocks(first){
  const d = R.doc, body = $('#docbody'); if (!d || !body || !H.shape) return;
  const on = !!store.get('type', {}).codeshape;
  if (first ? !on : (body.dataset.cs === '1') === on) return;
  const main = $('#main'), top = main.getBoundingClientRect().top + 60;
  const at = first ? null : $$('#docbody [data-i]').find(x => x.getBoundingClientRect().bottom > top), off = at ? at.getBoundingClientRect().top : 0;
  if (!first) d.highlights.forEach(h => unmark(h.id));
  $$('#docbody [data-i]').forEach(el => {
    const i = +el.dataset.i, b = d.blocks[i]; if (!SHAPED(b) || (R.junk && R.junk.has(i)) || el.closest('.tl')) return;
    if (!first) { el.innerHTML = b.h; el.removeAttribute('data-shaped'); }
    if (on) H.shape(el);
  });
  body.dataset.cs = on ? '1' : '';
  if (first) return;
  applyMarks();
  if (at) { R.keepBar = Date.now() + 900; main.scrollTop += at.getBoundingClientRect().top - off; }
  if (C.Margin && C.Margin.active()) C.Margin.draw();
}
window.addEventListener('daf-type', () => shapeBlocks(false));
function applyMarks(){
  const d = R.doc, body = $('#docbody'); if (!d || !body) return;
  d.highlights.forEach(h => {
    if (H.picture(h.text)) { markImg(h); return; }
    if (!h.pos || h.pos.b == null) h.pos = findPos(h.text, h.pos && h.pos.pre);   // Karakeep's and the browser extension's come without a place in Daf's text
    if (h.pos && h.pos.b != null) markHl(h);
  });
}
// A highlighted picture: its figure gets the color's frame. Found by its block, else by its address.
function markImg(h){
  const pic = H.picture(h.text); if (!pic) return null;
  let f = h.pos && h.pos.b != null ? $('#docbody figure[data-img="' + h.pos.b + '"]') : null;
  if (!f || (f.querySelector('img') || {}).getAttribute('src') !== (h.pos && h.pos.img || pic.src)) {
    f = $$('#docbody figure[data-img]').find(x => { const im = x.querySelector('img'); return im && (im.getAttribute('src') === pic.src || im.src === pic.src); }) || null;
    if (f) h.pos = Object.assign({}, h.pos || {}, { b: +f.dataset.img, s: 0, e: 0, img: pic.src });
  }
  if (!f) return null;
  f.classList.add('hlimg'); f.dataset.h = h.id; f.dataset.color = h.color || 'yellow';
  f.classList.toggle('has-note', !!(h.user_note || '').trim());
  return f;
}
// Selecting a picture: tap or click it, then Highlight, or h.
function pickImg(f){
  const d = R.doc; if (!d) return;
  const i = +f.dataset.img, h = f.dataset.h && d.highlights.find(x => x.id === f.dataset.h);
  if (h) { showHlBar(h); return; }
  R.imgSel = i; $$('#docbody figure.picked').forEach(x => x.classList.remove('picked')); f.classList.add('picked');
  H.show(H.imgBar(), f.getBoundingClientRect(), { img: i, text: d.blocks[i].alt || '' });
}
async function highlightImg(i, withNote){
  const d = R.doc, b = d && d.blocks[i]; if (!b || b.t !== 'img') return;
  H.hide(); R.imgSel = null; $$('#docbody figure.picked').forEach(x => x.classList.remove('picked'));
  const text = '![' + String(b.alt || '').replace(/[\[\]\n]+/g, ' ').trim() + '](' + b.src + ')', color = H.color();
  try {
    const r = await api('/api/docs/' + encodeURIComponent(d.id) + '/highlights', { method:'POST', body:JSON.stringify({ b: i, s: 0, e: 0, text, img: b.src, color }) });
    const h = { id: r.id, text, pos: { b: i, s: 0, e: 0, img: b.src }, user_note: null, color, source: 'daf', tags: [], created: Date.now() / 1000 };
    d.highlights = d.highlights.filter(x => x.id !== h.id).concat(h);
    markImg(h); drawToc();
    if (!d.vault_path) d.vault_path = 'Reference/clippings/…';
    if (r.saved_as) movedToLibrary(d, r.saved_as);
    if (withNote) openNoteA(h); else { drawPanel(); showHlBar(h); }
  } catch(err){ toast(err.message); }
}
const reEsc = w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
// pre (from the browser extension): the words just before it, which pick between two places with the same words.
// One word is found as a whole word, and its words before choose which of its places it is.
function findPos(text, pre){
  const words = String(text || '').trim().split(/\s+/).filter(Boolean); if (!words.length) return null;
  const head = words.length === 1 ? new RegExp('(?<![\\p{L}\\p{N}])' + reEsc(words[0]) + '(?![\\p{L}\\p{N}])', 'gu')
    : new RegExp(words.slice(0, 10).map(reEsc).join('\\s+'), 'g');
  const tail = new RegExp(words.slice(-6).map(reEsc).join('\\s+'));
  const want = String(pre || '').replace(/\s+/g, '').slice(-12); let first = null;
  for (const el of $$('#docbody [data-i]')) {
    const full = el.textContent; head.lastIndex = 0;
    for (let m = head.exec(full); m; m = head.exec(full)) {
      const rest = full.slice(m.index), t = words.length > 10 ? tail.exec(rest) : null;
      const p = { b: +el.dataset.i, s: m.index, e: t ? m.index + t.index + t[0].length : Math.min(full.length, m.index + Math.max(m[0].length, text.length)) };
      const before = full.slice(0, m.index).replace(/\s+/g, '');
      if (!want || (before.length >= want.length ? before.endsWith(want) : want.endsWith(before))) return p;
      first = first || p;
      if (!m[0].length) head.lastIndex++;
    }
  }
  return first;
}
// A highlight can run over several paragraphs: pos {b, s, e} plus be, the block where it ends.
function markHl(h){
  const p = h.pos, b2 = p.be != null ? p.be : p.b, marks = [], k = b2 !== p.b && laneAt($('#docbody [data-i="' + p.b + '"]'), p.s);
  for (let i = p.b; i <= b2; i++) {
    const el = $('#docbody [data-i="' + i + '"]'); if (!el) continue;
    const L = k && laneIn(i, k); if (k && !L) continue;     // over verses: only the language it started in
    marks.push(...markRange(el, i === p.b ? p.s : L ? L.a : 0, i === b2 ? p.e : L ? L.z : el.textContent.length, h));
  }
  if (marks.length) marks[marks.length - 1].classList.add('end');
  return marks;
}
function unmark(id){ $$('figure.hlimg[data-h="' + CSS.escape(id) + '"]').forEach(f => { f.classList.remove('hlimg', 'has-note'); delete f.dataset.h; delete f.dataset.color; }); $$('mark[data-h="' + CSS.escape(id) + '"]').forEach(m => { const p = m.parentNode; while (m.firstChild) p.insertBefore(m.firstChild, m); p.removeChild(m); p.normalize(); }); }
function markRange(el, s, e, h){
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let pos = 0, node; const parts = [];
  while ((node = walker.nextNode())) {
    const len = node.nodeValue.length, a = Math.max(s, pos), b = Math.min(e, pos + len);
    if (a < b) parts.push([node, a - pos, b - pos]);
    pos += len;
  }
  const out = [];
  parts.forEach(([n, a, b]) => {
    const r = document.createRange(); r.setStart(n, a); r.setEnd(n, b);
    const m = document.createElement('mark'); m.className = 'hl' + (h.user_note ? ' has-note' : ''); m.dataset.h = h.id; m.dataset.color = h.color || 'yellow';
    try { r.surroundContents(m); out.push(m); } catch(err){}
  });
  return out;
}
// The item before or after this one in the list it was opened from (the tag filter counts).
function visibleItems(){ const L = R.list; if (!L) return []; return R.tag ? L.items.filter(d => tagsOf(d).includes(R.tag)) : L.items; }
function neighbor(id, dir){ const xs = visibleItems(), i = xs.findIndex(d => d.id === id); return i < 0 ? null : xs[i + dir] || null; }
// The reader's bar: Back, Aa, the title once you're past it, Listen, Save (a Feed item or an episode of
// its own), Done, …, the Notebook (sketchbook.js) and Info. Everything else (Shortlist, Later, Open original, Focus, the next
// and previous in the list) is in the … menu with its key. While you read it slides away, and comes
// back when you scroll up or the pointer nears the top (onScroll, chrome).
function drawReaderTop(){
  const d = R.doc, top = $('#rtop'); if (!d || !top) return;
  const feed = d.where_ === 'feed', pod = d.where_ === 'podcast', playing = R.tts.on && R.tts.doc === d.id && R.tts.playing;
  top.innerHTML = '<button class="ib" data-ract="back" aria-label="Back">' + I.back + '</button>' +
    '<button class="ib aa" data-ract="aa" aria-label="Typography and theme">Aa</button>' +
    (d.kind === 'torah' ? '<button class="btn sm tlcycle" data-tlcycle aria-label="Language: tap to switch">' + TLNAME[store.get('torahLang', 'both')] + '</button>' : '') +
    (d.kind === 'torah' ? '<div class="seg sm tlang" role="radiogroup" aria-label="Language">' + [['both', 'Both'], ['he', 'עברית'], ['en', 'English']].map(x => '<button type="button" role="radio" data-tlang="' + x[0] + '" class="' + ((store.get('torahLang', 'both') === x[0]) ? 'on' : '') + '" aria-checked="' + (store.get('torahLang', 'both') === x[0]) + '">' + x[1] + '</button>').join('') + '</div>' : '') +
    '<span class="rtitle"' + dirAttr(d.title) + '>' + esc(shortTitle(tweetParts(d).title || '')) + '</span>' +     // whether it counts toward the hour shows on Today and in Stats, not over the text (decided 2026-10-11)
    (d.blocks.length && d.kind !== 'video' && !d.episode ? '<button class="ib' + (playing ? ' on' : '') + '" data-ract="listen" title="' + (playing ? 'Pause' : 'Listen') + K.tip('article', 'listen') + '" aria-label="' + (playing ? 'Pause' : 'Listen') + '">' + (playing ? ICON.pause : ICON.listen) + '</button>' : '') +
    (feed || pod ? '<button class="ib" data-dact="save" data-id="' + esc(d.id) + '" title="Save to Library' + K.tip('article', 'save') + '" aria-label="Save to Library">' + ICON.save + '</button>' : '') +
    (pod ? '' : '<button class="ib" data-dact="' + (feed ? 'seen' : 'archive') + '" data-id="' + esc(d.id) + '" title="Done' + K.tip('article', 'archive') + '" aria-label="Done">' + ICON.done + '</button>') +
    (d.has_pdf ? '<a class="btn sm" href="#pdf/' + encodeURIComponent(d.id) + '" data-swap title="The PDF as printed, to read and highlight on">Pages</a>' : '') +
    (C.Music ? C.Music.button() : '') +       // your own music under the page (music.js); on a phone it's in the … menu
    '<button class="ib" data-ract="more" title="More actions (m)" aria-label="More actions"><svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="5" cy="10" r="1.5" fill="currentColor"/><circle cx="10" cy="10" r="1.5" fill="currentColor"/><circle cx="15" cy="10" r="1.5" fill="currentColor"/></svg></button>' +
    // one button for the side panel: the Notebook, Info and Ask (sketchbook.js)
    (C.Sketch ? C.Sketch.button() : '<button class="ib' + (R.panelOpen ? ' on' : '') + '" data-ract="panel" title="Info' + K.tip('article', 'panel') + '" aria-label="Info">' + ICON.panel + '</button>');
}
// The … menu (Readwise's "More actions"): everything the bar doesn't show, with its key.
function openMore(anchor){
  const d = R.doc; if (!d) return;
  const rv = $('#main .rv'); if (rv) rv.classList.remove('chromehide');     // its button is in the bar
  const feed = d.where_ === 'feed', lib = d.where_ === 'library';
  const it = (act, label, key, cls) => '<button data-more="' + act + '"' + (cls ? ' class="' + cls + '"' : '') + '><span>' + label + '</span>' + (key ? '<kbd>' + key + '</kbd>' : '') + '</button>';
  const p = $('#pop'), r = anchor.getBoundingClientRect();
  // on a phone the bar has no room for these, so they're here (see style.css, max-width 600px)
  const phone = matchMedia('(max-width:600px)').matches, pv = neighbor(d.id, -1), nx = neighbor(d.id, 1);
  p.innerHTML = '<div class="menu">' +
    (nx ? it('nextdoc', 'Next in the list', K.label('article', 'nextdoc')) : '') + (pv ? it('prevdoc', 'Previous in the list', K.label('article', 'prevdoc')) : '') +
    (phone ? it('panel', R.panelOpen ? 'Hide the info' : 'Info', '') + (d.has_pdf && d.blocks.length ? it('pages', 'The PDF as printed', '') : '') + (C.Music && C.Music.has ? it('music', 'Music', '') : '') : '') +
    (!feed ? it('star', d.starred ? 'Off the Shortlist' : 'Shortlist', K.label('article', 'star')) : '') +
    (C.Focus ? it('focus', C.Focus.on() ? 'Leave focus mode' : 'Focus mode', K.label('article', 'focus')) : '') + '<hr>' +
    it('note', 'Add a document note', K.label('article', 'docnote')) +
    (C.Margin && C.Margin.can() && d.blocks.length ? it('margin', C.Margin.active() ? 'Hide the margin' : 'Margin', '') : '') +
    (C.Split && C.Split.can() ? it('sbs', C.Split.open() ? 'Close side by side' : 'Side by side', '') : '') +
    (d.blocks.length && d.kind !== 'video' && !d.episode ? it('listen', R.tts.on && R.tts.doc === d.id ? 'Stop reading aloud' : 'Read aloud from here', K.label('article', 'aloud')) : '') +
    it('ask', 'Ask about this', '') +
    (C.Learn ? it('area', 'Add to an area', '') : '') +
    (feed && d.url ? it('full', d.full ? 'Load the full article again' : 'Load the full article', '') : '') +
    (d.blocks.length && d.kind !== 'video' && d.kind !== 'podcast' ? it('kindle', d.kindle_sent ? 'Send to the Kindle again' : 'Send to the Kindle', '') : '') +
    (deviceKeeps() && d.blocks.length ? it('device', R.onDevice && R.onDevice.pinned.has(d.id) ? 'Remove from this device' : 'Keep on this device', '') : '') + '<hr>' +
    (d.where_ === 'podcast' ? it('save', 'Save to Library', K.label('article', 'save')) :
     feed ? it('save', 'Save to Library', K.label('article', 'save')) + it('seen', d.status === 'seen' ? 'Back to Unseen' : 'Mark seen', K.label('article', 'archive')) :
     lib ? it('later', d.status === 'later' ? 'Back to Inbox' : 'Read later', K.label('article', 'later')) + it('archive', d.status === 'archive' ? 'Back to Inbox' : 'Archive', K.label('article', 'archive')) : '') +
    it('reset', 'Reset reading progress', K.label('article', 'reset')) + (d.id.startsWith('sef:') ? '' : it('meta', 'Edit title and author', K.label('article', 'meta')) + it('delete', 'Delete', K.label('article', 'delete'), 'danger')) + '<hr>' +
    (d.url ? it('open', 'Open the original', K.label('article', 'open')) + it('copy', 'Copy the link', K.label('article', 'copy')) : '') +
    (d.vault_path ? it('vault', 'Open the note in Obsidian', '') : '') +
    (phone ? '' : it('keys', 'Keyboard shortcuts', '?')) + '</div>';
  p.hidden = false; p.style.left = Math.max(8, Math.min(window.innerWidth - 300, r.right - 280)) + 'px'; p.style.top = (r.bottom + 8) + 'px';
  if (deviceKeeps() && d.blocks.length) deviceList().then(on => {   // opened from a link or a card, no list has asked yet
    const b = p.querySelector('[data-more="device"] span');
    if (b && on) b.textContent = on.pinned.has(d.id) ? 'Remove from this device' : 'Keep on this device';
  });
}
function moreAct(a){
  const d = R.doc; if (!d) return;
  $('#pop').hidden = true;
  if (a === 'nextdoc' || a === 'prevdoc') { const nb = neighbor(d.id, a === 'nextdoc' ? 1 : -1); if (nb) location.hash = 'read/' + encodeURIComponent(nb.id); }
  else if (a === 'panel') { if (C.Focus && C.Focus.on()) { drawPanel(); C.Focus.panel(); return; } setPanel(!panelOn()); }
  else if (a === 'full') loadFull(d.id);
  else if (a === 'device') deviceList().then(on => keepOnDevice(d.id, !(on && on.pinned.has(d.id))));
  else if (a === 'pages') C.swap('#pdf/' + encodeURIComponent(d.id));
  else if (a === 'music') { const b = $('[data-ract="more"]'); if (b && C.Sound) C.Sound.menu(b, true); }
  else if (a === 'note') { R.panel = 'info'; openPanel(); drawPanel(); setTimeout(() => { const x = $('#docnote'); if (x) x.focus(); }, 40); }
  else if (a === 'listen') { if (R.tts.on && R.tts.doc === d.id) stopTTS(); else startTTS(); }
  else if (a === 'margin' && C.Margin) C.Margin.toggle();
  else if (a === 'sbs' && C.Split) C.Split.toggle();
  else if (a === 'kindle') sendToKindle([d.id]).then(r => { if (r) d.kindle_sent = { file: r.file, at: Date.now() / 1000 }; });
  else if (a === 'ask') { R.panel = 'ask'; openPanel(); drawPanel(); setTimeout(() => { const x = $('#rpanel textarea'); if (x) x.focus(); }, 40); }
  else if (a === 'area' && C.Learn) toArea([d.id], d.title);
  else if (['save', 'seen', 'later', 'archive', 'delete', 'star'].includes(a)) docAct(a, d.id);
  else if (a === 'focus' && C.Focus) C.Focus.toggle();
  else if (a === 'reset') api('/api/docs/' + encodeURIComponent(d.id) + '/progress', { method:'DELETE' }).then(() => { d.progress = 0; $('#main').scrollTo({ top:0, behavior:'smooth' }); toast('Back to the start'); }).catch(e => toast(e.message));
  else if (a === 'open' && d.url) window.open(d.url, '_blank', 'noopener');
  else if (a === 'copy' && d.url) navigator.clipboard && navigator.clipboard.writeText(d.url).then(() => toast('Link copied'), () => {});
  else if (a === 'vault' && d.vault_path) location.href = 'obsidian://open?vault=' + encodeURIComponent(d.vault_name || 'vault') + '&file=' + encodeURIComponent(d.vault_path.replace(/\.md$/, ''));
  else if (a === 'keys') showKeys();
  else if (a === 'meta') editMeta();
}
function editMeta(){
  const d = R.doc; if (!d) return;
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false;
  m.innerHTML = '<h2>Edit title and author</h2><label class="mute tiny" for="mtitle">Title</label><input class="field" id="mtitle" value="' + esc(d.title || '') + '"' + dirAttr(d.title) + '>' +
    '<label class="mute tiny" for="mauthor">Author</label><input class="field" id="mauthor" value="' + esc(d.author || '') + '">' +
    '<div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn" data-act="close">Cancel</button><button class="btn primary" id="msave">Save</button></div>';
  const t = $('#mtitle'); t.focus(); t.select();
  const save = async () => {
    try { const r = await api('/api/docs/' + encodeURIComponent(d.id) + '/meta', { method:'PUT', body:JSON.stringify({ title:$('#mtitle').value, author:$('#mauthor').value }) });
      d.title = r.title; d.author = r.author; C.closeModal(); const h = $('.doc h1 a.origt') || $('.doc h1'); if (h) h.textContent = tweetParts(d).title; const by = $('.doc .byline'); if (by) by.innerHTML = [d.author ? '<bdi>' + esc(d.author) + '</bdi>' : '', d.mins ? d.mins + '\u00a0min' : '', d.published ? epochDate(d.published) : ''].filter(Boolean).join(' · '); drawPanel(); toast('Saved'); }
    catch(e){ toast(e.message); }
  };
  $('#msave').onclick = save;
  m.onkeydown = e => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); save(); } };
}
function showKeys(){ K.sheet('article'); }
// A document's tags, from its row, the side pane or t.
function tagDoc(id, anchor){
  const d = (R.list && R.list.items.find(x => x.id === id)) || (R.doc && R.doc.id === id ? R.doc : null); if (!d || !anchor) return;
  api('/api/docs/tags').then(r => H.tagEditor({ id, tags: tagsOf(d) }, anchor.getBoundingClientRect(), x => {
    for (const y of [d, R.doc, ...(R.list ? R.list.items : [])]) if (y && y.id === id) y.tags = x.tags;
    const info = $('#lvinfo'); if (info && R.sel === id) info.innerHTML = infoHTML(d);
  }, { url: '/api/docs/' + encodeURIComponent(id) + '/tags', all: r.tags, plain: true })).catch(e => toast(e.message));
}
async function readView(id){
  stopSel();
  P.doc = null;                                     // an episode's page: the episode itself plays on in the player
  $('#main').innerHTML = '<div class="rv"><div class="top" id="rtop"><button class="ib" data-ract="back" aria-label="Back">' + I.back + '</button></div><div class="docwrap"><div class="doc"><span class="mute">Loading…</span></div></div></div>';
  let d;
  try { d = await api('/api/docs/' + encodeURIComponent(id)); } catch(e){ $('.doc').innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  // a Feed item saved to the Library: that copy, with its highlights and notes
  if (d.in_library && d.in_library !== id) { location.replace('#read/' + encodeURIComponent(d.in_library)); return; }
  R.doc = d; R.focus = 0; document.body.dataset.tl = store.get('torahLang', 'both');
  R.junk = d.kind === 'tweet' ? new Set(d.blocks.map((b, i) => [b, i]).filter(([b]) => XJUNK.test((b.x || '').trim())).map(([, i]) => i)) : null;
  const heads = d.blocks.map((b, i) => [b, i]).filter(x => (x[0].t === 'h2' || x[0].t === 'h3') && !(R.junk && R.junk.has(x[1])));
  const showToc = R.toc && window.innerWidth > 1000 && (heads.length > 1 || d.highlights.length);
  let h = '<div class="progress"><i id="rprog"></i></div><div class="rv"><div class="top" id="rtop"></div><div class="rvgrid' + (showToc ? '' : ' notoc') + (R.panelOpen ? ' withpanel' : '') + '">' +
    '<nav class="toc" aria-label="Contents" id="toc"></nav><div class="docwrap"><article class="doc">' +
    '<div class="eyebrow"' + dirAttr(d.source) + '>' + esc([d.source, d.category].filter(Boolean).join(' · ')) + '</div><h1' + dirAttr(d.title) + '>' +
    // the title opens the original, in the browser (the apps send target=_blank out of Daf)
    (/^https?:\/\//i.test(d.url || '') ? '<a class="origt" href="' + esc(d.url) + '" target="_blank" rel="noopener">' + esc(tweetParts(d).title) + '</a>' : esc(tweetParts(d).title)) + '</h1>' +
    '<div class="byline">' + [d.author ? '<bdi>' + esc(d.author) + '</bdi>' : '', d.mins ? d.mins + '\u00a0min' : '', d.published ? epochDate(d.published) : ''].filter(Boolean).join(' · ') + '</div>';
  if (d.kind === 'video') h += videoHead(d);
  if (d.episode) h += podHead(d);
  if (tweetParts(d).lead) h += '<p class="tweetlead">' + esc(tweetParts(d).lead) + '</p>';
  if (d.kind === 'tweet') { const seen = {}; d.blocks.forEach(b => { if (b.t === 'img') seen[b.src] = (seen[b.src] || 0) + 1; }); R.avatars = new Set(Object.keys(seen).filter(k => seen[k] > 1)); } else R.avatars = null;
  if (!d.blocks.length && (d.reel || d.lecture)) { /* reelHead says where it is; a lecture with no subtitles just plays */ }
  else if (!d.blocks.length && d.episode) { /* podHead says where its transcript is */ }
  else if (!d.blocks.length && d.kind === 'video') h += '<div class="placeholder" id="trstatus">No transcript yet <button class="btn sm" data-tr="captions">Get captions</button> <button class="btn sm" data-tr="whisper">Transcribe</button></div>';
  else if (!d.blocks.length && d.kind === 'pdf') h += '<div class="placeholder">' + (d.preparing ? '<span id="trstatus">Reading the PDF…</span>' : 'Couldn’t read this PDF: ' + esc(d.content_error || '') + '.') + ' <a href="/api/docs/' + encodeURIComponent(d.id) + '/pdf" target="_blank" rel="noopener">Open the original</a></div>';
  else if (!d.blocks.length && d.preparing) h += '<div class="placeholder"><span id="trstatus">Reading the page…</span> <a href="' + esc(d.url || '#') + '" target="_blank" rel="noopener">Open the original</a></div>';
  else if (!d.blocks.length) h += '<div class="placeholder">' + (d.content_error ? (/^Daf /.test(d.content_error) ? esc(d.content_error) : 'Karakeep didn’t answer: ' + esc(d.content_error)) : d.kind === 'pdf' ? 'No text' : d.kind === 'podcast' ? 'Podcast episode' : 'No saved text') + (d.url ? ' <a href="' + esc(d.url) + '" target="_blank" rel="noopener">Open the original</a>' : '') + '</div>';
  else h += '<div class="body" id="docbody">' + d.blocks.map(blockHTML).join('') + '</div>';
  // A feed that sends only the start: the page has the rest (daf/fulltext.py)
  if (d.where_ === 'feed' && d.url && !d.full && (d.words || 0) < 220 && !d.episode) h += '<div class="fullnote" id="fullnote"><span>' + (d.blocks.length ? '' : 'No text from the feed') +
    '</span><button class="btn sm" data-ract="full">Load the full article</button></div>';
  h += '</article>' + (d.mins && d.kind !== 'video' && !d.episode && d.blocks.length ? '<div class="rleft" id="rleft" aria-live="off">' + d.mins + ' min left</div>' : '') + '</div><aside class="rpanel" id="rpanel"></aside></div></div>';
  $('#main').innerHTML = h;
  drawReaderTop(); drawToc(); shapeBlocks(true); applyMarks(); drawPanel(); bionicDoc();
  if (d.kind === 'video') startPlayer(d);
  if (d.episode) startPod(d);
  if (d.preparing || (d.episode && ['queued', 'running'].includes(d.episode.transcript.status))) pollTranscript(d.id);
  const main = $('#main');
  if (d.progress > 3 && d.progress < 98 && !(d.kind === 'video' && VV.mode === 'theater')) setTimeout(() => { R.lastY = (main.scrollHeight - main.clientHeight) * d.progress / 100; main.scrollTop = R.lastY; }, 50);   // (picking up isn't reading on: the bar stays)
  main.onscroll = onScroll; R.lastActive = Date.now();
  markSpeaking();
  if (C.Ink) C.Ink.open(d);                           // what's written on it with a pen (ink.js)
  const timed = d.kind === 'video' || !!d.episode;   // the Sketchbook beside it (sketchbook.js), a video's with its time
  if (C.Sketch) C.Sketch.attach({ item: 'doc:' + d.id, kind: 'doc', panel: { el: () => R.doc === d ? $('#rpanel') : null, draw: t => { R.panel = t; drawPanel(); } }, time: timed ? curTime : null, seek: timed ? seek : null, highlights: () => notebookHls(d), go: h => showHl(h.id) });
  if (C.Sefaria && d.sefaria) C.Sefaria.opened(d);   // a text from Sefaria: the chapters on either side, a verse's connections (sefaria.js)
  if (C.Margin) C.Margin.attach({ item: 'doc:' + d.id, host: () => R.doc === d ? $('#main .rv .doc') : null, places: () => marginPlaces(d),
    open: id => { const h = d.highlights.find(x => x.id === id); if (h) showHlBar(h); } });   // the margin (study.js)
}
// The highlights in the text, for the margin (study.js): each one's top and height from the top of the text.
function marginPlaces(d){
  const doc = $('#main .rv .doc'); if (R.doc !== d || !doc) return [];
  const top = doc.getBoundingClientRect().top, out = [];
  for (const h of d.highlights) {
    const ms = doc.querySelectorAll('mark.hl[data-h="' + CSS.escape(h.id) + '"], figure.hlimg[data-h="' + CSS.escape(h.id) + '"]'); if (!ms.length) continue;
    const rs = [...ms].flatMap(m => [...m.getClientRects()]).filter(r => r.height > 0); if (!rs.length) continue;
    const t = Math.min(...rs.map(r => r.top)), b = Math.max(...rs.map(r => r.bottom));
    out.push({ id: h.id, color: h.color || 'yellow', note: h.user_note || '', top: t - top, h: b - t });
  }
  return out;
}
// The highlights for the Notebook (sketchbook.js): its one page's cards, in the order they're in the text.
function notebookHls(d){
  if (R.doc !== d) return [];
  return d.highlights.map(h => ({ id: h.id, text: h.text, color: h.color || 'yellow', tab: '', where: H.where(h), note: h.user_note || '', raw: h,
    key: h.pos && h.pos.b != null ? h.pos.b + (h.pos.s || 0) / 1e7 : h.pos && h.pos.t != null ? h.pos.t / 1e4 : 1e6 }));
}
function drawToc(){
  if (C.Sketch) C.Sketch.hlChanged();                // the highlights changed: the Notebook's cards too
  const d = R.doc, t = $('#toc'); if (!t || !d) return;
  const heads = d.blocks.map((b, i) => [b, i]).filter(x => (x[0].t === 'h2' || x[0].t === 'h3') && !(R.junk && R.junk.has(x[1])));
  t.innerHTML = '<div class="lbl">Contents</div><button data-jump="0">' + esc(shortTitle(d.title)) + '</button>' + heads.map(x => '<button data-jump="' + x[1] + '"' + dirAttr(x[0].x) + '>' + esc(x[0].x.slice(0, 80)) + '</button>').join('') +
    (d.highlights.length ? '<div class="lbl" style="margin-top:14px">Your highlights</div>' + d.highlights.filter(x => x.pos).map(x => '<button data-jump="' + x.pos.b + '"' + dirAttr(x.text) + '>' + (H.picture(x.text) ? 'A picture' + (H.picture(x.text).alt ? ': ' + esc(H.picture(x.text).alt.slice(0, 60)) : '') : esc(x.text.slice(0, 70)) + '…') + '</button>').join('') : '');
}
function drawPanel(){
  const p = $('#rpanel'), d = R.doc; if (!p || !d) return;
  if (R.panel === 'notebook') R.panel = 'info';      // the Notebook is its own now (sketchbook.js)
  const tabs = (C.Sketch ? [['notebook', 'Notebook']] : []).concat([['info', 'Info'], ['ask', 'Ask']]);
  let h = '<div class="ptabs" role="tablist">' + tabs.map(t => '<button class="ptab' + (R.panel === t[0] ? ' on' : '') + '" data-ptab="' + t[0] + '" role="tab">' + t[1] + '</button>').join('') + '<button class="ib pclose" data-ract="panel" aria-label="Close">' + ICON.close + '</button></div>';
  if (R.panel === 'info') {
    h += '<div class="pbody"><div style="display:flex;flex-direction:column;gap:6px"><label class="lbl" for="docnote">Document note</label><input class="field" id="docnote" placeholder="Note" value="' + esc(d.note || '') + '"></div>' +
      (d.vault_path ? '<div class="vault"><b>In your vault</b><code>' + esc(d.vault_path) + '</code><a class="tiny" href="obsidian://open?vault=' + encodeURIComponent(d.vault_name || 'vault') + '&file=' + encodeURIComponent(d.vault_path.replace(/\.md$/, '')) + '">Open in Obsidian</a></div>' : '') + '</div>' +
      infoHTML(d).replace(/<a class="btn primary"[^>]*>(Read|Watch)<\/a>/, '');
  } else {
    const chips = d.questions || ['Summarize this', 'What’s the main argument?', 'What should I remember from this?'];   // Preferences → AI
    h += '<div class="pbody">' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap">' + chips.map(c => '<button class="chip" data-askq="' + esc(c) + '">' + esc(c) + '</button>').join('') + '</div>' +
      d.asks.map(a => '<div class="qa"><div class="q">' + esc(a.q) + '</div>' + (a.quote ? '<q class="mute tiny">' + esc(a.quote) + '</q>' : '') + '<div class="a">' + esc(a.a).replace(/\n/g, '<br>') + '</div></div>').join('') +
      (R.asking ? '<div class="qa"><div class="q">' + esc(R.asking) + '</div><div class="a mute">Thinking…</div></div>' : '') +
      '<form id="askf" style="display:flex;gap:6px"><input class="field" id="askin" placeholder="Ask" aria-label="Question"><button class="btn primary" type="submit"' + (R.asking ? ' disabled' : '') + '>Ask</button></form></div>';
  }
  p.innerHTML = h;
}
async function ask(q, quote){
  const d = R.doc; if (!d || R.asking) return;
  R.asking = q; R.panel = 'ask'; openPanel(); drawPanel();
  try { const r = await api('/api/docs/' + encodeURIComponent(d.id) + '/ask', { method:'POST', body:JSON.stringify({ q, quote }) }); d.asks.push({ q, quote, a:r.a }); }
  catch(e){ toast(e.message); }
  R.asking = null; if (R.doc === d) drawPanel();
}
function openPanel(){ if (C.Focus && C.Focus.on()) { C.Focus.panel(true); return; } if (C.Sketch || !R.panelOpen) setPanel(true); }
// Info and Ask open or close; the Notebook is the panel's other tab (sketchbook.js), so it makes way.
const panelOn = () => C.Sketch && !(C.Focus && C.Focus.on()) ? C.Sketch.hosting() : !!R.panelOpen;
function setPanel(on){
  if (C.Focus && C.Focus.on()) { drawPanel(); C.Focus.panel(on); return; }
  if (C.Sketch) {                       // Info and Ask are tabs of the side panel, beside the Notebook (sketchbook.js)
    if (on) C.Sketch.tab(R.panel); else if (C.Sketch.hosting()) C.Sketch.hide();
    return;
  }
  R.panelOpen = !!on; const g = $('.rvgrid'); if (g) g.classList.toggle('withpanel', R.panelOpen); drawReaderTop(); if (R.panelOpen) drawPanel();
  if (C.Sketch) C.Sketch.panelChanged(R.panelOpen ? R.panel : null);
}
function onScroll(){
  // (on a touch screen a selection's bar stays and follows the words: the scroll listener below)
  const main = $('#main'), d = R.doc; if (!(H.touch() && H.ctx && H.ctx.kind === 'sel')) stopSel(); R.lastActive = Date.now();
  if (!d) return;
  const max = main.scrollHeight - main.clientHeight, pct = max > 0 ? Math.round(main.scrollTop / max * 100) : 100;
  const bar = $('#rprog'); if (bar) bar.style.width = pct + '%';
  if (!d.lecture && pct > (d.progress || 0) && Date.now() - R.progT > 4000) { R.progT = Date.now(); d.progress = pct; api('/api/docs/' + encodeURIComponent(d.id) + '/progress', { method:'PUT', body:JSON.stringify({ pct }) }).catch(() => {}); }
  chrome(main.scrollTop);
  const left = $('#rleft');
  if (left && d.mins) { const m = Math.round(d.mins * (1 - pct / 100)); left.textContent = pct >= 99 ? 'The end' : m < 1 ? 'Less than a minute left' : m + ' min left'; }
}
// The bar goes while you read on and comes back when you scroll up, reach the top, or bring the
// pointer to it; the title shows in it once the heading has scrolled away. Not while the
// selection's bar or a menu is up, and never on a video's page: there the transcript moves by
// itself (Follow along), and the way out has to stay above the picture.
function chrome(y){
  const rv = $('#main .rv'); if (!rv) return;
  const h1 = $('.doc h1'), past = h1 ? h1.getBoundingClientRect().bottom < 60 : y > 200;
  rv.classList.toggle('titled', past);
  const dy = y - (R.lastY || 0); R.lastY = y;
  const busy = !$('#pop').hidden || H.visible() || Date.now() < (R.keepBar || 0) || (R.doc && R.doc.kind === 'video');     // a jump isn't reading on
  if (y < 80 || dy < -6 || busy) rv.classList.remove('chromehide');
  else if (dy > 6 && y > 160) rv.classList.add('chromehide');
}
document.addEventListener('mousemove', e => { if (e.clientY < 64 && C.S.route[0] === 'read') { const rv = $('#main .rv.chromehide'); if (rv) rv.classList.remove('chromehide'); } }, { passive: true });
function setFocus(i, scroll){
  const d = R.doc; if (!d || !d.blocks.length) return;
  const idx = []; d.blocks.forEach((b, j) => { if (b.t !== 'img') idx.push(j); });
  if (!idx.length) return;
  let k = idx.indexOf(R.focus); if (k < 0) k = 0;
  if (i === '+') k = Math.min(idx.length - 1, k + 1); else if (i === '-') k = Math.max(0, k - 1); else k = Math.max(0, idx.indexOf(i));
  R.focus = idx[k];
  $$('#docbody .focus').forEach(el => el.classList.remove('focus'));
  const el = $('#docbody [data-i="' + R.focus + '"]');
  if (el){ el.classList.add('focus'); if (scroll) { R.keepBar = Date.now() + 1200; el.scrollIntoView({ block:'center', behavior:'smooth' }); } }
}

/* ---------- video (YouTube's privacy-mode player, synced to the transcript) ---------- */
const V = { player: null, playing: false, follow: true, timer: null, cur: -1, doc: null, keptT: 0, kept: 0, away: false, hidAt: 0 };
// Where a video was stopped (kv vidat:<id>, on the doc as video_at): kept every ten seconds while it
// plays, when it's paused and when Daf goes to the background, and it's cued there next time. Near
// its end it's kept as the start, so a finished video starts over.
function keepAt(beacon){
  const d = V.doc; if (!d || d.episode || !V.player || V.away) return;
  let dur = 0;
  try { dur = V.player.getDuration ? V.player.getDuration() || 0 : 0; } catch(e){}
  keepTime(d, curTime(), dur, beacon);
}
function keepTime(d, t, dur, beacon){
  t = Math.floor(t || 0);
  if (!t && !beacon) return;
  if (d.lecture && dur > 0) {          // a lecture is as far along as it has played, not as far as its transcript was scrolled
    const pct = t > dur - 15 ? 100 : Math.floor(t / dur * 100);
    if (pct > (d.progress || 0)) { d.progress = pct;
      fetch('/api/docs/' + encodeURIComponent(d.id) + '/progress', { method: 'PUT', credentials: 'same-origin', keepalive: true,
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pct }) }).catch(() => {}); }
  }
  if (dur && t > dur - 15) t = 0;
  if (t === V.kept) return;
  V.kept = t; d.video_at = t;
  const url = '/api/docs/' + encodeURIComponent(d.id) + '/video-at', body = JSON.stringify({ at: t });
  if (beacon && navigator.sendBeacon) navigator.sendBeacon(url, new Blob([body], { type: 'application/json' }));
  else api(url, { method: 'POST', body }).catch(() => {});
}
document.addEventListener('visibilitychange', () => { if (document.hidden && V.doc) keepAt(true); });
/* ---------- a lecture with the screen off ----------
   A phone stops a video once Daf is behind the lock screen or another app (and Android freezes an app
   that isn't playing soon after), but it lets a sound go on. So a lecture that was playing goes on in
   Daf's player, sound only, from the same second (player.js; Listen.java keeps it playing and puts it
   on the lock screen), and comes back into the picture when Daf is in front again, or when the lecture
   is opened while the player has it. Only on a phone or a tablet: a computer plays the video on. */
const PHONE = /Android|iPhone|iPad/i.test(navigator.userAgent);
const lecItem = id => 'lecture:' + id;
function toPlayer(){
  const d = V.doc, el = $('#lvp');
  if (!d || !d.lecture || !el || !C.Player || V.away) return;
  const at = el.currentTime || 0, dur = el.duration || +d.duration || 0;
  V.away = true;                       // the player's item keeps the place now, not the page
  el.pause();
  C.Player.play({ id: lecItem(d.id), kind: 'lecture', lecture: d.id, title: shortTitle(d.title || ''), sub: [d.source, d.author].filter(Boolean).join(' · '),
    art: d.thumb || '', open: '#read/' + encodeURIComponent(d.id), url: el.currentSrc || lectureSrc(d), duration: dur,
    save: (ev, info) => { if (ev !== 'play' && ev !== 'seek') keepTime(d, info.at, dur, !!info.beacon); } }, { at });
}
function fromPlayer(){
  const d = V.doc, el = $('#lvp'), P = C.Player;
  if (!d || !d.lecture || !el || !P || !P.is(lecItem(d.id))) { V.away = false; return; }
  const at = P.time(), go = P.playing();
  P.stop();                            // (its place is kept as it stops)
  V.away = false;
  const put = () => { try { el.currentTime = at; } catch(e){} if (go) V.player.playVideo(); else el.pause(); };
  if (el.readyState >= 1) put(); else el.addEventListener('loadedmetadata', put, { once: true });
}
document.addEventListener('visibilitychange', () => {
  if (!PHONE) return;
  const el = $('#lvp');
  if (!document.hidden) { fromPlayer(); return; }
  V.hidAt = Date.now();
  if (el && V.doc && V.doc.lecture && !el.paused && !el.ended) toPlayer();
});
const ytId = u => (String(u || '').match(/(?:v=|youtu\.be\/|\/shorts\/|\/embed\/)([A-Za-z0-9_-]{11})/) || [])[1];
// A reel (social.py): Daf's own copy, standing up, in a <video>; V.player speaks the YouTube player's
// few words (getCurrentTime, seekTo, playVideo, pauseVideo), so the transcript, Clip and the keys
// work the same.
function reelHead(d){
  if (!d.media) return '<div class="vhead"><div class="vctl"><a class="btn sm primary" href="' + esc(d.url) + '" target="_blank" rel="noopener">Open on Instagram</a></div></div>';
  return '<div class="vhead"><div class="vframe tall">' +
      '<video id="lvp" controls playsinline preload="metadata"' + (d.thumb ? ' poster="' + esc(d.thumb) + '"' : '') + ' src="' + esc(d.media) + '"></video>' + VCAP + '</div><div class="vctl">' + vAudioBar() +
    '<button class="btn sm" data-vclip="30" title="Highlight the last 30 seconds (c)">Clip 30s</button>' +
      '<label class="tiny mute" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="vfollow" checked> Follow along</label>' +
    vviewBtn() + '<span class="spacer"></span><a class="tiny" href="' + esc(d.url) + '" target="_blank" rel="noopener">Open on Instagram</a></div></div>';
}
// A lecture (lectures.py), wide, in the same <video>: Jellyfin's copy when the server gave one (through
// the public address), else Daf's own file, which is also where it falls back to if Jellyfin's won't play.
function lectureSrc(d){ return d.media_jf || d.media; }
function lectureHead(d){
  return '<div class="vhead"><div class="vframe">' +
      '<video id="lvp" controls playsinline preload="metadata"' + (d.thumb ? ' poster="' + esc(d.thumb) + '"' : '') + ' src="' + esc(lectureSrc(d)) + '"></video>' + VCAP + '</div><div class="vctl">' + vAudioBar() +
    '<button class="btn sm" data-vclip="30" title="Highlight the last 30 seconds (c)">Clip 30s</button>' +
      '<label class="tiny mute" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="vfollow" checked> Follow along</label>' +
    vviewBtn() + '<span class="spacer"></span>' + (d.url ? '<a class="tiny" href="' + esc(d.url) + '" target="_blank" rel="noopener">Course page</a>' : '') + '</div></div>';
}
function startReel(){
  const el = $('#lvp'); if (!el) return;
  V.player = { getCurrentTime: () => el.currentTime || 0, getDuration: () => el.duration || 0, seekTo: t => { el.currentTime = t; },
               playVideo: () => { const p = el.play(); if (p && p.catch) p.catch(() => {}); }, pauseVideo: () => el.pause(),
               setPlaybackRate: r => { el.playbackRate = r; }, getPlayerState: () => el.paused ? 2 : 1 };
  const on = e => { V.playing = !el.paused && !el.ended; R.lastActive = Date.now(); vAudioDraw(); if (e && e.type === 'pause') keepAt(); };
  // opened at a moment (#read/<id>/t:<seconds>, from Learn's Ask), else where it was left
  const asked = R.podAt != null && V.doc && !V.doc.episode ? Math.floor(R.podAt) : null;
  if (asked != null) { R.podAt = null; R.podPlay = false; setTimeout(() => { const i = cueAt(asked); if (i >= 0) setFocus(i, true); }, 300); }
  const was = asked != null ? asked : V.doc && V.doc.video_at > 5 ? V.doc.video_at : 0;
  if (was) el.addEventListener('loadedmetadata', () => { if (!el.currentTime) el.currentTime = was; }, { once: true });
  if (V.doc && V.doc.media_jf && V.doc.media) el.addEventListener('error', () => {
    const t = el.currentTime || was || 0, go = !el.paused;
    el.src = V.doc.media; el.addEventListener('loadedmetadata', () => { el.currentTime = t; if (go) V.player.playVideo(); }, { once: true });
  }, { once: true });
  ['play', 'playing', 'pause', 'ended'].forEach(ev => el.addEventListener(ev, on));
  // the phone stopped it as Daf went behind the lock screen, before Daf heard it had gone: the player takes it
  if (PHONE && V.doc && V.doc.lecture) el.addEventListener('pause', () => { if (document.hidden && Date.now() - (V.hidAt || 0) < 3000 && !el.ended) toPlayer(); });
  // the player has this lecture (it played on with the screen off): the picture takes it back
  if (V.doc && V.doc.lecture && C.Player && C.Player.is(lecItem(V.doc.id))) fromPlayer();
  el.addEventListener('loadedmetadata', vApply, { once: true });
  // a post that's square or wide (Instagram's feed has both) gets a frame its own shape
  el.addEventListener('loadedmetadata', () => {
    const f = el.parentNode, w = el.videoWidth, h = el.videoHeight;
    if (w && h && w > h * 0.9) { f.classList.remove('tall'); f.classList.add('wide'); f.style.aspectRatio = w + '/' + h; }
  });
  V.timer = setInterval(syncCue, 500);
}
function videoHead(d){
  if (d.lecture) return lectureHead(d);
  if (d.reel) return reelHead(d);
  const id = ytId(d.url);
  return '<div class="vhead"><div class="vframe"><div id="ytp"></div>' + VCAP + '</div><div class="vctl">' + vAudioBar() +
    '<button class="btn sm" data-vclip="30" title="Highlight the last 30 seconds (c)">Clip 30s</button>' +
    '<label class="tiny mute" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="vfollow" checked> Follow along</label>' + vviewBtn() + '<span class="spacer"></span>' +
    (id ? '<a class="tiny" href="https://tube.tiresia.xyz/watch/' + id + '" target="_blank" rel="noopener">Watch in Materialious</a>' : '') + '</div></div>';
}
function startPlayer(d){
  if (V.doc && V.doc !== d) keepAt();
  clearInterval(V.timer); V.player = null; V.cur = -1; V.playing = false; V.doc = d; V.kept = d.video_at || 0; V.away = false;
  if (d.reel || d.lecture) { startReel(); return; }
  const id = ytId(d.url); if (!id) return;
  // opened at a moment (#read/<id>/t:<seconds>, from Learn's Ask): it starts there, its line in view
  const at = !d.episode && R.podAt != null ? Math.floor(R.podAt) : !d.episode && d.video_at > 5 ? Math.floor(d.video_at) : 0;
  if (!d.episode) { R.podAt = null; R.podPlay = false; }
  if (at) setTimeout(() => { const i = cueAt(at); if (i >= 0) setFocus(i, true); }, 300);
  const make = () => {
    V.player = new YT.Player('ytp', { videoId: id, host: 'https://www.youtube-nocookie.com', width: '100%', height: '100%',
      playerVars: Object.assign({ rel: 0, modestbranding: 1, playsinline: 1 }, at ? { start: at } : {}),
      events: { onReady: vApply, onStateChange: e => { V.playing = e.data === 1; R.lastActive = Date.now(); vAudioDraw(); if (e.data === 2 || e.data === 0) keepAt(); } } });
    V.timer = setInterval(syncCue, 500);
  };
  if (window.YT && window.YT.Player) make();
  else { window.onYouTubeIframeAPIReady = make; if (!document.getElementById('ytapi')) { const s = document.createElement('script'); s.id = 'ytapi'; s.src = 'https://www.youtube.com/iframe_api'; document.head.appendChild(s); } }
}
function curTime(){ try { return V.player && V.player.getCurrentTime ? V.player.getCurrentTime() : 0; } catch(e){ return 0; } }

/* ---------- how a video is watched (View, beside Clip) ----------
   Side by side: the video at the top of the text, as it always was. Theater: as wide as the page and as
   tall as the screen allows, on a dark band, scrolling away with the text (Follow along then leaves the
   page where it is and the captions carry the line). Audio: no picture, a play button and the time.
   Captions: the transcript's line over the picture, full screen too. Dim the room: the whole page around
   the video goes dark, whatever the theme, until the video is left (html[data-vdim]). Speed, picture in
   picture (Daf's own videos), full screen and a sleep timer. Kept per device (daf.vview, daf.vcaps,
   daf.vdim, daf.vrate). */
const VV = { mode: store.get('vview', 'side'), caps: store.get('vcaps', false), dim: store.get('vdim', false), rate: +store.get('vrate', 1) || 1, sleep: 0, sleepT: null, sleepAt: 0 };
const VRATES = [1, 1.25, 1.5, 1.75, 2];
const VCAP = '<div class="vcap" id="vcap" hidden></div>';
const VICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 15h18"/></svg>';
function vviewBtn(){ return '<button class="btn sm vviewb" data-vview title="View (t: theater)">' + VICON + 'View</button>'; }
function vAudioBar(){ return '<span class="vaudio"><button class="round" data-vaplay aria-label="Play">' + ICON.play + '</button><span class="tiny mute" id="vatime"></span></span>'; }
function vApply(){
  const rv = $('#main .rv'); if (!rv || !V.doc) return;
  rv.classList.toggle('vtheater', VV.mode === 'theater'); rv.classList.toggle('vaudiomode', VV.mode === 'audio');
  try { if (V.player && V.player.setPlaybackRate) V.player.setPlaybackRate(VV.rate); } catch(e){}
  const c = $('#vcap'); if (c) c.hidden = !VV.caps || !c.textContent;
  vAudioDraw(); vDim();
}
// on while this video's page is the one showing (#read/<its id>), in Side by side or Theater
function vDim(){
  const r = location.hash.slice(1).split('/'), on = !!(VV.dim && VV.mode !== 'audio' && V.doc && r[0] === 'read' && decodeURIComponent(r[1] || '') === V.doc.id && $('#main .rv .vhead'));
  if (document.documentElement.hasAttribute('data-vdim') !== on) document.documentElement.toggleAttribute('data-vdim', on);
}
window.addEventListener('hashchange', () => setTimeout(vDim, 0));
// A transcript paragraph has one time, where it starts; the sentence being said is guessed from how far
// the video is between it and the next paragraph, by length.
function vCaption(i){
  const c = $('#vcap'), d = R.doc; if (!c) return;
  const b = VV.caps && d && i >= 0 ? d.blocks[i] : null;
  let line = '';
  if (b) {
    const text = (b.x || '').replace(/\s+/g, ' ').trim(), next = d.blocks.slice(i + 1).find(x => x.t === 'cue');
    let dur = 0; try { dur = V.player.getDuration() || 0; } catch(e){}
    const end = next ? next.ts : dur || b.ts + 30, frac = Math.max(0, Math.min(1, (curTime() - b.ts) / Math.max(1, end - b.ts)));
    const parts = text.match(/[^.!?]+[.!?]+["”’']?\s*|[^.!?]+$/g) || [text], at = frac * text.length;
    let pos = 0; line = parts[parts.length - 1];
    for (const x of parts) { if (at <= pos + x.length) { line = x; break; } pos += x.length; }
    line = line.trim();
    if (line.length > 170) { const words = line.split(' '), per = Math.ceil(words.length / Math.ceil(line.length / 150)), k = Math.min(Math.floor((at - pos) / line.length * words.length / per), Math.ceil(words.length / per) - 1); line = words.slice(k * per, (k + 1) * per).join(' '); }
  }
  if (c.textContent !== line) c.textContent = line;
  c.hidden = !line;
}
function vAudioDraw(){
  const b = $('[data-vaplay]'); if (!b) return;
  b.innerHTML = V.playing ? ICON.pause : ICON.play; b.setAttribute('aria-label', V.playing ? 'Pause' : 'Play');
  const t = $('#vatime'); let dur = 0; try { dur = V.player && V.player.getDuration ? V.player.getDuration() || 0 : 0; } catch(e){}
  if (t) t.textContent = fmtT(curTime()) + (dur ? ' / ' + fmtT(dur) : '');
}
setInterval(() => { if (VV.mode === 'audio' && V.doc && $('[data-vaplay]')) vAudioDraw(); }, 1000);
function vSet(k, v){
  if (k === 'mode') { VV.mode = v; store.set('vview', v); if (v === 'theater') setTimeout(() => { const m = $('#main'); if (m) m.scrollTo({ top: 0 }); }, 0); }
  else if (k === 'caps') { VV.caps = v; store.set('vcaps', v); vCaption(V.cur); }
  else if (k === 'dim') { VV.dim = v; store.set('vdim', v); }
  else if (k === 'rate') { VV.rate = v; store.set('vrate', v); }
  else if (k === 'sleep') {
    clearTimeout(VV.sleepT); VV.sleep = v; VV.sleepAt = v ? Date.now() + v * 60000 : 0;
    if (v) VV.sleepT = setTimeout(() => { try { V.player && V.player.pauseVideo(); } catch(e){} VV.sleep = 0; toast('Paused'); }, v * 60000);
  }
  vApply();
}
function vMenu(anchor){
  const p = $('#pop'), r = anchor.getBoundingClientRect(), vid = $('#lvp');
  const seg = (k, opts, cur) => '<div class="vvseg">' + opts.map(o => '<button data-vv="' + k + '" data-v="' + o[0] + '"' + (String(o[0]) === String(cur) ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"') + '>' + o[1] + '</button>').join('') + '</div>';
  const left = VV.sleep ? Math.max(1, Math.round((VV.sleepAt - Date.now()) / 60000)) : 0;
  p.onclick = p.oninput = p.onkeydown = null;
  p.innerHTML = '<div class="menu vvmenu">' +
    '<div class="vvh">Layout</div>' + seg('mode', [['side', 'Side by side'], ['theater', 'Theater'], ['audio', 'Audio']], VV.mode) +
    '<label class="vvrow"><span>Captions</span><input type="checkbox" data-vv="caps"' + (VV.caps ? ' checked' : '') + '></label>' +
    '<label class="vvrow"><span>Dim the room</span><input type="checkbox" data-vv="dim"' + (VV.dim ? ' checked' : '') + '></label>' +
    '<div class="vvh">Speed</div>' + seg('rate', VRATES.map(x => [x, x + '×']), VV.rate) +
    '<div class="vvh">Sleep' + (left ? ' · ' + left + ' min left' : '') + '</div>' + seg('sleep', [[0, 'Off'], [15, '15'], [30, '30'], [60, '60']], VV.sleep) +
    '<hr>' + (vid && document.pictureInPictureEnabled ? '<button data-vv="pip"><span>Picture in picture</span></button>' : '') +
    '<button data-vv="full"><span>Full screen</span></button></div>';
  p.hidden = false;
  const w = p.offsetWidth || 300;
  p.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w)) + 'px';
  p.style.top = (r.bottom + 8 + (p.offsetHeight || 360) < window.innerHeight ? r.bottom + 8 : Math.max(8, r.top - (p.offsetHeight || 360) - 8)) + 'px';
}
document.addEventListener('click', e => {
  const t = e.target.closest && e.target.closest('[data-vview], #pop [data-vv], [data-vaplay]'); if (!t) return;
  e.preventDefault(); e.stopPropagation();
  if (t.dataset.vview != null) { const p = $('#pop'); if (!p.hidden && p.querySelector('.vvmenu')) { p.hidden = true; return; } vMenu(t); return; }
  if (t.dataset.vaplay != null) { try { V.playing ? V.player.pauseVideo() : V.player.playVideo(); } catch(err){} return; }
  const k = t.dataset.vv, b = $('[data-vview]');
  if (k === 'mode') vSet('mode', t.dataset.v);
  else if (k === 'rate') vSet('rate', +t.dataset.v);
  else if (k === 'sleep') vSet('sleep', +t.dataset.v);
  else if (k === 'caps') { vSet('caps', t.checked); return; }
  else if (k === 'dim') { vSet('dim', t.checked); return; }
  else if (k === 'pip') { $('#pop').hidden = true; const v = $('#lvp'); if (v) (document.pictureInPictureElement ? document.exitPictureInPicture() : v.requestPictureInPicture()).catch(err => toast(err.message)); return; }
  else if (k === 'full') { $('#pop').hidden = true; const f = $('.vframe'); if (f && f.requestFullscreen) f.requestFullscreen().catch(err => toast(err.message)); return; }
  if (b) vMenu(b);
}, true);
document.addEventListener('keydown', e => {
  if (e.key !== 't' || e.metaKey || e.ctrlKey || e.altKey || C.S.route[0] !== 'read' || !V.doc || !$('[data-vview]')) return;
  if (e.target.closest && e.target.closest('input,textarea,select,[contenteditable="true"]')) return;
  vSet('mode', VV.mode === 'theater' ? 'side' : 'theater');
});
function cueAt(t){ const d = R.doc; let best = -1; if (!d) return -1; d.blocks.forEach((b, i) => { if (b.t === 'cue' && b.ts <= t) best = i; }); return best; }
function syncCue(){
  if (C.S.route[0] !== 'read' || !R.doc || !['video', 'podcast'].includes(R.doc.kind) || (P.doc && R.doc.id !== P.doc.id)) {
    clearInterval(V.timer); P.doc = null; return; }
  if (V.playing) { R.lastActive = Date.now(); if (Date.now() - V.keptT > 10000) { V.keptT = Date.now(); keepAt(); } }
  const i = cueAt(curTime()); vCaption(i); if (i === V.cur) return;
  V.cur = i; $$('#docbody .tl.now').forEach(x => x.classList.remove('now'));
  const el = $('#docbody .tl[data-li="' + i + '"]');
  if (el) { el.classList.add('now'); if (V.follow && V.playing && VV.mode !== 'theater' && !(C.Pens && C.Pens.busy())) { const r = el.getBoundingClientRect(); const top = ($('.vhead') || { getBoundingClientRect: () => ({ bottom: 0 }) }).getBoundingClientRect().bottom; if (r.top < top + 10 || r.bottom > window.innerHeight - 60) $('#main').scrollBy({ top: r.top - top - 100, behavior: 'smooth' }); } }
}
function seek(t){ if (V.player && V.player.seekTo) { V.player.seekTo(t, true); if (!V.playing && V.player.playVideo) V.player.playVideo(); } }
async function clipVideo(sec){
  const d = R.doc, now = curTime(); if (!d) return;
  const cues = d.blocks.map((b, i) => [b, i]).filter(x => x[0].t === 'cue' && x[0].ts >= now - sec && x[0].ts <= now);
  if (!cues.length && d.episode && now > 3) { podClip(d, now, sec); return; }
  if (!cues.length) { toast(d.episode ? 'Play it first' : 'Play the video first'); return; }
  for (const [b, i] of cues) {
    const el = $('#docbody [data-i="' + i + '"]'); const txt = el ? el.textContent.replace(/^\S+\s/, b.spk ? '' : '') : b.x;
    await highlight({ b:i, s:0, e:(el ? el.textContent.length : b.x.length), text:(el ? el.textContent : b.x).trim(), t:b.ts }, false, true);
  }
  toast('Clipped ' + fmtT(cues[0][0].ts) + '–' + fmtT(now));
}

/* ---------- podcast episodes (episodes.py): Daf's player over the transcript ---------- */
// The episode plays in Daf's player (player.js), along the bottom, so it goes on while you read
// something else. Here V.player speaks the YouTube player's few words over it, so the transcript,
// Follow along, Clip and the keys work as they do for a video. Where you stop goes to AntennaPod in
// stretches (on pause, on a jump, every two minutes, when the app goes to the background), and Daf
// starts where the last play anywhere stopped.
const P = { doc: null };
const RATES = [1, 1.2, 1.4, 1.6, 1.8, 2, 0.8];
const rateLabel = r => (Math.round(r * 10) / 10) + '×';
const Pl = C.Player;
// The player knows an episode by its page, and one of Audiobookshelf's recordings (episodes.py: d.episode.abs)
// the way the Podcasts tab plays it from its row (audiobooks.js), so the page and the row are one in the player.
const epAbs = d => d.episode && d.episode.abs;
const epId = d => epAbs(d) && C.Audiobooks ? C.Audiobooks.key(epAbs(d).item, epAbs(d).episode) : 'ep:' + d.id;
function podStatusHTML(st){
  st = st || {};
  if (st.status === 'done') return '';
  if (st.status === 'queued' || st.status === 'running') return '<span class="mute tiny">Transcribing…</span>';
  if (st.status === 'failed') return '<span class="mute tiny">No transcript: ' + esc(st.error || '') + '</span> <button class="btn sm" data-pod="tr">Try again</button>';
  return '<button class="btn sm" data-pod="tr">Transcribe</button>';
}
function podHead(d){
  const e = d.episode, chs = e.chapters || [], rate = +store.get('podRate', 1) || 1;
  return '<div class="vhead phead"><div class="pplay">' + (e.image ? '<img class="pcover" alt="" src="' + esc(e.image) + '" loading="lazy">' : '') +
      '<div class="epctl"><button class="round epplay" data-pod="play" aria-label="Play">' + ICON.play + '</button>' +
      '<div class="epseekw"><input type="range" id="epseek" min="0" max="1000" step="1" value="0" aria-label="Where it is">' +
      '<div class="eptimes"><span id="epnow">0:00</span><span id="epleft">' + (e.duration ? fmtT(e.duration) : '') + '</span></div></div></div></div><div class="vctl">' +
    '<button class="btn sm" data-pod="back" title="Back 15 seconds (←)">−15</button>' +
    '<button class="btn sm" data-pod="fwd" title="Ahead 30 seconds (→)">+30</button>' +
    '<button class="btn sm" data-pod="rate" id="prate" title="Speed">' + rateLabel(rate) + '</button>' +
    '<button class="btn sm" data-vclip="30" title="Highlight the last 30 seconds (c)">Clip 30s</button>' +
    '<label class="tiny mute" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="vfollow" checked> Follow along</label>' +
    (chs.length ? '<select class="field sm" id="pchap" aria-label="Chapters"><option value="">Chapters</option>' + chs.map(c => '<option value="' + c.t + '">' + fmtT(c.t) + '  ' + esc(c.title) + '</option>').join('') + '</select>' : '') +
    (notesAt(d) > 0 ? '<button class="btn sm" data-pod="notes">Show notes</button>' : '') +
    '<span id="trstatus">' + podStatusHTML(e.transcript) + '</span><span class="spacer"></span>' +
    (e.feed || e.abs ? '<a class="tiny" href="#podcasts/' + (e.abs ? 'abs/' + encodeURIComponent(e.abs.item) : encodeURIComponent(e.feed)) + '">' + esc(e.podcast || 'The show') + '</a>' : '') + '</div></div>';
}
// Where the show notes start, after a transcript (episodes.blocks): Show notes goes there.
const notesAt = d => d.blocks.findIndex(b => b.t === 'h3' && b.x === 'Show notes');
// The episode as the player takes it: where it plays from, and what it tells the server as it goes.
function episodeItem(d){
  const e = d.episode; let seg = null;
  const item = { id: epId(d), doc: d.id, kind: 'episode', title: d.title, sub: e.podcast || d.source || '', art: e.image || '', url: e.audio,
    duration: e.duration || 0, chapters: (e.chapters || []).map(c => ({ t: c.t, title: c.title })), open: '#read/' + encodeURIComponent(d.id) };
  // A stretch played, to the server: AntennaPod picks it up as a play on its next sync.
  const post = (from, to, beacon) => {
    if (!(to > from)) return;
    const body = { doc: item.doc, started: Math.floor(from), position: Math.floor(to), total: Math.round(Pl.total()) || null };
    if (beacon && navigator.sendBeacon) navigator.sendBeacon('/api/podcasts/position', new Blob([JSON.stringify(body)], { type: 'application/json' }));
    else api('/api/podcasts/position', { method: 'POST', body: JSON.stringify(body) }).catch(() => {});
  };
  item.save = (ev, x) => {
    if (ev === 'play') { seg = x.at; R.lastActive = Date.now(); }
    else if (ev === 'seek') { if (seg != null) post(seg, x.from); seg = Pl.playing() ? x.to : null; }
    else if (ev === 'tick') { if (seg != null && x.at - seg >= 120) { post(seg, x.at); seg = x.at; } }
    else if (ev === 'hidden') { if (seg != null) { post(seg, x.at, x.beacon); seg = Pl.playing() ? x.at : null; } }
    else if (seg != null) { post(seg, x.at); seg = null; }          // pause, ended, stop
  };
  return item;
}
// The Podcasts tab plays an episode from its row (podcasts.js), as its page would.
C.Episode = { item: episodeItem, id: epId };
// Play this episode (from at), or go on with it if it's the one playing.
function playEpisode(d, at){
  if (Pl.is(epId(d))) { if (at != null) Pl.seek(at); if (!Pl.playing()) Pl.toggle(); return; }
  const x = epAbs(d);       // a recording: where you stop goes to Audiobookshelf (audiobooks.js), not AntennaPod
  if (x && C.Audiobooks) { C.Audiobooks.play(x.item, x.episode, at != null ? at : P.from || 0).then(drawEp, err => toast(err.message)); return; }
  Pl.play(episodeItem(d), { at: at != null ? at : P.from || 0 });
}
function startPod(d){
  if (!$('.epctl')) return;
  clearInterval(V.timer); V.cur = -1;
  P.doc = d;
  const mine = () => Pl.is(epId(d));
  V.player = { getCurrentTime: () => mine() ? Pl.time() : P.from || 0,
               seekTo: t => { if (mine()) Pl.seek(t); else { P.from = t; drawEp(); } },
               playVideo: () => playEpisode(d), pauseVideo: () => { if (mine()) Pl.pause(); } };
  const e = d.episode, pos = e.position, asked = R.podAt != null, play = R.podPlay;
  const at = asked ? R.podAt : pos && pos.t > 15 && (!e.duration || pos.t < e.duration - 30) ? pos.t : null;
  R.podAt = null; R.podPlay = false; P.from = at || 0;
  if (mine()) { if (asked) Pl.seek(at); }
  else if (play) playEpisode(d, at);
  else if (at != null) toast('From ' + fmtT(at) + ', where ' + (pos.from || 'AntennaPod') + ' left off');
  drawEp();
  V.timer = setInterval(() => { V.playing = mine() && Pl.playing(); if (V.playing) R.lastActive = Date.now(); syncCue(); drawEp(); }, 500);
}
// The page's own controls follow the player: its button, where it is, and how long is left.
function drawEp(){
  const d = P.doc; if (!d || !R.doc || R.doc.id !== d.id) return;
  const b = $('.epplay'), mine = Pl.is(epId(d)), on = mine && Pl.playing();
  if (b && b.getAttribute('aria-label') !== (on ? 'Pause' : 'Play')) { b.setAttribute('aria-label', on ? 'Pause' : 'Play'); b.innerHTML = on ? ICON.pause : ICON.play; }
  const T = mine ? Pl.total() : d.episode.duration || 0, t = mine ? Pl.time() : P.from || 0;
  const s = $('#epseek'); if (s && !P.seeking) s.value = Math.round(T ? t / T * 1000 : 0);
  const n = $('#epnow'), l = $('#epleft'); if (n && !P.seeking) n.textContent = fmtT(t); if (l && T) l.textContent = '−' + fmtT(Math.max(0, T - t));
  const r = $('#prate'), rate = mine ? Pl.audio.playbackRate : +store.get('podRate', 1) || 1; if (r) r.textContent = rateLabel(rate);
}
document.addEventListener('input', e => { if (e.target.id !== 'epseek' || !P.doc) return; P.seeking = true; const T = Pl.is(epId(P.doc)) ? Pl.total() : P.doc.episode.duration || 0; const n = $('#epnow'); if (n) n.textContent = fmtT(+e.target.value / 1000 * T); });
document.addEventListener('change', e => {
  if (e.target.id !== 'epseek' || !P.doc) return;
  P.seeking = false; const d = P.doc, T = Pl.is(epId(d)) ? Pl.total() : d.episode.duration || 0, t = +e.target.value / 1000 * T;
  if (Pl.is(epId(d))) Pl.seek(t); else { P.from = t; drawEp(); }
});
// Clip before there's a transcript: the server transcribes that stretch into a highlight.
async function podClip(d, now, sec){
  try {
    await api('/api/podcasts/clip', { method: 'POST', body: JSON.stringify({ doc: d.id, t: now, sec }) });
    toast('Clipping ' + fmtT(Math.max(0, now - sec)) + '–' + fmtT(now) + '…');
    const had = d.highlights.length;
    let n = 0;
    const look = async () => {
      if (!R.doc || R.doc.id !== d.id || ++n > 12) return;
      try { const x = await api('/api/docs/' + encodeURIComponent(d.id) + '?prefetch=1');
        if (x.highlights.length > had) { R.doc.highlights = x.highlights; drawPanel(); drawToc(); return; } } catch(e){}
      setTimeout(look, 15000);
    };
    setTimeout(look, 15000);
  } catch(err){ toast(err.message); }
}
document.addEventListener('click', async e => {
  const b = e.target.closest && e.target.closest('[data-pod]'); if (!b || !R.doc) return;
  const a = b.dataset.pod, d = R.doc, mine = d.episode && Pl.is(epId(d));
  if (a === 'play' && d.episode) { if (mine) Pl.toggle(); else playEpisode(d); drawEp(); }
  else if (a === 'notes') { const n = $('#docbody [data-i="' + notesAt(d) + '"]'); if (n) { if ($('#vfollow')) $('#vfollow').checked = false; V.follow = false; n.scrollIntoView({ block: 'start', behavior: 'smooth' }); } }
  else if (a === 'back') seek(Math.max(0, curTime() - 15));
  else if (a === 'fwd') seek(curTime() + 30);
  else if (a === 'rate') {
    const cur = mine ? Pl.audio.playbackRate : +store.get('podRate', 1) || 1, nx = RATES[(RATES.findIndex(r => Math.abs(r - cur) < 0.01) + 1) % RATES.length];
    if (mine) Pl.audio.playbackRate = nx; else store.set('podRate', nx);
    drawEp();
  }
  else if (a === 'tr') {
    try { const r = await api('/api/podcasts/transcribe', { method: 'POST', body: JSON.stringify({ doc: R.doc.id }) });
      const x = $('#trstatus'); if (x) x.innerHTML = podStatusHTML({ status: r.status === 'done' ? 'done' : 'queued' }); pollTranscript(R.doc.id); } catch(err){ toast(err.message); }
  }
});
document.addEventListener('change', e => { if (e.target.id === 'pchap' && e.target.value !== '') { seek(+e.target.value); e.target.value = ''; } });

/* ---------- selection and highlights ---------- */
function blockEl(n){ while (n && n.nodeType !== 1) n = n.parentNode; return n ? n.closest('#docbody [data-i]') : null; }
// A verse holds its number, its Hebrew and its English one after another in its text. A highlight keeps
// to the part it starts in (its lane): over several verses, only that language of each, never a number.
function lanes(el){
  if (!el || !el.classList || !el.classList.contains('verse')) return null;
  let a = 0; const out = {};
  for (const c of el.children) { const z = a + c.textContent.length; out[c.classList[0]] = { a, z }; a = z; }
  return out;
}
function laneAt(el, at){
  const L = lanes(el); if (!L) return null;
  for (const k of ['ven', 'vhe']) if (L[k] && at >= L[k].a && at < L[k].z) return k;
  return L.vhe && at < L.vhe.a ? (document.body.dataset.tl === 'en' && L.ven ? 'ven' : 'vhe') : 'ven';
}
const laneIn = (i, k) => { const L = lanes($('#docbody [data-i="' + i + '"]')); return L && L[k]; };
function getSel(){
  const sel = window.getSelection(); if (!sel || !sel.rangeCount || sel.isCollapsed) return null;
  const r = sel.getRangeAt(0); let el = blockEl(r.startContainer), el2 = blockEl(r.endContainer);
  if (!el) return null;
  const off = (blk, node, o) => { const pre = document.createRange(); pre.selectNodeContents(blk); pre.setEnd(node, o); return pre.toString().length; };
  let s = off(el, r.startContainer, r.startOffset), e;
  if (el2) e = off(el2, r.endContainer, r.endOffset); else { el2 = el; e = el.textContent.length; }
  let b = +el.dataset.i, be = +el2.dataset.i;
  if (be < b) return null;
  while (be > b && e === 0) {                         // a triple-click ends at the start of the next paragraph
    be--; const p = $('#docbody [data-i="' + be + '"]'); if (p) { el2 = p; e = p.textContent.length; }
  }
  const k = laneAt(el, s);
  if (k) {                                            // a verse: the selection kept to its lane
    const L1 = laneIn(b, k); if (!L1) return null;
    s = Math.max(s, L1.a);
    let L2 = laneIn(be, k);
    while (be > b && (!L2 || e <= L2.a)) { be--; L2 = laneIn(be, k); if (L2) e = L2.z; el2 = $('#docbody [data-i="' + be + '"]'); }
    if (L2) e = Math.max(L2.a, Math.min(e, L2.z));
    if (be === b && e <= s) return null;
  }
  const t1 = el.textContent, t2 = el2.textContent;
  // Whole words only, as in Readwise. A verse's number, Hebrew and English run together in its text,
  // so a word never grows across from one into the next (the last Hebrew word onto the first English one).
  const cuts = x => x.classList.contains('verse') ? [...x.children].reduce((a, c) => a.concat((a[a.length - 1] || 0) + c.textContent.length), []) : [];
  const c1 = cuts(el), c2 = cuts(el2);
  while (s > 0 && !c1.includes(s) && H.isWord(t1[s - 1]) && H.isWord(t1[s])) s--;
  while (s < t1.length && /\s/.test(t1[s])) s++;
  while (e < t2.length && !c2.includes(e) && H.isWord(t2[e - 1]) && H.isWord(t2[e])) e++;
  while (e > 0 && /\s/.test(t2[e - 1])) e--;
  const text = spanText(b, s, be, e);
  if (text.replace(/\s/g, '').length < 2) return null;
  return { b, s, e, be: be !== b ? be : undefined, text, rect: r.getBoundingClientRect() };
}
function spanText(b, s, be, e){
  if (be == null || be === b) { const el = $('#docbody [data-i="' + b + '"]'); return el ? el.textContent.slice(s, e).trim() : ''; }
  const out = [], k = laneAt($('#docbody [data-i="' + b + '"]'), s);
  for (let i = b; i <= be; i++) {
    const el = $('#docbody [data-i="' + i + '"]'); if (!el) continue;
    const t = el.textContent, L = k && laneIn(i, k);
    if (k && !L) continue;
    out.push((L ? t.slice(i === b ? s : L.a, i === be ? e : L.z) : i === b ? t.slice(s) : i === be ? t.slice(0, e) : t).trim());
  }
  return out.filter(Boolean).join('\n\n');
}
function stopSel(){ H.hide(); }
// The first highlight on a Feed item saves it to the Library (the server did it): the view follows
// it to its Library copy without a reload.
function movedToLibrary(d, id){
  const old = d.id; d.id = id; d.where_ = 'library'; d.status = 'inbox';
  if (R.tts.doc === old) R.tts.doc = id;
  if (C.S.route[0] === 'read' && decodeURIComponent(C.S.route[1] || '') === old) {
    history.replaceState(null, '', '#read/' + encodeURIComponent(id)); C.S.route = (location.hash || '').slice(1).split('/');
  }
  drawReaderTop(); refreshCounts();
  toast('Saved to your Library');
}
async function highlight(info, withNote, quiet){
  const d = R.doc; if (!d || !info) return;
  window.getSelection().removeAllRanges(); H.hide();
  const blk = d.blocks[info.b]; if (info.t == null && blk && blk.ts != null) info.t = blk.ts;
  // Overlapping highlights merge into one, as in Readwise; their notes and tags come along.
  const cmp = (b1, o1, b2, o2) => (b1 - b2) || (o1 - o2);
  let b = info.b, s = info.s, be = info.be != null ? info.be : info.b, e = info.e;
  const merged = d.highlights.filter(h => {
    const p = h.pos; if (!p || p.b == null) return false;
    const hb2 = p.be != null ? p.be : p.b;
    return cmp(b, s, hb2, p.e) < 0 && cmp(p.b, p.s, be, e) < 0;
  });
  for (const h of merged) {
    const p = h.pos, hb2 = p.be != null ? p.be : p.b;
    if (cmp(p.b, p.s, b, s) < 0) { b = p.b; s = p.s; }
    if (cmp(hb2, p.e, be, e) > 0) { be = hb2; e = p.e; }
  }
  if (merged.length === 1) {
    const p = merged[0].pos;
    if (p.b === b && p.s === s && (p.be != null ? p.be : p.b) === be && p.e === e) { if (!quiet) showHlBar(merged[0]); return merged[0]; }   // inside one already
  }
  const text = merged.length ? spanText(b, s, be, e) : info.text;
  try {
    const color = merged.find(m => m.color)?.color || info.color || H.color();
    const r = await api('/api/docs/' + encodeURIComponent(d.id) + '/highlights', { method:'POST', body:JSON.stringify({ b, s, e, be: be !== b ? be : null, text, t:info.t, color, replaces: merged.map(m => m.id) }) });
    merged.forEach(m => unmark(m.id));
    const notes = merged.map(m => m.user_note).filter(Boolean);
    const h = { id:r.id, text, pos:{ b, s, e, ...(be !== b ? { be } : {}) }, user_note: notes.join('\n\n') || null, color, source:'daf', tags:[...new Set(merged.flatMap(m => m.tags || []))], fav: merged.some(m => m.fav), created: Date.now() / 1000 };
    d.highlights = d.highlights.filter(x => !merged.includes(x) && x.id !== h.id).concat(h);
    markHl(h);
    if (!d.vault_path) d.vault_path = 'Reference/clippings/…';
    drawToc();
    if (r.saved_as) movedToLibrary(d, r.saved_as);
    else if (r.save_error) toast('Not saved to the Library: ' + r.save_error);
    if (C.Sketch) C.Sketch.hlChanged(h.id);          // its card, on the Notebook's page
    if (withNote) openNoteA(h);
    else { drawPanel(); if (!quiet) showHlBar(h); }
    return h;
  } catch(err){ toast(err.message); }
}
function showHlBar(h){
  const ms = $$('mark.hl[data-h="' + CSS.escape(h.id) + '"], figure.hlimg[data-h="' + CSS.escape(h.id) + '"]'); if (!ms.length) return;
  const a = ms[0].getBoundingClientRect(), z = ms[ms.length - 1].getBoundingClientRect();
  const rect = { left: Math.min(a.left, z.left), right: Math.max(a.right, z.right), top: a.top, bottom: z.bottom }; rect.width = rect.right - rect.left;
  H.show(H.hlBar(h, { kindle: h.source === 'kindle' }), rect, { h });   // one from the Kindle is removed there
}
// A note on a highlight: its row in the Notebook's list, typing in its note.
function openNoteA(h){ H.hide(); if (C.Sketch) C.Sketch.reveal({ hl: h.id, note: true }); }
function showHl(id){
  const ms = $$('mark.hl[data-h="' + CSS.escape(id) + '"], figure.hlimg[data-h="' + CSS.escape(id) + '"]');
  const hl = R.doc && R.doc.highlights.find(x => x.id === id);
  if (!ms.length && hl && hl.pos && hl.pos.t != null && V.player) { seek(hl.pos.t); return; }   // a clip made before the transcript
  if (!ms.length) { toast('That highlight isn’t in this text any more'); return; }
  ms[0].scrollIntoView({ block:'center', behavior:'smooth' });
  ms.forEach(m => m.classList.add('flash')); setTimeout(() => ms.forEach(m => m.classList.remove('flash')), 1800);
}
// quiet: no Undo toast (the pen's eraser has its own Undo); either way it answers with the way back.
async function removeHl(id, quiet){
  const d = R.doc; if (!d) return null;
  const h = d.highlights.find(x => x.id === id);
  try { await api('/api/highlights/' + encodeURIComponent(id), { method:'DELETE' }); } catch(e){ toast(e.message); return null; }
  d.highlights = d.highlights.filter(x => x.id !== id);
  unmark(id); H.hide(); drawPanel(); drawToc();
  if (!h) return null;
  const back = async () => {
    await api('/api/highlights/' + encodeURIComponent(id) + '/restore', { method:'POST' });
    if (R.doc !== d) return;
    d.highlights.push(h); if (H.picture(h.text)) markImg(h); else markHl(h); drawPanel(); drawToc();
  };
  if (!quiet) H.undo('Highlight deleted', back);
  return back;
}
// What the highlight toolbar does in the reading view.
const ACT = {
  hl: ctx => ctx.img != null ? highlightImg(ctx.img) : highlight(ctx.info),
  note: ctx => ctx.h ? openNoteA(ctx.h) : ctx.img != null ? highlightImg(ctx.img, true) : highlight(ctx.info, true),
  define: ctx => { H.hide(); const el = $('#docbody [data-i="' + ctx.info.b + '"]'); C.lookup && C.lookup(ctx.info, el ? el.textContent : '', false); },
  translate: ctx => { H.hide(); const el = $('#docbody [data-i="' + ctx.info.b + '"]'); C.lookup && C.lookup(ctx.info, el ? el.textContent : '', true); },
  ask: ctx => { H.hide(); window.getSelection().removeAllRanges(); ask('What does this passage mean here?', ctx.h ? ctx.h.text : ctx.text); },
  rm: ctx => removeHl(ctx.h.id),
  notebook: ctx => { H.hide(); if (C.Sketch) C.Sketch.reveal({ hl: ctx.h.id }); },
  changed: h => {
    $$('mark.hl[data-h="' + CSS.escape(h.id) + '"], figure.hlimg[data-h="' + CSS.escape(h.id) + '"]').forEach(m => { m.dataset.color = h.color || 'yellow'; m.classList.toggle('has-note', !!(h.user_note || '').trim()); });
    if (C.Sketch) C.Sketch.hlChanged();
  },
  deselect: () => window.getSelection().removeAllRanges(),
  meta: () => ({ title: R.doc && R.doc.title, author: R.doc && (R.doc.author || R.doc.source) }),
};
window.addEventListener('daf-hl-changed', e => { if (C.S.route[0] === 'read' && R.doc) { const h = R.doc.highlights.find(x => x.id === e.detail.id); if (h) { Object.assign(h, e.detail); ACT.changed(h); } } });

/* ---------- read aloud (Kokoro on the server) ---------- */
function ttsBlocks(){ const d = R.doc; return d ? d.blocks.map((b, i) => [b, i]).filter(x => x[0].t !== 'img' && x[0].t !== 'pg' && (x[0].x || '').trim()).map(x => x[1]) : []; }
function startTTS(){
  const d = R.doc; if (!d) return;
  const T = R.tts;
  if (!T.audio) { T.audio = new Audio(); T.audio.addEventListener('ended', () => { if (T.playing) nextTTS(1); }); T.audio.addEventListener('error', () => { if (T.playing) { toast('Kokoro didn’t answer for that paragraph; skipping'); nextTTS(1); } }); }
  T.on = true; T.doc = d.id; T.title = d.title; T.art = d.thumb || ''; T.blocks = ttsBlocks(); T.i = Math.max(0, T.blocks.indexOf(R.focus)); T.playing = true;
  if (!C.Voices.cur) C.Voices.load().then(() => { if (T.on) drawPlayer(); });
  playTTS();
}
// The paragraph's speech in the chosen voice (the voice is in the address, so a cached one in another voice isn't used).
const ttsUrl = b => '/api/tts?doc=' + encodeURIComponent(R.tts.doc) + '&b=' + b + (C.Voices.cur ? '&voice=' + encodeURIComponent(C.Voices.cur) : '');
// Another voice chosen while it reads: the paragraph starts again in it.
window.addEventListener('daf-voice', () => { const T = R.tts; if (!T.on) return; if (T.playing) playTTS(); else { if (T.audio) T.audio.removeAttribute('src'); drawPlayer(); } });
function playTTS(){
  const T = R.tts; const b = T.blocks[T.i]; if (b == null) { T.playing = false; drawPlayer(); return; }
  T.audio.src = ttsUrl(b); T.audio.playbackRate = T.rate || 1;
  T.audio.play().catch(() => {});
  if (T.unfollow) T.unfollow();
  const sp = $('#docbody [data-i="' + b + '"]'); T.unfollow = sp && R.doc && R.doc.id === T.doc ? H.follow(T.audio, sp, { scroll: true }) : null;
  const nb = T.blocks[T.i + 1]; if (nb != null) fetch(ttsUrl(nb), { credentials:'same-origin' }).catch(() => {});
  markSpeaking(); drawPlayer(); if (R.doc && R.doc.id === T.doc) drawReaderTop();
}
function nextTTS(dir){ const T = R.tts; T.i = Math.max(0, Math.min(T.blocks.length, T.i + dir)); if (T.i >= T.blocks.length) { T.playing = false; drawPlayer(); markSpeaking(); return; } playTTS(); }
function pauseTTS(){ const T = R.tts; T.playing = false; if (T.audio) T.audio.pause(); drawPlayer(); markSpeaking(); if (R.doc) drawReaderTop(); }
function resumeTTS(){ const T = R.tts; T.playing = true; if (T.audio && T.audio.src) T.audio.play().catch(() => {}); else playTTS(); drawPlayer(); if (R.doc) drawReaderTop(); }
function stopTTS(){ const T = R.tts; if (!T.on) return; T.on = false; T.playing = false; if (T.unfollow) { T.unfollow(); T.unfollow = null; } if (T.audio) { T.audio.pause(); T.audio.removeAttribute('src'); } drawPlayer(); markSpeaking(); }
function markSpeaking(){
  $$('#docbody .speaking').forEach(el => el.classList.remove('speaking'));
  const T = R.tts; if (!T.on || !R.doc || R.doc.id !== T.doc) return;
  const el = $('#docbody [data-i="' + T.blocks[T.i] + '"]');
  if (el) { el.classList.add('speaking'); if (T.playing) { const r = el.getBoundingClientRect(); if (r.top < 80 || r.bottom > window.innerHeight - 100) el.scrollIntoView({ block:'center', behavior:'smooth' }); } }
}
// Read-aloud shows in Daf's player (player.js), whose buttons call these; it reads on wherever you go.
function drawPlayer(){
  const T = R.tts, id = 'tts:' + T.doc;
  if (!T.on) { C.Player.clear(id); return; }
  C.Player.drive({ id, title: shortTitle(T.title), sub: 'Read aloud by Kokoro', art: T.art || '', open: '#read/' + encodeURIComponent(T.doc),
    playing: T.playing, at: T.i, of: T.blocks.length, rate: T.rate || 1, voice: C.Voices.cur ? C.Voices.name(C.Voices.cur) : 'Voice',
    act: { play: () => T.playing ? pauseTTS() : resumeTTS(), next: () => nextTTS(1), prev: () => nextTTS(-1), close: stopTTS,
           voice: b => C.Voices.menu(b), rate: () => { T.rate = (T.rate || 1) >= 2 ? 1 : (T.rate || 1) + 0.25; if (T.audio) T.audio.playbackRate = T.rate; drawPlayer(); } } });
}

/* ---------- reading time ---------- */
// Beats made offline wait in localStorage and go with their own time when the network is back.
// They go through app.js's outbox now, with the others (each with its own id, so none counts twice).
function sendBeat(b){ api('/api/read/beat', { method:'POST', body:JSON.stringify(b) }).catch(() => {}); }
// Beats kept by the older queue (daf.beatq) join the outbox once.
(() => { const q = store.get('beatq', []); if (q.length && C.outbox) { q.forEach(b => C.outbox.add('/api/read/beat', { method: 'POST', body: JSON.stringify(b) })); store.set('beatq', []); } })();
// Keep the Library's Inbox and Later readable offline: fetch their text quietly, a few at a time.
const prefetched = new Set();
function prefetchDocs(items){
  if (!navigator.onLine || !('serviceWorker' in navigator)) return;
  const todo = items.filter(d => (d.kind === 'article' || d.kind === 'tweet') && !prefetched.has(d.id)).slice(0, 30);
  let i = 0;
  const next = () => { const d = todo[i++]; if (!d) return; prefetched.add(d.id);
    fetch('/api/docs/' + encodeURIComponent(d.id) + '?prefetch=1', { credentials:'same-origin' }).catch(() => {}).finally(() => setTimeout(next, 400)); };
  setTimeout(next, 1500);
}
setInterval(() => {
  const T = R.tts, viewing = C.S.route[0] === 'read' && R.doc && !document.hidden && (Date.now() - R.lastActive < 90000 || (R.doc.kind === 'video' && V.playing)) && (!C.Split || C.Split.mine());
  // a lecture playing on in the player with the screen off counts too; a hidden page's timer comes
  // as seldom as once a minute then, so it counts the time since its last beat
  const P = C.Player, lec = P && P.cur && P.cur.lecture && P.playing() ? P.cur.lecture : null;
  const id = T.on && T.playing ? T.doc : viewing ? R.doc.id : lec, now = Date.now();
  const secs = id && id === lec && R.lecBeat ? Math.min(90, Math.max(15, Math.round((now - R.lecBeat) / 1000))) : 15;
  R.lecBeat = id && id === lec ? now : 0;
  if (id) sendBeat({ doc_id:id, seconds:secs, at:Math.floor(now / 1000) });
  const c = $('#counting'); if (c) c.classList.toggle('off', !id);
}, 15000);
['mousemove', 'keydown', 'touchstart', 'wheel'].forEach(ev => document.addEventListener(ev, () => { R.lastActive = Date.now(); }, { passive:true }));

/* ---------- Aa ---------- */
// The Aa menu, shared by articles and books (opts.book adds the book-only rows).
const TYPEFACES = [['serif', 'Source Serif', "'Source Serif 4'"], ['literata', 'Literata', "'Literata'"], ['frank', 'Frank Ruhl Libre', "'Frank Ruhl Libre'"],
  ['atkinson', 'Atkinson Hyperlegible', "'Atkinson Hyperlegible'"], ['sans', 'Figtree', "'Figtree'"]];
// A book can keep its own settings (BookOrbit does this): typeface, size, spacing, width, layout,
// justification. The theme, the page turn and bold word starts stay the app's.
const ownKey = () => { const id = R.aaBook && C.curBook && C.curBook(); return id ? 'bookType.' + id : null; };
C.typeFor = id => { const g = store.get('type', {}), o = id ? store.get('bookType.' + id, null) : null; return o ? Object.assign({}, g, o, { theme: g.theme, turn: g.turn, bionic: g.bionic }) : g; };
// Themes & Settings (the Aa button, for articles and books): the text's size, Pages or Scroll for a book,
// six looks to tap (three for the day, three for the night, from Daf's themes), when light and dark
// apply, and below them the typeface, the finer settings and, for a book, its status bar. A popover
// under the button; a sheet from the bottom on a phone.
const LOOKS = [['daf', 'light', 'Daf'], ['paper', 'light', 'Paper'], ['eink', 'light', 'E-ink'], ['paper', 'dark', 'Dusk'], ['eink', 'dark', 'Night'], ['oled', 'dark', 'Black']];
// How a book's page turns in Pages (pageturn.js): this device's, for every book.
const TURNS = [['none', 'None'], ['slide', 'Slide'], ['curl', 'Curl']];
function openAa(anchor, opts){
  const rv = $('#main .rv'); if (rv) rv.classList.remove('chromehide');
  opts = opts || (C.S.route[0] === 'ebook' ? { book: true } : {});
  R.aaBook = !!opts.book;
  if (opts.open) R.aaOpen = opts.open;          // one section open from the start (the book's status bar: book.js)
  const own = ownKey() && store.get(ownKey(), null);
  const p = $('#pop'), r = anchor.getBoundingClientRect(), t = own ? C.typeFor(C.curBook()) : store.get('type', {});
  const seg = (k, list, cur) => '<div class="seg">' + list.map(o => '<button class="' + ((cur || list[0][0]) === o[0] ? 'on' : '') + '" data-type="' + k + '" data-v="' + o[0] + '">' + o[1] + '</button>').join('') + '</div>';
  const step = (k, label, val, d, fmt) => '<div class="stepper"><span>' + label + '</span><div><button class="btn sm" data-type="' + k + '" data-v="-' + d + '" aria-label="Less">−</button><span class="num">' + fmt(val) + '</span><button class="btn sm" data-type="' + k + '" data-v="' + d + '" aria-label="More">+</button></div></div>';
  const faces = (C.Themes ? C.Themes.faces() : TYPEFACES).concat(opts.book ? [['book', 'The book’s own', 'inherit', 'This book']] : []);
  const cur = t.font || 'serif', curFace = faces.find(f => f[0] === cur) || faces[0];
  let lastGroup = null;
  const faceBtn = f => (f[3] && f[3] !== lastGroup ? '<span class="facegrp">' + esc(lastGroup = f[3]) + '</span>' : '') +
    '<button class="face' + (cur === f[0] ? ' on' : '') + '" data-type="font" data-v="' + esc(f[0]) + '" style="font-family:' + f[2].replace(/"/g, '') + ',serif">' + esc(f[1]) + '<i></i></button>';
  const TH = C.Themes, th = TH ? TH.get() : { mode: 'system' }, dark = TH ? TH.isDark() : false;
  const turn = TURNS.find(x => x[0] === store.get('type', {}).turn) || TURNS[0];
  const look = l => { const fam = TH && TH.FAMILIES.find(f => f.id === l[0]); const c = fam ? fam[l[1]] : { bg: '#fff', fg: '#222' };
    const on = l[1] === 'dark' ? dark && th.dark === l[0] : !dark && th.light === l[0];
    return '<button class="look' + (on ? ' on' : '') + '" data-type="look" data-v="' + l[0] + ':' + l[1] + '" style="background:' + c.bg + ';color:' + (c.read || c.fg) + '" aria-pressed="' + on + '"><b>Aa</b><span>' + l[2] + '</span></button>'; };
  p.innerHTML = '<div class="aahead"><b>Themes &amp; Settings</b><button class="ib" data-aaclose aria-label="Close">' + ICON.close + '</button></div>' +
    '<div class="aarow"><div class="seg aasize"><button data-type="size" data-v="-2" aria-label="Smaller text">A</button><button data-type="size" data-v="2" aria-label="Larger text">A</button></div>' +
      (opts.book ? seg('flow', [['paginated', 'Pages'], ['scrolled', 'Scroll']], t.flow || 'paginated') : '') + '</div>' +
    '<div class="looks">' + LOOKS.map(look).join('') + '</div>' +
    seg('thmode', [['system', 'Auto'], ['light', 'Light'], ['dark', 'Dark']], th.mode) +
    '<details class="aamore2"' + (R.aaOpen === 'font' ? ' open' : '') + ' data-aasec="font"><summary><span>Font</span><span class="aaval" style="font-family:' + curFace[2].replace(/"/g, '') + ',serif">' + esc(curFace[1]) + '</span></summary><div class="faces">' + faces.map(faceBtn).join('') + '</div></details>' +
    '<label class="aaline aabio"><input type="checkbox" data-type="bionic"' + (store.get('type', {}).bionic ? ' checked' : '') + '> Bold word starts</label>' +
    (opts.book ? '' : '<label class="aaline aabio"><input type="checkbox" data-type="codeshape"' + (store.get('type', {}).codeshape ? ' checked' : '') + '> Code shape</label>') +
    (opts.book && (t.flow || 'paginated') === 'paginated' ? '<details class="aamore2"' + (R.aaOpen === 'turn' ? ' open' : '') + ' data-aasec="turn"><summary><span>Page turn</span><span class="aaval">' + turn[1] + '</span></summary>' +
      seg('turn', TURNS, turn[0]) + '</details>' : '') +
    '<details class="aamore2"' + (R.aaOpen === 'fine' ? ' open' : '') + ' data-aasec="fine"><summary><span>Spacing, margins, justify</span></summary>' +
      step('size', 'Font size', t.size || 20, 1, v => v + 'px') +
      step('spacing', 'Line spacing', t.spacing || 1.6, 1, v => v.toFixed(1)) +
      step('measure', 'Line width', t.measure || 38, 3, v => v <= 32 ? 'Narrow' : v >= 44 ? 'Wide' : 'Medium') +
      (opts.book ? '<label class="aaline"><input type="checkbox" data-type="justify"' + (t.justify ? ' checked' : '') + '> Justify the text</label>' +
        '<label class="aaline"><input type="checkbox" data-type="own"' + (own ? ' checked' : '') + '> Just for this book</label>' : '') + '</details>' +
    (opts.book && C.StatusBar ? C.StatusBar.aa(R.aaOpen === 'bar') : '') +
    (opts.book && C.BookAlong ? C.BookAlong.aa() : '') +
    '<a class="aamore" href="#prefs/appearance">All themes</a>';
  p.classList.add('aapop');
  p.hidden = false;
  if (matchMedia('(max-width:700px)').matches) { p.style.left = ''; p.style.top = ''; p.classList.add('aasheet'); }
  else {           // under the button, or over it when it's low on the screen (the book's status bar)
    p.classList.remove('aasheet'); p.style.left = Math.max(8, Math.min(window.innerWidth - 330, r.left)) + 'px';
    p.style.top = (r.bottom + 8 + p.offsetHeight > window.innerHeight - 8 ? Math.max(8, r.top - p.offsetHeight - 8) : r.bottom + 8) + 'px';
  }
}
// (which of its two sections was open, so a tap inside one keeps it open as the panel redraws)
document.addEventListener('toggle', e => { const d = e.target; if (d.dataset && d.dataset.aasec) R.aaOpen = d.open ? d.dataset.aasec : (R.aaOpen === d.dataset.aasec ? null : R.aaOpen); }, true);
document.addEventListener('click', e => { if (e.target.closest('[data-aaclose]')) { $('#pop').hidden = true; } });
// The pop is everyone's: an Aa look stays only while it's the Aa panel.
new MutationObserver(() => { const p = $('#pop'); if (p.hidden) p.classList.remove('aapop', 'aasheet'); }).observe(document.getElementById('pop'), { attributes: true, attributeFilter: ['hidden'] });

/* ---------- ⌘K ---------- */
let palItems = [], palIdx = 0, palT = null;
function openPalette(){
  const p = $('#palette'); $('#scrim').hidden = false; p.hidden = false;
  p.innerHTML = '<input id="palq" placeholder="Search" aria-label="Search" autocomplete="off"><div class="pres" id="pres"></div>';
  $('#palq').focus(); palResults('');
}
async function palResults(q){
  const cmds = [['Today', '#today'], ['Daily review', '#review'], ['All feeds', '#feed'], ['Articles', '#library/article'], ['Videos', '#library/video'], ['Books', '#books'], ['Highlights', '#highlights'], ['Preferences', '#prefs'],
    ['Stats', '#stats'], ['Podcasts', '#podcasts'], ['Manga', '#manga'], ['Torah', '#torah'], ['Recovery', '#recovery'], ['Shortlist', '#library/' + KIND_STAR], ['Paper pages', '#paper'], ['Sources', '#sources'], ['The sidebar', '#prefs/sidebar'],
    ['Import from another app', '#prefs/import'], ['Keyboard shortcuts', '#prefs/keys'], ['AI settings', '#prefs/ai'], ['Morning email', '#prefs/digest'], ['Library tags', '#prefs/tags'], ['Tips', '#prefs/tips']]
    .filter(c => !q || c[0].toLowerCase().includes(q.toLowerCase()));
  palItems = cmds.map(c => ({ label:c[0], sub:'Go to', go:c[1] }));
  [['Send feedback', () => C.Feedback && C.Feedback.open()], ['What’s new', () => C.Tips && C.Tips.news()], ['Undo', undoLast], ['Add a link, a book or a PDF', () => openAdd()]]
    .filter(c => !q || c[0].toLowerCase().includes(q.toLowerCase()) || (c[0] === 'Send feedback' && /bug|idea|report|problem/i.test(q)))
    .forEach(c => palItems.push({ label:c[0], sub:'Do', run:c[1] }));
  if (q.trim().length >= 2) {
    try {
      const r = await api('/api/search?q=' + encodeURIComponent(q));
      if (($('#palq') || {}).value !== q) return;
      r.docs.forEach(d => palItems.push({ label:d.title, sub:(d.where_ === 'feed' ? 'Feed' : 'Library') + ' · ' + (d.source || ''), go:'#read/' + encodeURIComponent(d.id), rtl:rtl(d.title) }));
      (r.text || []).forEach(d => palItems.push({ label:d.title, snip:d.snip, sub:'In the text · ' + (d.where_ === 'feed' ? 'Feed' : 'Library') + (d.source ? ' · ' + d.source : ''), go:'#read/' + encodeURIComponent(d.id) + '/q:' + encodeURIComponent(q.trim()), rtl:rtl(d.title) }));
      r.books.forEach(b => palItems.push({ label:b.title, sub:'Book · ' + (b.author || ''), go:'#book/' + encodeURIComponent(b.id) }));
      r.highlights.forEach(h => palItems.push({ label:H.picture(h.text) ? 'A picture' + (H.picture(h.text).alt ? ': ' + H.picture(h.text).alt : '') : h.text, sub:'Highlight · ' + shortTitle(h.title || ''), go:(h.book_id || '').startsWith('cal:') ? '#book/' + encodeURIComponent(h.book_id) : '#read/' + encodeURIComponent(h.book_id), serif:true, rtl:rtl(h.text) }));
      (r.vault || []).forEach(v => palItems.push({ label:v.title, sub:'Vault · ' + (v.folder || '/') + (v.snippet ? ' · ' + v.snippet : ''), href:v.open, rtl:rtl(v.title) }));
    } catch(e){}
  }
  palIdx = 0;
  const pres = $('#pres'); if (!pres) return;
  pres.innerHTML = palItems.length ? palItems.map((x, i) => '<button class="pi' + (i === 0 ? ' on' : '') + '" data-pi="' + i + '">' + (x.snip ? '<span class="pcol">' : '') + '<span class="pl"' + (x.rtl ? ' dir="rtl"' : '') + (x.serif ? ' style="font-family:var(--serif)"' : '') + '>' + esc(x.label) + '</span>' +
    (x.snip ? '<span class="psnip">' + esc(x.snip).replace(/\u0002/g, '<mark>').replace(/\u0003/g, '</mark>') + '</span></span>' : '') + '<span class="s">' + esc(x.sub) + '</span></button>').join('') : '<div class="empty" style="margin:20px auto"><b>Nothing matches</b></div>';
}
function closePalette(){ $('#palette').hidden = true; if ($('#modal').hidden) $('#scrim').hidden = true; }
function palGo(i){ const x = palItems[i]; closePalette(); if (!x) return; if (x.run) { x.run(); return; } if (x.href) { location.href = x.href; return; } location.hash = x.go.slice(1); }

/* ---------- views ---------- */
C.sendBeat = sendBeat; C.openAa = openAa;
C.Reader = { getSel, highlight, removeHl, moved: movedToLibrary,   // for the pen (ink.js)
  remark: h => { unmark(h.id); markHl(h); drawPanel(); } };
C.views.feed = args => { R.doc = null; R.view = null; R.tag = null; return listView('feed', args[0] ? decodeURIComponent(args[0]) : null); };   // a Library tag doesn't follow into the Feed
C.views.library = args => { R.doc = null; R.view = null; R.tag = null; return args[0] ? listView('library', args[0]) : homeView(); };
// A saved view: a list with its tab, tag and order, kept in settings so every device has it.
C.views.view = async args => {
  R.doc = null;
  if (!R.views) await loadViews();
  const v = (R.views || []).find(x => x.id === decodeURIComponent(args[0] || ''));
  if (!v) { location.hash = 'library'; return; }
  R.view = Object.assign({}, v, { filter: Object.assign({}, v.filter || {}) }); R.viewDirty = false; R.tag = v.tag || null;
  if (v.tab) R.tabs[v.where === 'feed' ? 'feed' : 'library'] = v.tab;
  return listView(v.where, v.arg || null);
};
async function loadViews(){ try { R.views = (await api('/api/views')).views; } catch(e){ R.views = []; } C.renderSide(); }
async function saveViews(list){ R.views = (await api('/api/views', { method:'PUT', body:JSON.stringify({ views:list }) })).views; C.renderSide(); }
loadViews();

/* ---------- the Library home: shelves of cards ---------- */
const SHELVES = [['continue', 'Continue reading'], ['recent', 'Recently added'],
  ['quick', 'Quick reads'], ['long', 'Long reads'], ['highlighted', 'Recently highlighted'], ['feed', 'New in the Feed']];
function ringSVG(p){ const r = 7, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, (p || 0) / 100)); return '<svg class="mring" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="' + r + '" fill="none" stroke="var(--active)" stroke-width="2.5"/><circle cx="9" cy="9" r="' + r + '" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-dasharray="' + (c * f).toFixed(1) + ' ' + c.toFixed(1) + '" transform="rotate(-90 9 9)" stroke-linecap="round"/></svg>'; }
function homeCard(c){
  const t = c.kind === 'tweet' ? tweetParts(c) : { title: c.title };
  const img = c.type === 'book' ? (c.has_cover ? '<img src="/api/cover/' + encodeURIComponent(c.id) + '" alt="" loading="lazy">' : '<span class="htile" style="background:hsl(' + hue(c.title) + ' 32% 42%)">' + esc(shortTitle(c.title)) + '</span>')
    : c.thumb ? '<img src="' + esc(c.thumb) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), { className: \'htile\', textContent: this.alt }))">'
    : '<span class="htile" style="background:hsl(' + hue(c.source || c.title) + ' 28% 45%)">' + esc((c.source || '').slice(0, 24)) + '</span>';
  const kind = c.type === 'book' ? 'Book' : (KIND[c.kind] || 'Article').replace(/s$/, '');
  return '<a class="hcard' + (c.type === 'book' ? ' book' : '') + '" href="' + esc(c.href) + '"><span class="himg">' + img + '</span>' +
    '<span class="hk">' + esc(c.type === 'book' ? 'Book' : (c.source || kind)) + '</span><b' + dirAttr(t.title) + '>' + esc(c.type === 'book' ? shortTitle(t.title) : t.title) + '</b>' +
    '<span class="hm"><span class="mute">' + esc(c.author || '') + '</span><span class="spacer"></span>' + (c.highlights ? '<span class="mute">' + c.highlights + ' hl</span> ' : '') +
    (c.progress ? ringSVG(c.progress) : '') + '<span class="mute">' + (c.mins ? c.mins + ' min' : c.progress ? Math.round(c.progress) + '%' : '') + '</span></span></a>';
}
async function homeView(){
  $('#main').innerHTML = '<div class="top"><h1>Home</h1><span class="spacer"></span>' + C.Find.html('home', 'Search the Library', homeFind, 300) + '<button class="btn sm" data-home="config">Configure</button></div><div class="page home" id="homepage"><span class="mute">Loading…</span></div>';
  R.home = await C.swr('/api/home');
  if (C.Find.q('home')) return homeFind(C.Find.q('home'));
  drawHome();
}
function drawHome(){
  const h = R.home, box = $('#homepage'); if (!h || !box) return;
  const hidden = store.get('homeHidden', []);
  const html = SHELVES.filter(s => !hidden.includes(s[0]) && (h[s[0]] || []).length).map(s =>
    '<section class="shelf"><div class="shelfh"><h2>' + s[1] + '</h2></div><div class="shelfrow">' + h[s[0]].map(homeCard).join('') + '</div></section>').join('');
  box.innerHTML = html || '<p class="mute">Nothing here yet</p>';
}
// Home's search: the whole Library, every kind and every tab, under a heading for each tab. Its rows
// only open; what's done to one is done in its list.
async function homeFind(q){
  if (!q) { drawHome(); return; }
  const r = await api('/api/docs?where=library&tab=any&every=1&limit=200&q=' + encodeURIComponent(q));
  const box = $('#homepage'); if (!box || C.Find.q('home') !== q) return;
  R.multi.clear(); R.selecting = false;
  const by = { inbox: [], later: [], archive: [] };
  r.items.forEach(d => (by[d.status] || by.inbox).push(d));
  box.innerHTML = r.items.length ? '<div class="lrows homefind">' + [['inbox', 'Inbox'], ['later', 'Later'], ['archive', 'Archive']].filter(x => by[x[0]].length)
    .map(x => '<div class="findh">' + x[1] + ' · ' + by[x[0]].length + '</div>' + by[x[0]].map(rowHTML).join('')).join('') + '</div>' : C.Find.none();
  $('#main').scrollTop = 0;
}
function homeConfig(anchor){
  const hidden = store.get('homeHidden', []), p = $('#pop'), r = anchor.getBoundingClientRect();
  p.innerHTML = '<span class="lbl">Show on Home</span>' + SHELVES.map(s => '<label class="aaline"><input type="checkbox" data-shelf="' + s[0] + '"' + (hidden.includes(s[0]) ? '' : ' checked') + '> ' + s[1] + '</label>').join('');
  p.hidden = false; p.style.left = Math.max(8, Math.min(window.innerWidth - 300, r.right - 280)) + 'px'; p.style.top = (r.bottom + 8) + 'px';
}
document.addEventListener('click', e => {
  const hc = e.target.closest('[data-home]'); if (hc) { homeConfig(hc); return; }
  const sh = e.target.closest('[data-shelf]');
  if (sh) { const hidden = new Set(store.get('homeHidden', [])); sh.checked ? hidden.delete(sh.dataset.shelf) : hidden.add(sh.dataset.shelf); store.set('homeHidden', [...hidden]); homeView(); }
});
// Opened from a full-text search: the first place the words appear, marked for a moment.
function findInDoc(q){
  const body = $('#docbody'); if (!body || !q) return;
  const words = q.toLowerCase().split(/\s+/).filter(Boolean); if (!words.length) return;
  const w = words.slice().sort((a, b) => b.length - a.length)[0];
  const walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walk.nextNode())) {
    const i = n.data.toLowerCase().indexOf(w);
    if (i < 0) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + w.length);
    const m = document.createElement('mark'); m.className = 'findmark';
    try { r.surroundContents(m); } catch(e){ return; }
    m.scrollIntoView({ block: 'center' });
    setTimeout(() => { const t = document.createTextNode(m.textContent); m.replaceWith(t); t.parentNode && t.parentNode.normalize(); }, 4000);
    return;
  }
}
C.views.read = args => {
  H.active = ACT;
  const last = args[args.length - 1] || '';
  if (last.startsWith('q:') && args.length > 1) {
    const id = decodeURIComponent(args.slice(0, -1).join('/')), q = decodeURIComponent(last.slice(2));
    if (R.doc && R.doc.id === id && $('#docbody')) { findInDoc(q); return; }
    return readView(id).then(() => setTimeout(() => findInDoc(q), 200));
  }
  if (/^t:\d+$/.test(last) && args.length > 1) {      // a time in an episode (a vault note's transcript links here)
    const id = decodeURIComponent(args.slice(0, -1).join('/')), t = +last.slice(2);
    if (R.doc && R.doc.id === id && R.doc.episode && V.player) { seek(t); return; }
    R.podAt = t; R.podPlay = true; return readView(id);
  }
  if (/^p:\d+$/.test(last) && args.length > 1) {      // a paragraph (where an answer in Learn's Ask came from)
    const id = decodeURIComponent(args.slice(0, -1).join('/')), i = +last.slice(2);
    if (R.doc && R.doc.id === id && $('#docbody')) { setFocus(i, true); return; }
    return readView(id).then(() => setTimeout(() => setFocus(i, true), 150));
  }
  if (last.startsWith('hl:') && args.length > 1) {
    const id = decodeURIComponent(args.slice(0, -1).join('/')), hid = decodeURIComponent(last.slice(3));
    if (R.doc && R.doc.id === id && $('#docbody')) { showHl(hid); return; }
    return readView(id).then(() => setTimeout(() => showHl(hid), 150));
  }
  return readView(decodeURIComponent(args.join('/')));
};

/* ---------- events ---------- */
document.addEventListener('click', e => {
  const t = e.target;
  const pop = $('#pop');
  if (!pop.hidden && C.S.popAtClick != null && pop.innerHTML === C.S.popAtClick && !t.closest('#pop') && !t.closest('[data-ract="aa"]')) pop.hidden = true;
  const tab = t.closest('[data-tab]'); if (tab) { const key = R.list && R.list.where === 'feed' ? 'feed' : 'library'; R.tabs[key] = tab.dataset.tab; R.sel = null; listView(R.list.where, R.list.arg); return; }
  const da = t.closest('[data-dact]'); if (da) { e.stopPropagation(); docAct(da.dataset.dact, da.dataset.id); return; }
  const bk = t.closest('[data-bulk]'); if (bk) { bulkAct(bk.dataset.bulk); return; }
  const fu = t.closest('[data-funset]');
  if (fu) { const k = fu.dataset.funset; setFilter(k === 'len' ? { minlen: 0, maxlen: 0 } : { [k]: 0 }); return; }
  const pk = t.closest('[data-pick]'); if (pk) { e.preventDefault(); pick(pk.dataset.pick); return; }
  const row = t.closest('.row[data-doc]');
  if (row && !t.closest('.hov') && (e.metaKey || e.ctrlKey || e.shiftKey || R.selecting || R.multi.size)) {
    e.preventDefault();
    const id = row.dataset.doc;
    if (e.shiftKey && (R.anchor || R.sel)) {
      const xs = visibleItems().map(d => d.id), a = xs.indexOf(R.anchor || R.sel), b = xs.indexOf(id);
      if (a >= 0 && b >= 0) { xs.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(x => R.multi.add(x)); R.anchor = id; drawRows(); return; }
    }
    pick(id); return;
  }
  if (row && !t.closest('.hov')) { location.hash = 'read/' + encodeURIComponent(row.dataset.doc); return; }
  const ra = t.closest('[data-ract]');
  if (ra) {
    const a = ra.dataset.ract;
    if (a === 'lfilter') { openFilter(ra); return; }
    if (a === 'updview' && R.view) {
      const v = R.view;
      saveViews((R.views || []).map(x => x.id === v.id ? Object.assign({}, x, { filter: v.filter || {}, sort: v.sort || x.sort }) : x)).then(() => { R.viewDirty = false; toast('View saved'); drawFChips(); }).catch(err => toast(err.message));
      return;
    }
    if (a === 'saveview') {
      const L = R.list; if (!L) return;
      const key = L.where === 'feed' ? 'feed' : 'library', tab = R.tabs[key], sort = store.get('sort.' + key, 'new');
      const base = L.where === 'feed' ? (L.arg || 'Feed') : L.arg === KIND_STAR ? 'Shortlist' : KIND[L.arg] || 'Library';
      const name = prompt('Name this view', base + (R.tag ? ' · ' + R.tag : '') + (tab && tab !== 'inbox' && tab !== 'unseen' ? ' · ' + tab : ''));
      if (!name || !name.trim()) return;
      const id = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 20) + '-' + Date.now().toString(36).slice(-3);
      saveViews((R.views || []).concat([{ id, name: name.trim(), where: L.where, arg: L.arg || '', tab, tag: R.tag || '', sort, filter: Object.assign({}, curFilter()) }])).then(() => { toast('Saved in the sidebar'); location.hash = 'view/' + encodeURIComponent(id); }).catch(err => toast(err.message));
      return;
    }
    if (a === 'rmview' && R.view) {
      const v = R.view;
      if (!confirm('Remove the view “' + v.name + '”?')) return;
      saveViews((R.views || []).filter(x => x.id !== v.id)).then(() => { R.view = null; toast('View removed'); location.hash = v.where === 'feed' ? 'feed' : 'library/' + (v.arg || 'article'); }).catch(err => toast(err.message));
      return;
    }
    if (a === 'selmode') { R.selecting = !R.selecting; if (!R.selecting) R.multi.clear(); ra.classList.toggle('on', R.selecting); ra.textContent = R.selecting ? 'Done' : 'Select'; drawRows(); return; }
    if (a === 'back') { stopSel(); leaveDoc(R.doc); }
    else if (a === 'prevdoc' || a === 'nextdoc') { const nb = R.doc && neighbor(R.doc.id, a === 'nextdoc' ? 1 : -1); if (nb) location.hash = 'read/' + encodeURIComponent(nb.id); }
    else if (a === 'aa') openAa(ra);
    else if (a === 'panel') {
      if (C.Focus && C.Focus.on()) { drawPanel(); C.Focus.panel(); return; }     // focus mode hides the column: its drawer instead
      setPanel(!panelOn());
    }
    else if (a === 'listen') { const T = R.tts; if (T.on && T.doc === R.doc.id) { T.playing ? pauseTTS() : resumeTTS(); } else startTTS(); }
    else if (a === 'more') openMore(ra);
    else if (a === 'lmore') openListMore(ra);
    else if (a === 'full' && R.doc) loadFull(R.doc.id, ra);
    else if (a === 'sources') openSources();
    return;
  }
  const mo = t.closest('[data-more]'); if (mo) { moreAct(mo.dataset.more); return; }
  const lm = t.closest('[data-lm]'); if (lm) { listMoreAct(lm.dataset.lm); return; }
  const sg = t.closest('[data-src]'); if (sg) { C.closeModal(); const v = sg.dataset.src; R.view = null; location.hash = v ? 'feed/' + encodeURIComponent(v) : 'feed'; return; }
  const sf = t.closest('[data-srcfold]');
  if (sf) { const o = store.get('srcOpen', {}), box = sf.closest('.sfold'), on = !box.classList.contains('open'); o[sf.dataset.srcfold] = on; store.set('srcOpen', o); box.classList.toggle('open', on); sf.setAttribute('aria-expanded', on); return; }
  const se = t.closest('[data-srcedit]'); if (se) { openFeedEdit(se.dataset.srcedit); return; }
  const fe = t.closest('[data-fe]'); if (fe) { feedEditAct(fe.dataset.fe, fe.dataset.id); return; }
  const ty = t.closest('[data-type]');
  if (ty) {
    const k = ty.dataset.type, v = ty.dataset.v, ok = ownKey();
    if (k === 'thmode' && C.Themes) { C.Themes.set({ mode: v }); openAa($('[data-ract="aa"]') || $('[data-bk="aa"]') || ty, { book: R.aaBook }); return; }
    if (k === 'look' && C.Themes) {
      const [id, when] = v.split(':'), TH = C.Themes;
      if (when === 'dark') TH.set(TH.isDark() ? { dark: id } : { dark: id, mode: 'dark' });
      else TH.set(TH.isDark() ? { light: id, mode: 'light' } : { light: id });
      openAa($('[data-ract="aa"]') || $('[data-bk="aa"]') || ty, { book: R.aaBook }); return;
    }
    if (k === 'own' && ok) {
      if (ty.checked) store.set(ok, Object.assign({}, store.get('type', {}), { theme: undefined }));
      else { try { localStorage.removeItem('daf.' + ok); } catch(e){} }
      applyType(); openAa($('[data-bk="aa"]') || ty, { book: true }); return;
    }
    const key = ok && store.get(ok, null) && k !== 'theme' && k !== 'turn' && k !== 'bionic' && k !== 'codeshape' ? ok : 'type';
    const tp = key === 'type' ? store.get('type', {}) : C.typeFor(C.curBook());
    if (k === 'size') tp.size = Math.max(14, Math.min(32, (tp.size || 20) + (+v)));
    else if (k === 'measure') tp.measure = Math.max(26, Math.min(56, (tp.measure || 38) + (+v)));
    else if (k === 'spacing') tp.spacing = Math.round(Math.max(1.2, Math.min(2.2, (tp.spacing || 1.6) + (+v) / 10)) * 10) / 10;
    else if (k === 'justify') tp.justify = ty.checked;
    else if (k === 'bionic') tp.bionic = ty.checked;
    else if (k === 'codeshape') tp.codeshape = ty.checked;
    else tp[k] = v;
    if (key !== 'type') delete tp.theme;
    store.set(key, tp); applyType(); openAa($('[data-ract="aa"]') || $('[data-bk="aa"]') || ty, { book: R.aaBook }); return;
  }
  const pt = t.closest('[data-ptab]'); if (pt) { if (pt.dataset.ptab === 'notebook') { C.Sketch.tab('notebook'); return; } R.panel = pt.dataset.ptab; drawPanel(); return; }
  const sm = t.closest('[data-summ]');
  if (sm) {
    const id = sm.dataset.summ; sm.disabled = true; sm.textContent = 'Summarizing… (about 15 seconds)';
    api('/api/docs/' + encodeURIComponent(id) + '/summary', { method:'POST' }).then(r => {
      for (const d of [R.doc, ...(R.list ? R.list.items : [])]) if (d && d.id === id) d.ai_summary = r.ai_summary;
      if (C.S.route[0] === 'read') drawPanel(); else drawRows();
    }).catch(err => { toast(err.message); sm.disabled = false; sm.textContent = 'Summarize'; });
    return;
  }
  const de = t.closest('[data-dtagedit]');
  if (de) { tagDoc(de.dataset.dtagedit, de); return; }
  const ta = t.closest('[data-toarea]');
  if (ta && C.Learn) { const id = ta.dataset.toarea, d = R.list && R.list.items.find(x => x.id === id); toArea([id], d && d.title); return; }
  const dt = t.closest('[data-dtag]'); if (dt) { R.tag = dt.dataset.dtag || null; if (C.S.route[0] === 'library' && R.list) drawRows(); else { location.hash = 'library/article'; } return; }
  const jp = t.closest('[data-jump]'); if (jp) { const fig = $('#docbody figure[data-img="' + (+jp.dataset.jump) + '"]'); if (fig) fig.scrollIntoView({ block:'center', behavior:'smooth' }); else setFocus(+jp.dataset.jump, true); return; }   // a picture isn't a paragraph to focus
  const aq = t.closest('[data-askq]'); if (aq) { ask(aq.dataset.askq); return; }
  const tl = t.closest('[data-tlang]'); if (tl) { setTL(tl.dataset.tlang); return; }
  if (t.closest('[data-tlcycle]')) { const order = ['both', 'he', 'en'], cur = store.get('torahLang', 'both'); setTL(order[(order.indexOf(cur) + 1) % 3]); return; }
  const sk = t.closest('[data-seek]'); if (sk) { seek(+sk.dataset.seek); return; }
  const vc = t.closest('[data-vclip]'); if (vc) { clipVideo(+vc.dataset.vclip); return; }
  const tr = t.closest('[data-tr]');
  if (tr && R.doc) { const d = R.doc; api('/api/docs/' + encodeURIComponent(d.id) + '/transcript', { method:'POST', body:JSON.stringify({ whisper: tr.dataset.tr === 'whisper' }) }).then(() => { $('#trstatus').innerHTML = tr.dataset.tr === 'whisper' ? 'Transcribing…' : 'Getting captions…'; pollTranscript(d.id); }).catch(err => toast(err.message)); return; }
  const pi = t.closest('[data-pi]'); if (pi) { palGo(+pi.dataset.pi); return; }
  const act = t.closest('[data-act]');
  if (act && act.dataset.act === 'palette') { openPalette(); return; }
  if (act && act.dataset.act === 'add') { $('#side').classList.remove('open'); openAdd(); return; }
  if (act && act.dataset.act === 'cats') { store.set('catsOpen', !store.get('catsOpen', true)); C.renderSide(); return; }
  if (act && act.dataset.act === 'libopen') { store.set('libOpen', !store.get('libOpen', false)); C.renderSide(); return; }
  if (act && act.dataset.act === 'expirefr') { act.disabled = true; api('/api/feed/expire', { method:'POST' }).then(() => { toast('Marked read in FreshRSS'); refreshCounts(); listView(R.list.where, R.list.arg); }).catch(err => { toast(err.message); act.disabled = false; }); return; }
  const mk = t.closest('mark.hl');
  if (mk && !getSel() && R.doc) { const h = R.doc.highlights.find(x => x.id === mk.dataset.h); if (h) { showHlBar(h); return; } }
  const fig = R.doc && C.S.route[0] === 'read' && t.closest('#docbody figure[data-img]');
  if (fig && !getSel() && !t.closest('a')) { pickImg(fig); return; }
  if (!t.closest('#selbar') && !t.closest('#pop')) { stopSel(); if (R.imgSel != null) { R.imgSel = null; $$('#docbody figure.picked').forEach(x => x.classList.remove('picked')); } }
  const blk = t.closest('#docbody [data-i]'); if (blk && !getSel() && !t.closest('a')) setFocus(+blk.dataset.i, false);
});
// Selecting a passage highlights it at once (auto highlight, as in Readwise); one word gets Define
// instead, and holding Alt selects without highlighting.
document.addEventListener('mouseup', e => {
  if (C.S.route[0] !== 'read' || e.target.closest('#selbar') || e.target.closest('#pop') || e.target.closest('button') || e.target.closest('.rpanel') || e.target.closest('.toc')) return;
  setTimeout(() => {
    const info = getSel(); if (!info) return;
    if (H.auto() && /\s/.test(info.text) && !e.altKey) { highlight(info); return; }
    H.show(H.selBar({ text: info.text }), info.rect, { kind:'sel', text: info.text, info });
  }, 10);
});
document.addEventListener('touchend', e => {
  if (C.S.route[0] !== 'read' || e.target.closest('#selbar') || e.target.closest('.rpanel')) return;
  setTimeout(() => { const info = getSel(); if (info) H.show(H.selBar({ text: info.text }), info.rect, { kind:'sel', text: info.text, info }); }, 400);
});
// Phones: dragging the handles changes the words with no touchend on the page, so the bar follows
// the selection itself; and when the page scrolls, a selection's bar goes with its words while a
// highlight's goes away.
let selT = null;
document.addEventListener('selectionchange', () => {
  if (C.S.route[0] !== 'read' || !H.touch()) return;
  clearTimeout(selT);
  selT = setTimeout(() => {
    const info = getSel();
    if (!info) { if (H.ctx && H.ctx.kind === 'sel') H.hide(); return; }
    if (H.visible() && H.ctx && H.ctx.kind === 'sel' && H.ctx.text === info.text) { H.place(info.rect); return; }
    H.show(H.selBar({ text: info.text }), info.rect, { kind:'sel', text: info.text, info });
  }, 500);
});
document.addEventListener('scroll', e => {
  if (C.S.route[0] !== 'read' || !H.visible() || Date.now() - (H.shownAt || 0) < 400) return;
  if (e.target.closest && e.target.closest('.rpanel, .toc, #pop, #selbar')) return;
  const info = H.ctx && H.ctx.kind === 'sel' ? getSel() : null;
  if (info) H.place(info.rect); else H.hide();
}, true);
let hoverT = null;
document.addEventListener('mouseover', e => {
  if (!['feed', 'library', 'view'].includes(C.S.route[0])) return;
  const r = e.target.closest('.row[data-doc]'); if (!r || r.dataset.doc === R.sel) return;
  clearTimeout(hoverT); hoverT = setTimeout(() => selectRow(r.dataset.doc), 90);
});
let noteT = {};
document.addEventListener('input', e => {
  const t = e.target;
  if (t.id === 'palq') { clearTimeout(palT); palT = setTimeout(() => palResults(t.value), 180); return; }
  if (t.id === 'docnote' && R.doc) { clearTimeout(noteT.doc); const d = R.doc; noteT.doc = setTimeout(() => api('/api/docs/' + encodeURIComponent(d.id) + '/note', { method:'PUT', body:JSON.stringify({ note:t.value }) }).then(() => toast('Saved')).catch(err => toast(err.message)), 900); return; }
  if (t.dataset.note && R.doc && C.S.route[0] === 'read') {
    const id = t.dataset.note; const h = R.doc.highlights.find(x => x.id === id); if (h) h.user_note = t.value;
    const m = $$('mark[data-h="' + id + '"]'); m.forEach(x => x.classList.toggle('has-note', !!t.value.trim()));
    e.stopImmediatePropagation();
    clearTimeout(noteT[id]); noteT[id] = setTimeout(() => api('/api/highlights/' + encodeURIComponent(id) + '/note', { method:'PUT', body:JSON.stringify({ note:t.value }) }).then(() => toast('Note saved')).catch(err => toast(err.message)), 900);
  }
}, true);
function pollTranscript(id){
  setTimeout(async () => {
    if (!R.doc || R.doc.id !== id) return;
    try { const st = await api('/api/docs/' + encodeURIComponent(id) + '/transcript');
      if (st.podtr) {
        if (st.ready) { readView(id); return; }
        if (st.podtr.status === 'failed') { const x = $('#trstatus'); if (x) x.innerHTML = podStatusHTML(st.podtr); return; }
        pollTranscript(id); return;
      }
      if (st.ready || (st.page && ['done', 'failed'].includes(st.page.status) && !st.pdf) || (st.reel && ['done', 'failed'].includes(st.reel.status))) { readView(id); return; }
      const j = st.pdf || st.whisper || st.captions;
      if (j && j.status === 'failed') { $('#trstatus').innerHTML = 'That didn’t work: ' + esc(j.error || '') + ' <button class="btn sm" data-tr="whisper">Transcribe</button>'; return; }
    } catch(e){}
    pollTranscript(id);
  }, 5000);
}
document.addEventListener('change', e => { if (e.target.id === 'vfollow') V.follow = e.target.checked;
  if (e.target.matches('[data-srchide]')) { store.set('srcHideEmpty', e.target.checked); if (R.sources && $('#srcs')) $('#srcs').innerHTML = sourcesHTML(R.sources); }
  if (e.target.id === 'fefolder') { const n = $('#fenew'); n.hidden = !e.target.selectedOptions[0].dataset.new; if (!n.hidden) n.focus(); } if (e.target.id === 'tagf') { R.tag = e.target.value || null; drawRows(); } if (e.target.id === 'lsort' && R.list) { if (R.view) { R.view.sort = e.target.value; R.viewDirty = true; } else store.set('sort.' + (R.list.where === 'feed' ? 'feed' : 'library'), e.target.value); listView(R.list.where, R.list.arg); } });
document.addEventListener('submit', e => {
  if (e.target.id !== 'askf') return; e.preventDefault();
  const v = ($('#askin') || {}).value; if (v && v.trim()) ask(v.trim());
});
document.addEventListener('keydown', e => {
  const tag = (e.target.tagName || '').toLowerCase(), typing = tag === 'input' || tag === 'textarea' || tag === 'select';
  if ((e.metaKey || e.ctrlKey) && (e.key.toLowerCase() === 'k' || e.code === 'KeyK')) { e.preventDefault(); $('#palette').hidden ? openPalette() : closePalette(); return; }
  if (!$('#palette').hidden) {
    const items = $$('#pres .pi');
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); palIdx = Math.max(0, Math.min(items.length - 1, palIdx + (e.key === 'ArrowDown' ? 1 : -1))); items.forEach((x, i) => x.classList.toggle('on', i === palIdx)); if (items[palIdx]) items[palIdx].scrollIntoView({ block:'nearest' }); }
    else if (e.key === 'Enter') { e.preventDefault(); palGo(palIdx); }
    else if (e.key === 'Escape') closePalette();
    return;
  }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if ((tag === 'button' || tag === 'a') && (e.key === ' ' || e.key === 'Enter')) return;
  const v = C.S.route[0], k = e.key, is = (scope, a) => K.is(e, scope, a);
  if (v === 'ebook') return;            // the book reader has its own keys (book.js)
  if (v === 'feed' || v === 'library' || v === 'view') {
    if (is('list', 'search')) { e.preventDefault(); openPalette(); return; }
    if (k === '?') { e.preventDefault(); K.sheet('list'); return; }
    if (is('list', 'undo')) { e.preventDefault(); undoLast(); return; }
    const L = R.list; if (!L) return; const xs = visibleItems(), i = xs.findIndex(d => d.id === R.sel);
    const go = n => { if (n) { selectRow(n.id); const r = $('.row[data-doc="' + CSS.escape(n.id) + '"]'); if (r) r.scrollIntoView({ block:'nearest' }); } };
    const multi = R.multi.size, feed = L.where === 'feed';
    if (is('list', 'next')) { e.preventDefault(); go(xs[Math.min(xs.length - 1, i + 1)]); }
    else if (is('list', 'prev')) { e.preventDefault(); go(xs[Math.max(0, i - 1)]); }
    else if (is('list', 'select') && R.sel) { e.preventDefault(); pick(R.sel); }
    else if (k === 'Escape' && multi) { bulkAct('none'); }
    else if (is('list', 'archive') && multi) bulkAct(feed ? (R.tabs.feed === 'seen' ? 'unseen' : 'seen') : R.tabs.library === 'archive' ? 'inbox' : 'archive');
    else if (is('list', 'later') && multi && !feed && R.tabs.library === 'inbox') bulkAct('later');
    else if (is('list', 'delete') && multi) bulkAct('deleted');
    else if (is('list', 'open') && R.sel) location.hash = 'read/' + encodeURIComponent(R.sel);
    else if (is('list', 'archive') && R.sel) docAct(feed ? 'seen' : 'archive', R.sel);
    else if (is('list', 'later') && R.sel && !feed) docAct('later', R.sel);
    else if (is('list', 'save') && R.sel && feed) docAct('save', R.sel);
    else if (is('list', 'star') && R.sel && !feed) docAct('star', R.sel);
    else if (is('list', 'delete') && R.sel) docAct('delete', R.sel);
    else if (is('list', 'tag') && R.sel) { e.preventDefault(); tagDoc(R.sel, $('.row[data-doc="' + CSS.escape(R.sel) + '"]')); }
    return;
  }
  if (v === 'read' && R.doc && (R.doc.kind === 'video' || R.doc.episode) && V.player) {
    const ep = !!R.doc.episode;                     // an episode skips as AntennaPod does: back 15, ahead 30
    if (k === ' ') { e.preventDefault(); V.playing ? V.player.pauseVideo() : V.player.playVideo(); return; }
    if (k === 'c') { e.preventDefault(); clipVideo(30); return; }
    if (k === 'ArrowRight') { e.preventDefault(); seek(curTime() + (ep ? 30 : 10)); return; }
    if (k === 'ArrowLeft') { e.preventDefault(); seek(Math.max(0, curTime() - (ep ? 15 : 10))); return; }
  }
  if (is('list', 'search')) { e.preventDefault(); openPalette(); return; }     // Search everything, wherever you are
  if (v === 'read' && R.doc) {
    const d = R.doc, lib = d.where_ === 'library', feed = d.where_ === 'feed';
    if (is('article', 'nextdoc') || is('article', 'prevdoc')) { e.preventDefault(); const nb = neighbor(d.id, is('article', 'nextdoc') ? 1 : -1); if (nb) location.hash = 'read/' + encodeURIComponent(nb.id); return; }
    const more = ['aloud', 'docnote', 'reset', 'copy', 'meta'].find(a => is('article', a));
    if (more) { e.preventDefault(); moreAct({ aloud:'listen', docnote:'note', reset:'reset', copy:'copy', meta:'meta' }[more]); return; }
    if (k === '?') { e.preventDefault(); showKeys(); return; }
    if (is('article', 'focus') && C.Focus) { e.preventDefault(); C.Focus.toggle(); return; }
    if (k === 'Escape' && !$('#pop').hidden) { $('#pop').hidden = true; return; }
    if (k === 'Escape' && C.Sefaria && C.Sefaria.back()) return;        // a verse's connections (sefaria.js)
    if (k === 'Escape') { if (!$('#selbar').hidden) { stopSel(); return; } leaveDoc(d); return; }
    if (is('article', 'star') && lib) { e.preventDefault(); docAct('star', d.id); }
    else if (is('article', 'more')) { e.preventDefault(); const b = $('[data-ract="more"]'); if (b) openMore(b); }
    else if (is('article', 'open') && d.url) { e.preventDefault(); moreAct('open'); }
    else if (is('article', 'next')) { e.preventDefault(); setFocus('+', true); }
    else if (is('article', 'prev')) { e.preventDefault(); setFocus('-', true); }
    else if (is('article', 'highlight') || is('article', 'note')) {
      e.preventDefault();
      const withNote = is('article', 'note'), info = getSel();
      if (info) highlight(info, withNote);
      else if (R.imgSel != null) highlightImg(R.imgSel, withNote);
      else { const b = d.blocks[R.focus]; if (b && b.t !== 'img') { const el = $('#docbody [data-i="' + R.focus + '"]'); const txt = el ? el.textContent : b.x; highlight({ b:R.focus, s:0, e:txt.length, text:txt.trim() }, withNote); } }
    }
    else if (is('article', 'listen')) { const T = R.tts; if (T.on && T.doc === d.id) { T.playing ? pauseTTS() : resumeTTS(); } else startTTS(); }
    else if (is('article', 'toc')) { R.toc = !R.toc; const g = $('.rvgrid'); if (g) g.classList.toggle('notoc', !R.toc); }
    else if (is('article', 'panel')) { if (C.Sketch) C.Sketch.togglePanel(); else setPanel(!panelOn()); }
    else if (is('article', 'archive')) docAct(feed ? 'seen' : 'archive', d.id);
    else if (is('article', 'later') && lib) docAct('later', d.id);
    else if (is('article', 'save') && feed) docAct('save', d.id);
    else if (is('article', 'delete')) docAct('delete', d.id);
    else if (is('article', 'undo')) { e.preventDefault(); undoLast(); }
    else if (is('article', 'tag')) { e.preventDefault(); tagDoc(d.id, $('[data-ract="more"]') || $('#rtop')); }
  }
});
window.addEventListener('hashchange', () => { if (C.S.route[0] !== 'read') { R.doc = null; stopSel(); } });
$('#scrim').addEventListener('click', closePalette);
refreshCounts();
})();
