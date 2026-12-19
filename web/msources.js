/* Manga sources (daf/msources.py): Mihon/Tachiyomi extensions, run by the engine beside Daf.
   #msrc                         Sources: the series you follow, the sources, downloads
   #msrc/ext                     repos, extensions, languages, 18+, downloading new chapters
   #msrc/s/<source>[/latest]     a source's popular or latest series
   #msrc/s/<source>/search/<q>   a search in one source
   #msrc/find/<q>                one search through every source
   #msrc/m/<series>              a series and its chapters
   A chapter opens in the manga reader (mreader.js) as #mread/src-<chapter>; Back from it comes here. */
(() => {
const C = window.DafCore, { api, esc, toast, $, $$ } = C;
const M = C.Manga || (C.Manga = {});
const enc = encodeURIComponent;
const thumb = id => '/api/msrc/thumb/' + id;
const icon = pkg => '/api/msrc/icon/' + enc(pkg);
const X = { home: null, srcs: null, ext: null, series: null, pollT: 0, more: {} };
const store = { get(k, d){ try { const v = localStorage.getItem('daf.msrc.' + k); return v == null ? d : JSON.parse(v); } catch(e){ return d; } },
  set(k, v){ try { localStorage.setItem('daf.msrc.' + k, JSON.stringify(v)); } catch(e){} } };
const SV = {
  get: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3.5v9M6 9l4 4 4-4M4 16.5h12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  done: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  dots: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="4.5" cy="10" r="1.6" fill="currentColor"/><circle cx="10" cy="10" r="1.6" fill="currentColor"/><circle cx="15.5" cy="10" r="1.6" fill="currentColor"/></svg>',
  bm: '<svg class="msx-bm" width="13" height="13" viewBox="0 0 20 20" aria-label="Bookmarked"><path d="M5 2.5h10v15l-5-3.6-5 3.6z" fill="currentColor"/></svg>',
};

/* ---------- the bar: Library | Sources ---------- */
M.tabs = on => '<div class="seg sm sftabs" role="tablist" aria-label="Manga">' + [['manga', 'Library'], ['msrc', 'Sources']]
  .map(t => '<button type="button" role="tab" data-go="' + t[0] + '" class="' + (on === t[0] ? 'on' : '') + '" aria-selected="' + (on === t[0]) + '">' + t[1] + '</button>').join('') + '</div>';
const top = (extra, title) => '<div class="top">' + (title ? '<button class="btn sm" data-ms="back">' + C.I.back + '</button><h1 class="msx-h1">' + esc(title) + '</h1>' : '<h1>Manga</h1>' + M.tabs('msrc')) +
  '<span class="spacer"></span>' + (extra || '') + '</div>';
const field = (kind, ph, v) => '<input class="field msx-q" type="search" data-msq="' + kind + '" placeholder="' + esc(ph) + '" aria-label="' + esc(ph) + '" enterkeyhint="search" autocomplete="off" value="' + esc(v || '') + '">';
const page = html => { const p = $('#main .msx-body') || $('#main .page'); if (p) p.innerHTML = html; };
const withFind = f => '<div class="page"><div class="msx-find">' + f + '</div><div class="msx-body"><span class="mute">Loading…</span></div></div>';
const fail = e => page('<p class="mute">' + esc(e.message) + '</p>');
const loading = () => '<div class="page"><span class="mute">Loading…</span></div>';
const card = m => '<a class="mcard" href="#msrc/m/' + m.id + '"><span class="mcov"><img src="' + thumb(m.id) + '" alt="" loading="lazy"></span><b>' + esc(m.title) + '</b>' +
  (m.following ? '<span class="mute tiny">Following</span>' : '') + '</a>';
const when = s => s ? new Date(s * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '';
async function sourcesList(){
  if (!X.srcs) { try { X.srcs = (await api('/api/msrc')).sources; } catch(e){ X.srcs = []; } }
  return X.srcs;
}

/* ---------- Sources: what you follow, the sources, downloads ---------- */
async function home(){
  $('#main').innerHTML = top('<a class="btn sm" href="#msrc/ext">Extensions</a>') + withFind(field('find', 'Search every source'));
  let d;
  try { d = await C.swr('/api/msrc'); } catch(e){ fail(e); return; }
  X.home = d; X.srcs = d.sources;
  drawHome();
}
function drawHome(){
  const d = X.home; if (!d || C.S.route[0] !== 'msrc' || C.S.route[1]) return;
  if (!d.ready) { page('<section class="card"><p class="mute">The sources engine isn’t running.</p></section>'); return; }
  const f = d.following, q = d.queue.items;
  page((q.length ? '<section class="card"><div class="cardh"><h2>Downloading</h2><span class="spacer"></span><button class="btn sm" data-ms="dlclear">Cancel all</button></div>' +
      '<div class="msx-queue">' + q.slice(0, 30).map(x => '<a class="msx-qrow" href="#msrc/m/' + x.manga + '"><span><b>' + esc(x.series) + '</b> <span class="mute">' + esc(x.name) + '</span></span><span class="mute tiny">' +
        (x.state === 'error' ? 'Failed' : x.state === 'queued' ? 'Waiting' : Math.round(100 * x.progress) + '%') + '</span></a>').join('') +
      (q.length > 30 ? '<span class="mute tiny">+ ' + (q.length - 30) + '</span>' : '') + '</div></section>' : '') +
    (f.length ? '<section class="card"><div class="cardh"><h2>Following</h2><span class="mute tiny">' + f.length + '</span><span class="spacer"></span><button class="btn sm" data-ms="check">Check for new chapters</button></div>' +
      '<div class="mgrid">' + f.map(m => '<a class="mcard" href="#msrc/m/' + m.id + '"><span class="mcov">' + (m.unread ? '<i class="msx-badge">' + m.unread + '</i>' : '') + '<img src="' + thumb(m.id) + '" alt="" loading="lazy"></span>' +
        '<b>' + esc(m.title) + '</b><span class="mute tiny">' + esc(m.source) + '</span></a>').join('') + '</div></section>' : '') +
    '<section class="card"><div class="cardh"><h2>Sources</h2>' + (d.sources.length ? '<span class="mute tiny">' + d.sources.length + '</span>' : '') + '</div>' +
      (d.sources.length ? '<div class="msx-list">' + d.sources.map(s => '<a class="msx-row" href="#msrc/s/' + s.id + '">' + (s.pkg ? '<img src="' + icon(s.pkg) + '" alt="" loading="lazy">' : '<span class="msx-ico"></span>') +
        '<span class="d"><b>' + esc(s.name) + '</b><span class="mute tiny">' + esc(s.lang) + '</span></span></a>').join('') + '</div>'
        : '<p class="mute">No sources</p><a class="btn primary" href="#msrc/ext">Extensions</a>') + '</section>');
  if (q.length) pollHome();
}
function pollHome(){
  clearTimeout(X.pollT);
  X.pollT = setTimeout(async () => {
    if (C.S.route[0] !== 'msrc' || C.S.route[1] || !X.home) return;
    try { X.home.queue = await api('/api/msrc/downloads'); } catch(e){ return; }
    if (!X.home.queue.items.length) { try { X.home = await api('/api/msrc'); } catch(e){} }
    drawHome();
  }, 2500);
}

/* ---------- a source: popular, latest, a search ---------- */
async function browseView(sid, kind, q){
  const s = (await sourcesList()).find(x => x.id === sid) || { id: sid, label: 'Source', latest: true };
  const tabs = '<div class="seg sm sftabs" role="tablist">' + [['popular', 'Popular']].concat(s.latest ? [['latest', 'Latest']] : [])
    .map(t => '<button type="button" role="tab" data-go="msrc/s/' + sid + (t[0] === 'latest' ? '/latest' : '') + '" class="' + (kind === t[0] ? 'on' : '') + '">' + t[1] + '</button>').join('') + '</div>';
  $('#main').innerHTML = top(tabs, s.label) + withFind(field('src:' + sid, 'Search ' + s.name, q));
  const key = sid + '|' + kind + '|' + (q || '');
  const st = X.more[key] = { page: 0, items: [], more: true };
  page('<div class="mgrid" id="msgrid"></div><div class="msx-more"></div>');
  await more(st, sid, kind, q, key);
}
async function more(st, sid, kind, q, key){
  const box = $('.msx-more'); if (!box) return;
  box.innerHTML = '<span class="mute">Loading…</span>';
  let r;
  try { r = await api('/api/msrc/sources/' + sid + '?kind=' + kind + '&page=' + (st.page + 1) + (q ? '&q=' + enc(q) : '')); }
  catch(e){ if (X.more[key] === st && $('.msx-more')) $('.msx-more').innerHTML = '<p class="mute">' + esc(e.message) + '</p><button class="btn" data-ms="more" data-key="' + esc(key) + '">Try again</button>'; return; }
  if (X.more[key] !== st || !$('#msgrid')) return;
  st.page++; st.more = r.more;
  const seen = new Set(st.items.map(m => m.id)), fresh = r.items.filter(m => !seen.has(m.id));
  st.items.push(...fresh);
  $('#msgrid').insertAdjacentHTML('beforeend', fresh.map(card).join(''));
  $('.msx-more').innerHTML = !st.items.length ? '<p class="mute">Nothing found</p>' : st.more ? '<button class="btn" data-ms="more" data-key="' + esc(key) + '">More</button>' : '';
  st.args = [sid, kind, q];
}

/* ---------- one search through every source ---------- */
async function findView(q){
  $('#main').innerHTML = top(field('find', 'Search every source', q), 'Search') + '<div class="page"><span class="mute">Searching…</span></div>';
  let r;
  try { r = await api('/api/msrc/search?q=' + enc(q)); } catch(e){ fail(e); return; }
  if (C.S.route[1] !== 'find') return;
  const hit = r.rows.filter(x => x.items.length), none = r.rows.filter(x => !x.items.length);
  page(hit.map(x => '<section class="card"><div class="cardh"><h2><a href="#msrc/s/' + x.source.id + '/search/' + enc(q) + '">' + esc(x.source.label) + '</a></h2></div>' +
      '<div class="msx-rowc">' + x.items.map(card).join('') + '</div></section>').join('') +
    (none.length ? '<p class="mute tiny msx-none">' + (hit.length ? 'Nothing in ' : 'Nothing found in ') + none.map(x => esc(x.source.label) + (x.error ? ' (' + esc(x.error) + ')' : '')).join(', ') + '</p>' : '') +
    (!r.rows.length ? '<p class="mute">No sources</p>' : ''));
}

/* ---------- a series ---------- */
async function seriesView(mid, refresh){
  $('#main').innerHTML = top('<button class="ib" data-ms="smore" aria-label="More" title="More">' + SV.dots + '</button>', ' ') + loading();
  let s;
  try { s = await api('/api/msrc/series/' + mid + (refresh ? '?refresh=1' : '')); } catch(e){ fail(e); return; }
  if (C.S.route[1] !== 'm' || C.S.route[2] !== String(mid)) return;
  X.series = s;
  $('#main .top h1').textContent = s.title;
  drawSeries();
  watchDownloads();
}
const chState = c => X.dl && X.dl.get(c.id);
function chRow(c){
  const q = chState(c), st = c.downloaded ? 'done' : q ? (q.state === 'error' ? 'failed' : 'busy') : '';
  const where = c.read ? 'Read' : c.page ? 'Page ' + c.page + (c.pages ? ' of ' + c.pages : '') : '';
  return '<div class="mvrow msx-ch' + (c.read ? ' read' : '') + (M.pick.has(c.id) ? ' picked' : '') + '" data-ch="' + c.id + '" data-pk="' + c.id + '"><span class="pick" aria-hidden="true"></span>' +
    '<a class="mvol" href="#mread/src-' + c.id + '"><span class="mvt"><b>' + (c.bookmark ? SV.bm : '') + esc(c.name) + '</b>' +
    '<span class="mute tiny">' + [when(c.date), esc(c.group), where].filter(Boolean).join(' · ') + '</span></span></a>' +
    '<button class="ib mdl" data-ms="dl" data-id="' + c.id + '" data-state="' + st + '" aria-label="' + (st === 'done' ? 'Downloaded' : 'Download') + '" title="' + (st === 'done' ? 'Downloaded' : st === 'failed' ? 'Failed' : st ? 'Downloading' : 'Download') + '">' +
      (st === 'done' ? SV.done : st === 'busy' ? '<span class="mdlp">' + Math.round(100 * (q.progress || 0)) + '%</span>' : SV.get) + '</button>' +
    '<button class="ib mvmore" data-ms="chmore" data-id="' + c.id + '" aria-label="More" title="More">' + SV.dots + '</button></div>';
}
function drawSeries(){
  const s = X.series; if (!s) return;
  M.pick.use('msrc:' + s.id, PICK);
  const newest = store.get('newest', true), chs = newest ? s.chapters.slice().reverse() : s.chapters;
  const meta = [s.author, s.source.displayName, s.status && s.status !== 'UNKNOWN' ? s.status.toLowerCase().replace(/_/g, ' ') : ''].filter(Boolean);
  const n = s.next, nxt = n ? '<a class="btn primary" href="#mread/src-' + n.id + '">' + (n.page ? 'Keep reading ' : 'Read ') + esc(n.name) + '</a>' : '';
  page('<section class="card mhead"><img src="' + thumb(s.id) + '" alt="">' +
    '<div><div class="mute tiny">' + meta.map(esc).join(' · ') + '</div>' +
    (s.summary ? '<p class="msum">' + esc(s.summary.slice(0, 700)) + (s.summary.length > 700 ? '…' : '') + '</p>' : '') +
    '<div class="msx-btns">' + nxt + '<button class="btn' + (s.following ? ' on' : '') + '" data-ms="follow">' + (s.following ? 'Following' : 'Follow') + '</button>' +
      '<button class="btn" data-ms="dlmenu">Download</button></div></div></section>' +
    '<section class="card"><div class="cardh"><h2>' + s.chapters.length + (s.chapters.length === 1 ? ' chapter' : ' chapters') + '</h2>' +
      '<span class="mute tiny">' + [s.read ? s.read + ' read' : '', s.downloaded ? s.downloaded + ' downloaded' : ''].filter(Boolean).join(' · ') + '</span><span class="spacer"></span>' +
      '<div class="seg sm" role="radiogroup">' + [[true, 'Newest first'], [false, 'Oldest first']].map(o => '<button type="button" role="radio" data-ms="order" data-v="' + o[0] + '" class="' + (newest === o[0] ? 'on' : '') + '" aria-checked="' + (newest === o[0]) + '">' + o[1] + '</button>').join('') + '</div>' +
      (chs.length ? M.pick.button() : '') + '</div>' +
    (chs.length ? '<div class="mvols msx-chs">' + chs.map(chRow).join('') + '</div>' + M.pick.bar() : '<p class="mute">No chapters</p>') + '</section>');
  M.pick.paint();
}
// Several chapters at once (manga.js M.pick, as Suwayomi's): each act takes the chosen ones it applies to.
const PICK = {
  acts(ids){
    const cs = chosen(ids), has = f => cs.some(f);
    return [has(c => !c.read) && ['read', 'Mark read', true], has(c => c.read || c.page) && ['unread', 'Mark unread'],
      has(c => !c.bookmark) && ['bm', 'Bookmark'], has(c => c.bookmark) && ['unbm', 'Remove bookmark'],
      has(c => !c.downloaded) && ['dl', 'Download'], has(c => c.downloaded) && ['deldl', 'Delete download']].filter(Boolean);
  },
  async run(act, ids){
    const s = X.series, cs = chosen(ids), pick = f => cs.filter(f).map(c => c.id);
    if (act === 'read') await post({ ids: pick(c => !c.read), read: true, series: s.id });
    else if (act === 'unread') await post({ ids: pick(c => c.read || c.page), read: false });
    else if (act === 'bm' || act === 'unbm') await post({ ids: pick(c => c.bookmark !== (act === 'bm')), bookmark: act === 'bm' });
    else if (act === 'dl') { await post({ ids: pick(c => !c.downloaded), download: true }); toast('Downloading'); await new Promise(r => setTimeout(r, 600)); }
    else if (act === 'deldl') await post({ ids: pick(c => c.downloaded), download: false });
    await reloadSeries();
  },
};
const chosen = ids => { const s = X.series, want = new Set(ids.map(String)); return s ? s.chapters.filter(c => want.has(String(c.id))) : []; };
// The rows of chapters being downloaded follow the queue, and a finished one becomes Downloaded.
async function watchDownloads(){
  clearTimeout(X.dlT);
  const s = X.series; if (!s || C.S.route[1] !== 'm' || C.S.route[2] !== String(s.id)) return;
  let q; try { q = await api('/api/msrc/downloads'); } catch(e){ return; }
  if (X.series !== s) return;
  const before = X.dl || new Map(), now = Date.now();
  X.dl = new Map(q.items.filter(x => x.manga === s.id).map(x => [x.id, x]));
  let changed = false, lost = false;
  for (const [id, v] of before) {
    if (X.dl.has(id)) continue;
    if (v.asked && now - v.asked < 8000) { X.dl.set(id, v); continue; }       // just asked for: not in the engine's queue yet
    if (v.asked || v.state === 'error') { lost = true; continue; }           // never queued, or failed: ask the series again
    const c = s.chapters.find(c => c.id === id); if (c) { c.downloaded = true; changed = true; }
  }
  if (changed) s.downloaded = s.chapters.filter(c => c.downloaded).length;
  if (lost && !X.dl.size) return reloadSeries();
  $$('.msx-ch').forEach(r => { const c = s.chapters.find(c => c.id === +r.dataset.ch); if (c) { const h = chRow(c); if (r.outerHTML !== h) r.outerHTML = h; } });
  if (X.dl.size) X.dlT = setTimeout(watchDownloads, 2000);
}
const post = body => api('/api/msrc/chapters', { method: 'POST', body: JSON.stringify(body) });
async function reloadSeries(){ try { X.series = await api('/api/msrc/series/' + X.series.id); drawSeries(); watchDownloads(); } catch(e){ toast(e.message); } }
function pop(anchor, items){
  const p = $('#pop'), r = anchor.getBoundingClientRect();
  p.innerHTML = '<div class="menu">' + items.map(x => x === '-' ? '<hr>' : x.href ? '<a href="' + esc(x.href) + '"' + (x.out ? ' target="_blank" rel="noopener"' : '') + ' data-msp="close">' + esc(x.label) + '</a>' :
    '<button data-msp="' + x.a + '"' + (x.id ? ' data-id="' + x.id + '"' : '') + '>' + esc(x.label) + '</button>').join('') + '</div>';
  p.hidden = false; p.style.right = 'auto'; p.style.bottom = 'auto';
  p.style.left = Math.max(8, Math.min(r.right - p.offsetWidth, innerWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, Math.min(r.bottom + 6, innerHeight - p.offsetHeight - 8)) + 'px';
}

/* ---------- extensions, repos, languages ---------- */
async function extView(refresh){
  $('#main').innerHTML = top(field('ext', 'Search extensions', X.extQ), 'Extensions') + loading();
  let repos, e;
  try { [repos, e] = await Promise.all([api('/api/msrc/repos'), api('/api/msrc/extensions' + (refresh ? '?refresh=1' : ''))]); }
  catch(err){ fail(err); return; }
  let p = e.prefs;
  try { p = await api('/api/msrc/prefs'); } catch(err){}
  X.ext = { repos: repos.repos, list: e.extensions, langs: e.langs, prefs: p };
  drawExt();
}
function drawExt(){
  const x = X.ext; if (!x || C.S.route[1] !== 'ext') return;
  const q = (X.extQ || '').trim().toLowerCase(), m = e => !q || (e.name + ' ' + e.lang + ' ' + e.repo).toLowerCase().includes(q);
  const row = e => '<div class="prow msx-ext"><img src="' + icon(e.pkg) + '" alt="" loading="lazy" width="36" height="36"><div class="d"><b>' + esc(e.name) + '</b><span>' +
    [e.lang, 'v' + e.version, e.repo, e.nsfw ? '18+' : '', e.obsolete ? 'Gone from its repo' : ''].filter(Boolean).map(esc).join(' · ') + '</span></div>' +
    (e.installed ? (e.update ? '<button class="btn sm primary" data-ms="ext" data-a="update" data-pkg="' + esc(e.pkg) + '">Update</button>' : '') +
      '<button class="btn sm" data-ms="ext" data-a="uninstall" data-pkg="' + esc(e.pkg) + '">Remove</button>'
      : '<button class="btn sm" data-ms="ext" data-a="install" data-pkg="' + esc(e.pkg) + '">Install</button>') + '</div>';
  const inst = x.list.filter(e => e.installed && m(e)), avail = x.list.filter(e => !e.installed && m(e));
  const langs = x.prefs.langs || [];
  page('<section class="card"><div class="cardh"><h2>Repos</h2></div>' +
      x.repos.map(r => '<div class="prow"><div class="d"><b>' + esc(r.name) + '</b><span class="msx-url">' + esc(r.url) + '</span></div><button class="btn sm" data-ms="unrepo" data-url="' + esc(r.url) + '">Remove</button></div>').join('') +
      '<form class="msx-add" data-ms-form="repo"><input class="field" name="url" type="url" inputmode="url" placeholder="Repo address" aria-label="Repo address" autocomplete="off" required><button class="btn primary">Add</button></form></section>' +
    '<section class="card"><div class="cardh"><h2>Settings</h2></div>' +
      '<div class="prow"><div class="d"><b>Languages</b><div class="chips msx-langs">' + x.langs.filter(l => l !== 'localsourcelang').map(l => '<button type="button" class="chip' + (langs.includes(l) ? ' on' : '') + '" data-ms="lang" data-v="' + esc(l) + '">' + esc(l) + '</button>').join('') + '</div></div></div>' +
      '<label class="prow"><div class="d"><b>18+</b></div><input type="checkbox" class="sw" data-ms-set="nsfw"' + (x.prefs.nsfw ? ' checked' : '') + '></label>' +
      '<label class="prow"><div class="d"><b>Download new chapters</b></div><input type="checkbox" class="sw" data-ms-set="autodl"' + (x.prefs.autodl ? ' checked' : '') + '></label></section>' +
    (inst.length ? '<section class="card"><div class="cardh"><h2>Installed</h2><span class="mute tiny">' + inst.length + '</span></div>' + inst.map(row).join('') + '</section>' : '') +
    '<section class="card"><div class="cardh"><h2>Available</h2><span class="mute tiny">' + avail.length + '</span><span class="spacer"></span><button class="btn sm" data-ms="extrefresh">Refresh</button></div>' +
      (avail.length ? avail.slice(0, q ? 400 : 150).map(row).join('') + (avail.length > (q ? 400 : 150) ? '<p class="mute tiny">+ ' + (avail.length - (q ? 400 : 150)) + '</p>' : '')
        : '<p class="mute">' + (x.repos.length ? 'Nothing' : 'No repos') + '</p>') + '</section>');
}
async function setPrefs(body){
  try { X.ext.prefs = await api('/api/msrc/prefs', { method: 'PUT', body: JSON.stringify(body) }); }
  catch(e){ toast(e.message); return; }
  X.srcs = null;
  if ('langs' in body || 'nsfw' in body) { const e = await api('/api/msrc/extensions'); X.ext.list = e.extensions; }
  drawExt();
}

/* ---------- what's pressed ---------- */
document.addEventListener('keydown', e => {
  const f = e.target.closest && e.target.closest('[data-msq]'); if (!f || e.key !== 'Enter') return;
  e.preventDefault();
  const q = f.value.trim(), k = f.dataset.msq;
  if (k === 'ext') return;
  if (!q) return;
  if (k === 'find') location.hash = 'msrc/find/' + enc(q);
  else location.hash = 'msrc/s/' + k.slice(4) + '/search/' + enc(q);
});
document.addEventListener('input', e => {
  const f = e.target.closest && e.target.closest('[data-msq="ext"]'); if (!f) return;
  X.extQ = f.value; clearTimeout(X.extT); X.extT = setTimeout(drawExt, 150);
});
document.addEventListener('change', e => {
  const t = e.target.closest && e.target.closest('[data-ms-set]'); if (!t) return;
  setPrefs({ [t.dataset.msSet]: t.checked });
});
document.addEventListener('submit', async e => {
  const f = e.target.closest && e.target.closest('[data-ms-form="repo"]'); if (!f) return;
  e.preventDefault();
  const b = f.querySelector('button'); b.disabled = true;
  try { const r = await api('/api/msrc/repos', { method: 'POST', body: JSON.stringify({ url: f.url.value.trim() }) }); toast('Added ' + r.name); X.srcs = null; await extView(true); }
  catch(err){ toast(err.message); b.disabled = false; }
});
document.addEventListener('click', async e => {
  const t = e.target.closest && e.target.closest('[data-ms],[data-msp]'); if (!t) return;
  const a = t.dataset.ms, s = X.series;
  if (t.dataset.msp) {
    const p = $('#pop'); p.hidden = true;
    const id = +t.dataset.id, c = s && s.chapters.find(c => c.id === id), all = s ? s.chapters : [];
    if (t.dataset.msp === 'select') { M.pick.start(t.dataset.id ? id : undefined); return; }
    try {
      switch (t.dataset.msp) {
        case 'read': await post({ ids: [id], read: true, series: s.id }); break;
        case 'unread': await post({ ids: [id], read: false }); break;
        case 'bm': case 'unbm': await post({ ids: [id], bookmark: t.dataset.msp === 'bm' }); break;
        case 'before': await post({ ids: all.slice(0, all.indexOf(c)).filter(x => !x.read).map(x => x.id), read: true, series: s.id }); break;
        case 'deldl': await post({ ids: [id], download: false }); break;
        case 'dlunread': await post({ ids: all.filter(x => !x.read && !x.downloaded).map(x => x.id), download: true }); toast('Downloading'); break;
        case 'dlall': await post({ ids: all.filter(x => !x.downloaded).map(x => x.id), download: true }); toast('Downloading'); break;
        case 'dlnext': { const i = s.next ? all.findIndex(x => x.id === s.next.id) : 0; await post({ ids: all.slice(Math.max(0, i), Math.max(0, i) + 5).filter(x => !x.downloaded).map(x => x.id), download: true }); toast('Downloading'); break; }
        case 'delall': if (!confirm('Delete every downloaded chapter of this series?')) return; await post({ ids: all.filter(x => x.downloaded).map(x => x.id), download: false }); break;
        case 'allread': await post({ ids: all.filter(x => !x.read).map(x => x.id), read: true, series: s.id }); break;
        case 'allunread': if (!confirm('Mark every chapter unread?')) return; await post({ ids: all.map(x => x.id), read: false }); break;
        case 'refresh': return seriesView(s.id, true);
        case 'anilist': {
          const v = prompt('AniList address', s.anilist ? s.anilist.url : ''); if (v == null) return;
          await api('/api/msrc/series/' + s.id, { method: 'PUT', body: JSON.stringify({ anilist: v.trim() }) });
          break;
        }
        default: return;
      }
    } catch(err){ toast(err.message); return; }
    if (/^dl/.test(t.dataset.msp)) await new Promise(r => setTimeout(r, 600));    // the engine's queue has them by then
    return reloadSeries();
  }
  e.preventDefault();
  try {
    if (a === 'back') { if ((C.S.navs || 0) > 1) history.back(); else location.hash = 'msrc'; }
    else if (a === 'more') { const st = X.more[t.dataset.key]; if (st && st.args) await more(st, ...st.args, t.dataset.key); }
    else if (a === 'check') { await api('/api/msrc/check', { method: 'POST' }); toast('Checking'); }
    else if (a === 'dlclear') { await api('/api/msrc/downloads', { method: 'DELETE' }); X.home = await api('/api/msrc'); drawHome(); }
    else if (a === 'follow') {
      await api('/api/msrc/series/' + s.id, { method: 'PUT', body: JSON.stringify({ follow: !s.following }) });
      s.following = !s.following; drawSeries(); X.home = null;
    }
    else if (a === 'order') { store.set('newest', t.dataset.v === 'true'); drawSeries(); }
    else if (a === 'dl') {
      const id = +t.dataset.id, st = t.dataset.state;
      if (st === 'busy') return;
      if (st === 'done') { pop(t, [{ a: 'deldl', id, label: 'Delete download' }]); return; }
      X.dl = X.dl || new Map(); X.dl.set(id, { id, state: 'queued', progress: 0, asked: Date.now() });
      const r = t.closest('.msx-ch'), c = s.chapters.find(c => c.id === id); if (r && c) r.outerHTML = chRow(c);
      try { await post({ ids: [id], download: true }); }
      catch(err){ X.dl.delete(id); const r2 = $('.msx-ch[data-ch="' + id + '"]'); if (r2 && c) r2.outerHTML = chRow(c); throw err; }
      watchDownloads();
    }
    else if (a === 'chmore') {
      const id = +t.dataset.id, c = s.chapters.find(c => c.id === id); if (!c) return;
      const i = s.chapters.indexOf(c);
      pop(t, [{ a: 'select', id, label: 'Select' }, '-']
        .concat(!c.read ? [{ a: 'read', id, label: 'Mark read' }] : [])
        .concat(c.read || c.page ? [{ a: 'unread', id, label: 'Mark unread' }] : [])
        .concat(s.chapters.slice(0, i).some(x => !x.read) ? [{ a: 'before', id, label: 'Mark the ones before read' }] : [])
        .concat([c.bookmark ? { a: 'unbm', id, label: 'Remove bookmark' } : { a: 'bm', id, label: 'Bookmark' }])
        .concat(c.downloaded ? [{ a: 'deldl', id, label: 'Delete download' }] : [])
        .concat(c.url ? ['-', { href: c.url, out: true, label: 'Open on the web' }] : []));
    }
    else if (a === 'dlmenu') pop(t, [{ a: 'dlnext', label: 'Next 5' }, { a: 'dlunread', label: 'Unread' }, { a: 'dlall', label: 'All' }].concat(s.downloaded ? ['-', { a: 'delall', label: 'Delete downloads' }] : []));
    else if (a === 'smore') {
      if (!s) return;
      pop(t, [{ a: 'refresh', label: 'Check for new chapters' }, { a: 'select', label: 'Select' }, { a: 'allread', label: 'Mark all read' }, { a: 'allunread', label: 'Mark all unread' }, '-']
        .concat(s.url ? [{ href: s.url, out: true, label: 'Open on the web' }] : [])
        .concat(s.anilist ? [{ href: s.anilist.url, out: true, label: 'AniList: ' + s.anilist.title }, { a: 'anilist', label: 'Change AniList link' }] : [{ a: 'anilist', label: 'Link to AniList' }]));
    }
    else if (a === 'ext') {
      t.disabled = true; t.textContent = t.dataset.a === 'uninstall' ? 'Removing…' : 'Installing…';
      await api('/api/msrc/extensions/' + enc(t.dataset.pkg), { method: 'POST', body: JSON.stringify({ action: t.dataset.a }) });
      X.srcs = null; X.home = null;
      const e2 = await api('/api/msrc/extensions'); X.ext.list = e2.extensions; drawExt();
    }
    else if (a === 'unrepo') { if (!confirm('Remove this repo?')) return; await api('/api/msrc/repos?url=' + enc(t.dataset.url), { method: 'DELETE' }); await extView(true); }
    else if (a === 'extrefresh') await extView(true);
    else if (a === 'lang') {
      const l = t.dataset.v, cur = X.ext.prefs.langs || [];
      await setPrefs({ langs: cur.includes(l) ? cur.filter(x => x !== l) : cur.concat(l) });
    }
  } catch(err){ toast(err.message); if (a === 'ext') drawExt(); }
});
window.addEventListener('daf-fresh', e => { if (e.detail.path === '/api/msrc' && C.S.route[0] === 'msrc' && !C.S.route[1]) { X.home = e.detail.data; drawHome(); } });

C.views.msrc = args => {
  args = (args || []).map(decodeURIComponent);
  clearTimeout(X.pollT); clearTimeout(X.dlT); X.dl = null;
  if (args[0] === 'ext') return extView();
  if (args[0] === 's' && args[1]) return browseView(args[1], args[2] === 'search' ? 'search' : args[2] === 'latest' ? 'latest' : 'popular', args[2] === 'search' ? args.slice(3).join('/') : '');
  if (args[0] === 'find' && args[1]) return findView(args.slice(1).join('/'));
  if (args[0] === 'm' && /^\d+$/.test(args[1] || '')) return seriesView(+args[1]);
  return home();
};
})();
