/* A course as a classroom (daf/classroom.py): a course's own tabs, which learn.js hands over.

   Syllabus   #learn/<id>           every lecture in order: watched, today's open with what it covers,
                                    what to read first and what comes after; About, my work, papers, final
   Notes      #learn/<id>/notes     a lecture's study notes (key ideas and terms, each with its moment),
                                    Flashcards from the terms, and my highlights and notes on it
   Readings   #learn/<id>/readings  the reading list by lecture: in Daf, free (Standard Ebooks or Gutenberg:
                                    Get, or Get the free ones), a paper's link, or Find
   Homework   #learn/<id>/homework  after each lecture three questions (checked) and a quiz; two papers
                                    and the final
   Ask is learn.js's, with Up to where I am and Make (a study guide, flashcards, a quiz) beside it. */
(() => {
const C = window.DafCore, { $, esc, api, toast, S } = C;
const K = C.Classroom = { aid: null, sum: null, open: null, lec: null, hw: null, work: {}, free: null, poll: 0, guide: null };
const enc = encodeURIComponent;
const CHECK = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
const spin = w => '<p class="lnlook"><span class="spin"></span>' + esc(w) + '</p>';
const fmt = t => { t = Math.max(0, Math.floor(t || 0)); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = t % 60; return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s).padStart(2, '0'); };
const at = (lec, t) => t == null || !lec ? '' : '<a class="crat" href="#' + esc(lec.go) + '/t:' + Math.floor(t) + '">' + fmt(t) + '</a>';
const bare = t => String(t || '').replace(/^\d+\.\s*/, '');
const here = () => S.route[0] === 'learn' && decodeURIComponent(S.route[1] || '') === K.aid;
const body = () => $('#main .lntabbody');
const readsFor = (k, n) => k.readings.filter(r => (r.lectures || []).includes(n));
const keyLec = key => { const m = /^L(\d+):/.exec(key || ''); return m ? +m[1] : null; };
const ansId = i => 'crans_' + String(K.hw).replace(/\W/g, '_') + '_' + i;
// what's being typed in an answer stays when the page is drawn again (a check coming back, a poll)
K.keep = () => { const vals = [...document.querySelectorAll('textarea.crans')].map(x => [x.id, x.value]), f = document.activeElement && document.activeElement.id;
  return () => { vals.forEach(([id, v]) => { const el = document.getElementById(id); if (el) el.value = v; }); if (f) { const el = document.getElementById(f); if (el && el.focus) el.focus(); } }; };

K.tabs = [['overview', 'Syllabus'], ['notes', 'Notes'], ['readings', 'Readings'], ['homework', 'Homework'], ['ask', 'Ask']];

// learn.js draws the band and the tabs, then this
K.body = (tab, p) => {
  if (K.aid !== p.area.id) Object.assign(K, { aid: p.area.id, sum: null, open: null, lec: null, hw: null, work: {}, free: null, guide: null });
  const k = p.course;
  if (K.lec == null) K.lec = (k.next || k.lectures[k.lectures.length - 1] || { n: 1 }).n;
  if (K.hw == null) { const w = k.lectures.filter(l => l.st === 'Done').pop(); K.hw = 'L' + (w ? w.n : K.lec) + ':homework'; }
  return '<div class="crbody" data-crtab="' + tab + '">' + ({ overview: syllabus, notes, readings, homework }[tab] || syllabus)(p) + '</div>';
};
K.after = (tab, p) => {
  if (!K.sum || tab === 'overview' || tab === 'homework') loadSum(p);
  if (tab === 'notes') loadWork(p, 'L' + K.lec + ':notes');
  if (tab === 'homework') loadWork(p, K.hw);
  if (tab === 'readings' && !K.free) loadFree(p);
};
function redraw(){ const b = body(), p = C.Learn.page(); if (!b || !p || !p.course || !b.querySelector('.crbody')) return; const tab = b.querySelector('.crbody').dataset.crtab, back = K.keep(); b.innerHTML = K.body(tab, p); back(); }
async function loadSum(p){
  try { const s = await api('/api/areas/' + enc(p.area.id) + '/class'); if (!here()) return; K.sum = s; redraw(); } catch(e){}
}
async function loadWork(p, key){
  clearTimeout(K.poll);
  try {
    const r = await api('/api/areas/' + enc(p.area.id) + '/class/' + enc(key));
    if (!here()) return;
    K.work[key] = r; redraw();
    const w = r.work, checking = w && Object.values((w.answers || {}).q || {}).some(x => x.state === 'checking');
    if (w && (w.state === 'making' || checking)) K.poll = setTimeout(() => { if (here()) loadWork(p, key); }, 3000);
    else if (w && /homework|paper|final/.test(key)) loadSum(p);
  } catch(e){ toast(e.message); }
}
async function loadFree(p){
  K.free = [];
  try { const r = await api('/api/areas/' + enc(p.area.id) + '/class-free'); if (!here()) return; K.free = r.free; redraw(); } catch(e){}
}

/* ---------- Syllabus ---------- */
function syllabus(p){
  const k = p.course, s = K.sum || { lectures: {} }, cur = k.next ? k.next.n : null, open = K.open || cur;
  const rows = k.lectures.map(l => {
    const done = l.st === 'Done', reads = readsFor(k, l.n), hw = (s.lectures[l.n] || {}).homework;
    const work = hw ? (hw.quiz ? 'Quiz ' + hw.quiz : hw.answered ? hw.answered + ' of ' + hw.of : '') : '';
    if (l.n === open) {
      return '<div class="crunit open' + (done ? ' done' : '') + '"><span class="crnum">' + (done ? CHECK : l.n) + '</span><div class="crmain">' +
        '<div class="crhead"><h3>' + esc(bare(l.title)) + '</h3><span class="mute">' + esc(l.len || '') + '</span><span class="spacer"></span><b class="crwhen">' + esc(done ? 'Watched' : l.when || '') + '</b></div>' +
        (l.about ? '<p class="crabout">' + esc(l.about) + '</p>' : '') +
        '<div class="crboxes">' + (reads.length ? '<div class="crbox"><span class="crh">Read</span>' + reads.map(r => '<span>' + (r.in ? '“' + esc(r.title) + '”' : '<i>' + esc(r.title) + '</i>') + (r.by ? ' <span class="mute">· ' + esc(r.by) + '</span>' : '') + '</span>').join('') + '</div>' : '') +
          '<div class="crbox"><span class="crh">After</span>' + (hw ? '<span>' + hw.answered + ' of ' + hw.of + ' questions</span><span>' + (hw.quiz ? 'Quiz · ' + esc(hw.quiz) : 'Quiz · 6') + '</span>' : '<span>3 questions</span><span>Quiz · 6</span>') +
          '<span>' + ((s.lectures[l.n] || {}).notes ? 'Study notes' : 'Study notes · to make') + '</span></div></div>' +
        '<div class="crbtns"><a class="btn primary" href="#' + esc(l.go) + '">' + (l.pct >= 1 && !done ? 'Continue' : done ? 'Watch again' : 'Watch') + '</a>' +
          (reads.length ? '<a class="btn" href="#learn/' + enc(p.area.id) + '/readings">Read first</a>' : '') +
          '<button class="btn" data-cr-hw="L' + l.n + ':homework">Homework</button><button class="btn" data-cr-notes="' + l.n + '">Notes</button></div></div></div>';
    }
    return '<button class="crunit' + (done ? ' done' : '') + '" data-cr-open="' + l.n + '"><span class="crnum">' + (done ? CHECK : l.n) + '</span>' +
      '<span class="crt">' + esc(bare(l.title)) + '</span><span class="crtexts">' + esc(reads.map(r => r.title).join(' · ')) + '</span>' +
      (work ? '<span class="crchip">' + esc(work) + '</span>' : '') + '<span class="crlen">' + esc(l.len || '') + '</span><span class="crwhen">' + esc(done ? '' : l.when || '') + '</span></button>';
  }).join('');
  const total = k.lectures.length, papers = s.paper_after || [Math.ceil(total / 2), total];
  const exam = k.exam ? k.exam.questions + ' questions' + (k.exam.minutes ? ' · ' + k.exam.minutes + ' min' : '') : '';
  const item = (key, name, sub) => '<button class="critem" data-cr-hw="' + key + '"><span class="crib">' + esc(name) + '</span><span class="mute tiny">' + esc(sub) + '</span></button>';
  const st = x => !x ? '' : x.state === 'making' ? 'Making…' : x.done ? 'Done' : 'Ready';
  return '<div class="crsyl"><section class="card crunits">' + rows + '</section><aside class="crside">' +
    '<section class="card crcard"><h2 class="crh">About</h2>' + (k.about ? '<p class="crdesc">' + esc(k.about) + '</p>' : p.area.goal ? '<p class="crdesc">' + esc(p.area.goal) + '</p>' : '') +
      '<div class="crfacts"><span><span>Lectures</span><b>' + total + (k.length ? ' · ' + esc(k.length) : '') + '</b></span><span><span>Texts</span><b>' + k.readings.length + '</b></span>' + (exam ? '<span><span>Final</span><b>' + esc(exam) + '</b></span>' : '') + '</div>' +
      '<div class="crlinks">' + (k.url ? '<a href="' + esc(k.url) + '" target="_blank" rel="noopener">Course page</a>' : '') + (k.syllabus ? '<a href="' + esc(k.syllabus) + '" target="_blank" rel="noopener">Syllabus</a>' : '') + '</div></section>' +
    '<section class="card crcard"><h2 class="crh">My work</h2><div class="crstats">' +
      [[s.notes || 0, 'Notes'], [s.highlights || 0, 'Highlights'], [s.answers || '—', 'Answers'], [s.quizzes || '—', 'Quizzes']].map(x => '<div><b>' + esc(x[0]) + '</b><span>' + x[1] + '</span></div>').join('') + '</div></section>' +
    '<section class="card crcard">' + item('paper:1', 'Paper 1', [st((s.papers || {})[1]), 'after lecture ' + papers[0]].filter(Boolean).join(' · ')) +
      (papers[1] !== papers[0] ? item('paper:2', 'Paper 2', [st((s.papers || {})[2]), 'after lecture ' + papers[1]].filter(Boolean).join(' · ')) : '') +
      item('final', 'Final', [st(s.final), 'after lecture ' + total].filter(Boolean).join(' · ')) + '</section></aside></div>';
}

/* ---------- Notes ---------- */
function lecNav(k, cur, attr, mark){
  return '<nav class="crnav" aria-label="Lectures">' + k.lectures.map(l => '<button class="' + (l.n === cur ? 'on' : '') + '" ' + attr + '="' + l.n + '"' + (l.n === cur ? ' aria-current="page"' : '') + '>' +
    '<span class="crn">' + l.n + '</span><span class="crnt"><b>' + esc(bare(l.title)) + '</b></span>' + (mark(l) ? '<span class="crmark">' + mark(l) + '</span>' : '') + '</button>').join('') + '</nav>';
}
function notes(p){
  const k = p.course, n = K.lec, r = K.work['L' + n + ':notes'], s = K.sum || { lectures: {} };
  const lec = k.lectures.find(l => l.n === n) || k.lectures[0];
  let main;
  if (!r) main = spin('…');
  else if (!r.transcript) main = '<p class="mute">No transcript yet</p>';
  else if (!r.work || !r.work.data && r.work.state !== 'making') main = (r.work && r.work.state === 'error' ? '<p class="mute tiny">' + esc(r.work.error || '') + '</p>' : '') + '<button class="btn primary" data-cr-make="L' + n + ':notes">Make study notes</button>';
  else if (r.work.state === 'making' && !r.work.data) main = spin('Reading the lecture…');
  else {
    const d = r.work.data, carded = d.terms.filter(t => t.card).length;
    main = '<div class="crideas"><h3>Key ideas</h3>' + d.ideas.map(i => '<div class="cridea"><span>' + esc(i.text) + '</span>' + at(lec, i.t) + '</div>').join('') + '</div>' +
      '<div class="crterms"><h3>Terms</h3><div class="crtermgrid">' + d.terms.map(t => '<div><b>' + esc(t.term) + '</b> <span>' + esc(t.def) + '</span> ' + at(lec, t.t) + '</div>').join('') + '</div></div>' +
      '<div class="crbtns">' + (carded < d.terms.length ? '<button class="btn primary" data-cr-cards="' + n + '">Flashcards · ' + (d.terms.length - carded) + '</button>' : '<span class="crchip">In Review · ' + carded + '</span>') +
      (r.work.state === 'making' ? '<span class="mute tiny">Making again…</span>' : '') + '</div>';
  }
  const mine = r ? r.mine || [] : [];
  return '<div class="crnotes">' + lecNav(k, n, 'data-cr-lec', l => (s.lectures[l.n] || {}).notes ? CHECK : '') +
    '<section class="card crmainc"><div class="crtop"><h2 class="crh">Study notes · ' + esc(bare(lec.title)) + '</h2><span class="spacer"></span>' +
      (r && r.work && r.work.data ? '<button class="btn sm" data-cr-make="L' + n + ':notes">Again</button>' : '') + '</div>' + main + '</section>' +
    '<aside class="card crmine"><div class="crtop"><h2 class="crh">Mine</h2><span class="spacer"></span><a class="btn sm" href="#' + esc(lec.go) + '">Open</a></div>' +
      (mine.length ? mine.map(h => '<div class="crhl">' + at(lec, h.t) + (h.note ? '<span class="crnote">' + esc(h.note) + '</span>' : '') + '<span class="crq">' + esc(h.text) + '</span></div>').join('') : '<p class="mute tiny">Nothing yet</p>') + '</aside></div>';
}

/* ---------- Readings ---------- */
function readings(p){
  const k = p.course, free = K.free || [], fi = new Map(free.map(f => [f.i, f]));
  const groups = [];
  k.lectures.forEach(l => { const rs = k.readings.map((r, i) => [r, i]).filter(([r]) => (r.lectures || []).includes(l.n)); if (rs.length) groups.push({ head: 'For lecture ' + l.n + ' · ' + bare(l.title), when: l.st === 'Done' ? 'Watched' : l.when || '', cur: k.next && k.next.n === l.n, rs }); });
  const rest = k.readings.map((r, i) => [r, i]).filter(([r]) => !(r.lectures || []).length);
  if (rest.length) groups.push({ head: groups.length ? 'For the course' : 'Readings', when: '', rs: rest });
  const row = ([r, i]) => {
    const b = r.book, f = fi.get(i), sub = [r.by, r.in && 'in ' + r.in, r.note && !(r.lectures || []).length ? r.note : ''].filter(Boolean).join(' · ');
    const cover = b && b.pic ? '<img class="crcover" src="' + esc(b.pic) + '" alt="" loading="lazy">' : '<span class="crcover tile"></span>';
    const state = b ? '<a class="crchip ' + (b.st === 'Done' ? 'ok' : '') + '" href="#' + esc(b.go) + '">' + esc(b.st === 'New' ? 'In Daf' : b.st) + '</a>'
      : r.url ? '<a class="btn sm" href="' + esc(r.url) + '" target="_blank" rel="noopener">Open</a>'
      : f ? '<button class="btn sm primary" data-cr-get="' + i + '">Get</button>'
      : '<button class="btn sm" data-ln-find="' + esc(r.find) + '">Find</button>';
    return '<div class="crread">' + cover + '<span class="crrt"><b>' + esc(r.title) + '</b><i>' + esc(sub) + '</i></span>' + state + '</div>';
  };
  const have = k.readings.filter(r => r.book).length, nfree = free.length, find = k.readings.length - have - nfree - k.readings.filter(r => !r.book && r.url).length;
  return '<div class="crreads"><section class="card crmainc">' + (groups.length ? groups.map(g => '<div class="crgroup"><div class="crgh"><h2 class="crh' + (g.cur ? ' now' : '') + '">' + esc(g.head) + '</h2><span class="mute tiny">' + esc(g.when) + '</span></div>' + g.rs.map(row).join('') + '</div>').join('') : '<p class="mute">No reading list</p>') + '</section>' +
    '<aside class="crside"><section class="card crcard"><h2 class="crh">All ' + k.readings.length + '</h2><div class="crstats three"><div><b>' + have + '</b><span>In Daf</span></div><div><b>' + (K.free ? nfree : '…') + '</b><span>Free</span></div><div><b>' + Math.max(0, find) + '</b><span>To find</span></div></div>' +
      (nfree ? '<button class="btn primary wide" data-cr-getall>Get the free ones</button>' : '') + '</section></aside></div>';
}

/* ---------- Homework ---------- */
function homework(p){
  const k = p.course, s = K.sum || { lectures: {}, papers: {} }, key = K.hw, r = K.work[key];
  const total = k.lectures.length, papers = s.paper_after || [Math.ceil(total / 2), total];
  const nav = '<nav class="crnav" aria-label="Homework">' + k.lectures.map(l => {
      const hw = (s.lectures[l.n] || {}).homework, k2 = 'L' + l.n + ':homework';
      const sub = hw ? [hw.answered + ' of ' + hw.of, hw.quiz ? 'quiz ' + hw.quiz : ''].filter(Boolean).join(' · ') : l.st === 'Done' ? 'To make' : l.when || '';
      return '<button class="' + (key === k2 ? 'on' : '') + '" data-cr-hw="' + k2 + '"><span class="crn">' + l.n + '</span><span class="crnt"><b>' + esc(bare(l.title)) + '</b><i>' + esc(sub) + '</i></span></button>'; }).join('') +
    [['paper:1', 'Paper 1', 'after lecture ' + papers[0]], ...(papers[1] !== papers[0] ? [['paper:2', 'Paper 2', 'after lecture ' + papers[1]]] : []), ['final', 'Final', 'after lecture ' + total]].map(x =>
      '<button class="' + (key === x[0] ? 'on' : '') + '" data-cr-hw="' + x[0] + '"><span class="crn"></span><span class="crnt"><b>' + x[1] + '</b><i>' + esc(x[2]) + '</i></span></button>').join('') + '</nav>';
  const n = keyLec(key), lec = n ? k.lectures.find(l => l.n === n) : null;
  const title = n ? 'After lecture ' + n + ' · ' + bare(lec ? lec.title : '') : key === 'final' ? 'Final' : 'Paper ' + key.slice(-1);
  let main;
  const w = r && r.work;
  if (!r) main = spin('…');
  else if (n && !r.transcript) main = '<p class="mute">No transcript yet</p>';
  else if (!w || (!w.data && w.state !== 'making')) main = (w && w.state === 'error' ? '<p class="mute tiny">' + esc(w.error || '') + '</p>' : '') + '<button class="btn primary" data-cr-make="' + esc(key) + '">' + (key === 'final' ? 'Make the final' : n ? 'Make the homework' : 'Make the paper') + '</button>';
  else if (!w.data) main = spin(n ? 'Reading the lecture…' : 'Writing it…');
  else main = (w.data.questions ? questionsHTML(w, lec) : '') + (w.data.prompt ? paperHTML(w) : '') + (w.data.quiz ? quizHTML(key, w, lec, k) : '');
  return '<div class="crhw">' + nav + '<section class="card crmainc"><div class="crtop"><h2 class="crh">' + esc(title) + '</h2><span class="spacer"></span>' +
    (w && w.data ? '<button class="btn sm" data-cr-make="' + esc(key) + '">Again</button>' : '') + '</div>' + main + '</section></div>';
}
const VERDICT = { good: 'Good', almost: 'Almost', 'not yet': 'Not yet' };
function checked(a, lec){
  if (!a) return '';
  if (a.state === 'checking') return spin('Checking…');
  if (a.state === 'error') return '<p class="mute tiny">' + esc(a.error || '') + '</p>';
  if (!a.verdict) return '';
  return '<div class="crfb"><span class="crv ' + a.verdict.replace(' ', '') + '">' + VERDICT[a.verdict] + '</span><span>' + esc(a.feedback || '') + '</span>' + at(lec, a.t) + '</div>';
}
function questionsHTML(w, lec){
  const got = (w.answers || {}).q || {};
  return '<div class="crqs">' + w.data.questions.map((q, i) => {
    const a = got[i];
    return '<article class="crqa"><h3>' + (i + 1) + '. ' + esc(q.q) + '</h3>' +
      '<label class="lnhide" for="' + ansId(i) + '">Answer ' + (i + 1) + '</label><textarea class="field crans" id="' + ansId(i) + '" rows="3">' + esc(a ? a.text : '') + '</textarea>' +
      '<div class="crbtns"><button class="btn sm primary" data-cr-ans="' + i + '"' + (a && a.state === 'checking' ? ' disabled' : '') + '>Check</button>' + at(lec, q.t) + '</div>' + checked(a, lec) + '</article>';
  }).join('') + '</div>';
}
function paperHTML(w){
  const a = ((w.answers || {}).q || {})[0];
  return '<article class="crqa crpaper"><h3>' + esc(w.data.prompt) + '</h3><p class="mute tiny">' + w.data.words + ' words · lectures ' + esc((w.data.uses || []).join(', ')) + '</p>' +
    '<label class="lnhide" for="' + ansId(0) + '">Paper</label><textarea class="field crans crpaperans" id="' + ansId(0) + '" rows="14">' + esc(a ? a.text : '') + '</textarea>' +
    '<div class="crbtns"><button class="btn sm primary" data-cr-ans="0"' + (a && a.state === 'checking' ? ' disabled' : '') + '>Check</button><span class="mute tiny" id="crwords">' + (a ? a.text.split(/\s+/).filter(Boolean).length : 0) + ' words</span></div>' + checked(a, null) + '</article>';
}
function quizHTML(key, w, lec, k){
  const picks = (w.answers || {}).quiz || {}, quiz = w.data.quiz, done = Object.keys(picks).length;
  const right = quiz.filter((q, i) => picks[i] === q.answer).length;
  return '<div class="crquiz"><div class="crtop"><h3>Quiz</h3><span class="spacer"></span>' + (done ? '<b class="crscore">' + right + ' of ' + done + '</b>' : '') +
    (keyLec(key) ? '<button class="btn sm" data-cr-newquiz>New quiz</button>' : '') + '</div>' + quiz.map((q, i) => {
      const pick = picks[i], l = q.lecture ? k.lectures.find(x => x.n === q.lecture) : lec;
      return '<div class="crmc"><p class="crmcq">' + (i + 1) + '. ' + esc(q.q) + '</p><div class="crops">' + q.options.map((o, j) =>
        '<button data-cr-pick="' + i + ':' + j + '"' + (pick != null ? ' disabled class="' + (j === q.answer ? 'right' : j === pick ? 'wrong' : '') + '"' : '') + '>' + esc(o) + '</button>').join('') + '</div>' +
        (pick != null ? '<p class="crwhy">' + esc(q.why || '') + ' ' + at(l, q.t) + '</p>' : '') + '</div>';
    }).join('') + '</div>';
}

/* ---------- Ask's extras: Up to where I am, and Make ---------- */
K.askExtras = (p, upto) => {
  const k = p.course, cur = k.next ? k.next.n : k.lectures.length;
  return '<section class="card crmake"><div class="lnseg crupto"><button class="' + (upto ? 'on' : '') + '" data-ln-upto="1">Up to where I am</button><button class="' + (upto ? '' : 'on') + '" data-ln-upto="0">All lectures</button></div>' +
    '<div class="crtop"><h2 class="crh">Make</h2></div><div class="crmakes">' +
    '<button data-cr-guide><b>Study guide</b><span>Lectures 1–' + cur + '</span></button>' +
    '<button data-cr-allcards><b>Flashcards</b><span>To Review</span></button>' +
    '<button data-cr-mixquiz><b>Quiz</b><span>10 questions</span></button></div></section>';
};
K.upto = p => { const k = p.course, cur = k.next ? k.next.n : k.lectures.length; return k.lectures.filter(l => l.n > cur).map(l => l.ref); };

async function guide(p){
  const k = p.course, cur = k.next ? k.next.n : k.lectures.length, parts = [];
  for (const l of k.lectures.filter(x => x.n <= cur)) {
    try { const r = await api('/api/areas/' + enc(p.area.id) + '/class/' + enc('L' + l.n + ':notes')); if (r.work && r.work.data) parts.push([l, r.work.data]); } catch(e){}
  }
  sheet('<h2>Study guide</h2>' + (parts.length ? parts.map(([l, d]) => '<h3>' + l.n + '. ' + esc(bare(l.title)) + '</h3><ul>' + d.ideas.map(i => '<li>' + esc(i.text) + ' ' + at(l, i.t) + '</li>').join('') + '</ul>' +
    (d.terms.length ? '<p class="crgterms">' + d.terms.map(t => '<b>' + esc(t.term) + '</b> ' + esc(t.def)).join(' · ') + '</p>' : '')).join('') : '<p class="mute">No study notes yet</p>') +
    '<div class="lnbtns"><span class="spacer"></span><button class="btn" data-act="close">Close</button></div>');
}
async function mixQuiz(p){
  const k = p.course, cur = k.next ? k.next.n : k.lectures.length, pool = [];
  for (const l of k.lectures.filter(x => x.n <= cur)) {
    try { const r = await api('/api/areas/' + enc(p.area.id) + '/class/' + enc('L' + l.n + ':homework')); if (r.work && r.work.data) r.work.data.quiz.forEach(q => pool.push(Object.assign({ lec: l }, q))); } catch(e){}
  }
  if (!pool.length) { toast('No quizzes yet'); return; }
  K.mix = pool.sort(() => Math.random() - 0.5).slice(0, 10).map(q => Object.assign(q, { pick: null }));
  drawMix();
}
function drawMix(){
  const qs = K.mix, done = qs.filter(q => q.pick != null).length, right = qs.filter(q => q.pick === q.answer).length;
  sheet('<div class="crtop"><h2>Quiz</h2><span class="spacer"></span>' + (done ? '<b class="crscore">' + right + ' of ' + done + '</b>' : '') + '</div><div class="crquiz">' + qs.map((q, i) =>
    '<div class="crmc"><p class="crmcq">' + (i + 1) + '. ' + esc(q.q) + ' <span class="mute tiny">· ' + q.lec.n + '</span></p><div class="crops">' + q.options.map((o, j) =>
      '<button data-cr-mix="' + i + ':' + j + '"' + (q.pick != null ? ' disabled class="' + (j === q.answer ? 'right' : j === q.pick ? 'wrong' : '') + '"' : '') + '>' + esc(o) + '</button>').join('') + '</div>' +
      (q.pick != null ? '<p class="crwhy">' + esc(q.why || '') + ' ' + at(q.lec, q.t) + '</p>' : '') + '</div>').join('') + '</div>' +
    '<div class="lnbtns"><span class="spacer"></span><button class="btn" data-act="close">Close</button></div>', true);
}
function sheet(html, keep){
  const m = $('#modal'), top = keep && !m.hidden ? m.scrollTop : 0;
  $('#scrim').hidden = false; m.hidden = false; m.classList.add('wide'); m.innerHTML = '<div class="crsheet">' + html + '</div>'; m.scrollTop = top;
}

/* ---------- clicks ---------- */
document.addEventListener('click', async e => {
  const t = e.target.closest && e.target.closest('[data-cr-open],[data-cr-hw],[data-cr-notes],[data-cr-lec],[data-cr-make],[data-cr-cards],[data-cr-get],[data-cr-getall],[data-cr-ans],[data-cr-pick],[data-cr-newquiz],[data-cr-guide],[data-cr-allcards],[data-cr-mixquiz],[data-cr-mix]');
  if (!t) return;
  const d = t.dataset, p = C.Learn.page(); if (!p || !p.course) return;
  const base = '/api/areas/' + enc(p.area.id) + '/class/';
  try {
    if (d.crOpen) { K.open = +d.crOpen; redraw(); }
    else if (d.crHw) { K.hw = d.crHw; if (!/\/homework$/.test(location.hash)) location.hash = 'learn/' + enc(p.area.id) + '/homework'; else { redraw(); loadWork(p, K.hw); } }
    else if (d.crNotes) { K.lec = +d.crNotes; location.hash = 'learn/' + enc(p.area.id) + '/notes'; }
    else if (d.crLec) { K.lec = +d.crLec; redraw(); loadWork(p, 'L' + K.lec + ':notes'); }
    else if (d.crMake) { t.disabled = true; const r = await api(base + enc(d.crMake), { method: 'POST', body: JSON.stringify({ make: true }) }); K.work[d.crMake] = Object.assign(K.work[d.crMake] || {}, { work: r.work }); redraw(); loadWork(p, d.crMake); }
    else if (d.crCards) { t.disabled = true; const r = await api(base + enc('L' + d.crCards + ':notes'), { method: 'POST', body: JSON.stringify({ cards: true }) }); toast(r.made + ' in Review'); loadWork(p, 'L' + d.crCards + ':notes'); }
    else if (d.crAns != null) {
      const box = document.getElementById(ansId(d.crAns)), text = box ? box.value.trim() : ''; if (!text) { if (box) box.focus(); return; }
      t.disabled = true; const r = await api(base + enc(K.hw), { method: 'POST', body: JSON.stringify({ answer: +d.crAns, text }) });
      K.work[K.hw].work = r.work; redraw(); loadWork(p, K.hw);
    }
    else if (d.crPick) {
      const [i, j] = d.crPick.split(':').map(Number), r = await api(base + enc(K.hw), { method: 'POST', body: JSON.stringify({ quiz: i, choice: j }) });
      const w = K.work[K.hw].work; w.answers = w.answers || {}; (w.answers.quiz = w.answers.quiz || {})[i] = r.chosen; redraw(); loadSum(p);
    }
    else if (d.crNewquiz != null) { t.disabled = true; t.textContent = 'Making…'; const r = await api(base + enc(K.hw), { method: 'POST', body: JSON.stringify({ new_quiz: true }) }); K.work[K.hw].work = r.work; redraw(); }
    else if (d.crGet) { const f = (K.free || []).find(x => x.i === +d.crGet); if (!f) return; t.disabled = true; t.textContent = 'Getting…'; await getFree(f); t.textContent = 'Coming'; }
    else if (d.crGetall != null) { t.disabled = true; let n = 0; for (const f of K.free || []) { try { await getFree(f); n++; } catch(err){} } toast(n + ' on the way to Books'); }
    else if (d.crGuide != null) guide(p);
    else if (d.crMixquiz != null) mixQuiz(p);
    else if (d.crMix) { const [i, j] = d.crMix.split(':').map(Number); if (K.mix && K.mix[i].pick == null) { K.mix[i].pick = j; drawMix(); } }
    else if (d.crAllcards != null) {
      t.disabled = true; let n = 0;
      for (const l of p.course.lectures) { try { const r = await api(base + enc('L' + l.n + ':notes'), { method: 'POST', body: JSON.stringify({ cards: true }) }); n += r.made; } catch(err){} }
      toast(n ? n + ' in Review' : 'No new terms'); t.disabled = false;
    }
  } catch(err){ toast(err.message); t.disabled = false; }
});
async function getFree(f){
  try { await api('/api/free/add', { method: 'POST', body: JSON.stringify({ source: f.source, id: f.id, title: f.title, author: f.author }) }); }
  catch(e){ if (!/already|have it/i.test(e.message)) throw e; }
}
// a paper's words, counted as it's written
document.addEventListener('input', e => { if (e.target.classList && e.target.classList.contains('crpaperans') && $('#crwords')) $('#crwords').textContent = e.target.value.split(/\s+/).filter(Boolean).length + ' words'; });
})();
