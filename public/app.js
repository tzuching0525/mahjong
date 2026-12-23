'use strict';
/* 麻將 PvP client.  All game rules live on the server; this file only renders
 * the view the server sends and forwards clicks as actions. */

const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => Number(n).toLocaleString('en-US');
const safeJSON = s => { try { return JSON.parse(s) || {}; } catch { return {}; } };

const WIND = ['東', '南', '西', '北'];
const NUM_CN = '一二三四五六七八九';
const HONOR = ['東', '南', '西', '北', '白', '發', '中'];
const FLOWER = ['春', '夏', '秋', '冬', '梅', '蘭', '竹', '菊'];
const SUIT_CN = { m: '萬', p: '筒', s: '條' };
const VARIANTS = {
  jp4: { label: '日本麻將・四人', desc: '立直、役、翻符計分', family: 'jp' },
  jp3: { label: '日本麻將・三人', desc: '無 2～8 萬・拔北・不能吃', family: 'jp' },
  tw4: { label: '台灣麻將・十六張', desc: '16 張・花牌・台數計分', family: 'tw' },
};
const LENGTHS = {
  jp: [['one', '單局（試玩）'], ['east', '東風戰'], ['south', '半莊戰']],
  tw: [['one', '單局（試玩）'], ['east', '一圈（東風）'], ['south', '兩圈'], ['full', '一將（四圈）']],
};
const TIMERS = [[0, '不限時'], [15, '每步 15 秒'], [30, '每步 30 秒'], [60, '每步 60 秒']];

const S = {
  room: null, token: null, data: null, es: null, info: null,
  sel: null, riichiMode: false, busy: false, wasMyTurn: false,
  seenSeq: null, autoKey: null, soundKey: null, actionsKey: null, logKey: null,
  modalKey: null, modalId: null, modalHidden: false, rulesKey: null,
  deadlineAt: null, tableSize: 600, logOpen: false, phone: false,
  prefs: Object.assign({ autoWin: false, noCall: false, sound: true, nums: false }, safeJSON(localStorage.getItem('mj_prefs'))),
  rules: { variant: 'jp4', options: { length: 'east', timer: 0, red: true, base: 300, tai: 100 } },
};

/* ------------------------------------------------------------------ tiles */
function tileName(t) {
  const n = +t[0], s = t[1];
  if (s === 'z') return HONOR[n - 1];
  if (s === 'f') return FLOWER[n - 1];
  return (n === 0 ? '赤五' : NUM_CN[n - 1]) + SUIT_CN[s];
}
const kindCode = t => (t && t[0] === '0') ? '5' + t[1] : t;

function tileHTML(t, cls = '', attrs = '') {
  if (!t) return `<div class="tile back ${cls}" ${attrs}></div>`;
  const num = (t[1] === 'p' || t[1] === 's') ? ` data-n="${kindCode(t)[0]}"` : '';
  return `<div class="tile ${cls}" data-k="${kindCode(t)}"${num} ${attrs}><img src="${TileArt.face(t)}" alt="${tileName(t)}" draggable="false"></div>`;
}
const sideHTML = (t, cls = '') => `<div class="side">${tileHTML(t, cls)}</div>`;

function meldHTML(m) {
  if (m.type === 'ankan') {
    return `<div class="meld">${m.tiles.map((t, i) => (i === 0 || i === 3) ? tileHTML(null) : tileHTML(t)).join('')}</div>`;
  }
  return `<div class="meld">${m.tiles.map((t, i) => {
    if (i !== m.side) return tileHTML(t);
    if (m.type === 'kakan') return `<div class="kstack">${sideHTML(m.added)}${sideHTML(t)}</div>`;
    return sideHTML(t);
  }).join('')}</div>`;
}

/* ------------------------------------------------------------------ net */
async function api(path, body) {
  let r, j;
  try {
    r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    j = await r.json();
  } catch {
    throw new Error('連不到伺服器');
  }
  if (!r.ok || j.error) throw new Error(j.error || '發生錯誤');
  return j;
}

async function act(action) {
  try {
    await api('/api/action', { room: S.room, token: S.token, action });
  } catch (e) {
    toast(e.message);
  }
}

function saveSession(room, token) {
  S.room = room; S.token = token;
  sessionStorage.setItem('mj_session', JSON.stringify({ room, token }));
  history.replaceState(null, '', '/?room=' + room);
}

function clearSession(msg) {
  sessionStorage.removeItem('mj_session');
  stopNet();
  Object.assign(S, { room: null, token: null, data: null, seenSeq: null, sel: null, riichiMode: false, rulesKey: null });
  history.replaceState(null, '', '/');
  hideModal();
  showScreen('home');
  if (msg) toast(msg);
}

/* Updates arrive over Server-Sent Events. Some proxies hold SSE back (Cloudflare quick
   tunnels do), so when nothing arrives in a few seconds we switch to long-polling. */
function seatQuery() {
  return `room=${encodeURIComponent(S.room)}&token=${encodeURIComponent(S.token)}`;
}

function stopNet() {
  if (S.es) { S.es.close(); S.es = null; }
  S.pollId = (S.pollId || 0) + 1;   // ends a running poll loop
}

function onState(d) {
  S.data = d;
  $('#tb-conn').textContent = '';
  render();
}

function connect() {
  stopNet();
  if (S.usePoll) return pollLoop();
  const es = new EventSource('/api/stream?' + seatQuery());
  S.es = es;
  let got = false;
  const watchdog = setTimeout(() => {
    if (!got && S.es === es) { S.usePoll = true; connect(); }
  }, 6000);
  es.onmessage = ev => {
    got = true;
    clearTimeout(watchdog);
    onState(JSON.parse(ev.data));
  };
  es.addEventListener('kicked', () => clearSession('你已離開房間'));
  es.onerror = async () => {
    $('#tb-conn').textContent = '連線中斷，重新連線中…';
    if (es.readyState !== EventSource.CLOSED) return;   // browser keeps retrying by itself
    clearTimeout(watchdog);
    if (!got) S.usePoll = true;
    try {
      const r = await fetch('/api/state?' + seatQuery());
      if (r.status === 404 || r.status === 403) {
        const j = await r.json().catch(() => ({}));
        return clearSession(j.error || '房間不存在了');
      }
    } catch { /* server down: retry below */ }
    setTimeout(() => { if (S.es === es) connect(); }, 2000);
  };
}

async function pollLoop() {
  const id = S.pollId;
  let v = -1;
  while (S.pollId === id) {
    try {
      const r = await fetch(`/api/poll?${seatQuery()}&v=${v}`, { cache: 'no-store' });
      if (S.pollId !== id) return;
      if (r.status === 404 || r.status === 403) {
        const j = await r.json().catch(() => ({}));
        return clearSession(j.error || '房間不存在了');
      }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const j = await r.json();
      if (S.pollId !== id) return;
      if (j.kicked) return clearSession('你已離開房間');
      if (!j.same) { v = j.version; onState(j); }
    } catch {
      if (S.pollId !== id) return;
      $('#tb-conn').textContent = '連線中斷，重新連線中…';
      await new Promise(res => setTimeout(res, 2000));
    }
  }
}

function loadInfo() {
  return fetch('/api/info').then(r => r.json()).then(j => {
    S.info = j;
    renderInvite();
    if (j.tunnel === 'starting') setTimeout(loadInfo, 3000);   // wait for the public address
  }).catch(() => {});
}

/* ------------------------------------------------------------------ ui helpers */
function showScreen(name) {
  for (const s of ['home', 'lobby', 'game']) $('#screen-' + s).classList.toggle('hidden', s !== name);
  checkRotate();
}

let toastTimer = null;
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
}

function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  const ta = document.createElement('textarea');
  ta.value = text;
  document.body.appendChild(ta);
  ta.select();
  document.execCommand('copy');
  ta.remove();
  return Promise.resolve();
}

function isPrivateHost(h) {
  return ['localhost', '127.0.0.1', '[::1]'].includes(h) ||
    /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(h);
}

function inviteLink(room) {
  const info = S.info || {};
  let base = location.origin + '/';
  if (info.public) base = info.public;
  else if (['localhost', '127.0.0.1', '[::1]'].includes(location.hostname) && info.lan && info.lan.length) base = info.lan[0];
  return base + '?room=' + room;
}

function renderInvite() {
  if (!S.room) return;
  const link = inviteLink(S.room);
  $('#lb-link').textContent = link;
  const info = S.info || {};
  let host = '';
  try { host = new URL(link).hostname; } catch { /* keep empty */ }
  const el = $('#lb-reach');
  if (!isPrivateHost(host)) {
    el.textContent = '✓ 外網連結：不同網路的朋友也能加入';
    el.className = 'reach ok';
  } else if (info.tunnel === 'starting') {
    el.textContent = '外網通道建立中（最多約 2 分鐘），好了連結會自動換成外網網址…';
    el.className = 'reach';
  } else if (info.tunnel === 'failed') {
    el.textContent = '外網通道沒有建立成功，目前只有同一個 Wi-Fi／區網的人能加入（說明請看伺服器視窗）。';
    el.className = 'reach warn';
  } else {
    el.textContent = '只有同一個 Wi-Fi／區網的人能加入。要給外面的朋友，請改用 start-online.bat 啟動。';
    el.className = 'reach warn';
  }
}

let audioCtx = null;
function beep(twice) {
  if (!S.prefs.sound || !audioCtx) return;
  const tone = (f, at) => {
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = 'sine'; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, audioCtx.currentTime + at);
    g.gain.exponentialRampToValueAtTime(0.18, audioCtx.currentTime + at + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + at + 0.16);
    o.connect(g).connect(audioCtx.destination);
    o.start(audioCtx.currentTime + at); o.stop(audioCtx.currentTime + at + 0.18);
  };
  tone(740, 0);
  if (twice) tone(990, 0.12);
}

function getName() {
  const name = $('#in-name').value.trim();
  if (!name) { toast('請先輸入暱稱'); $('#in-name').focus(); return null; }
  localStorage.setItem('mj_name', name);
  return name;
}

/* ------------------------------------------------------------------ rules form */
function rulesFormHTML(r) {
  const fam = VARIANTS[r.variant].family;
  const sel = (key, list, val) => `<select data-opt="${key}">${list.map(([v, l]) =>
    `<option value="${v}" ${String(v) === String(val) ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  const row = (label, inner) => `<div class="rule-row"><label>${label}</label>${inner}</div>`;
  let h = '<div class="variant-cards">';
  for (const [k, v] of Object.entries(VARIANTS)) {
    h += `<div class="vcard ${k === r.variant ? 'on' : ''}" data-variant="${k}"><b>${v.label}</b><span>${v.desc}</span></div>`;
  }
  h += '</div>';
  h += row('局數', sel('length', LENGTHS[fam], r.options.length));
  h += row('思考時間', sel('timer', TIMERS, r.options.timer));
  if (fam === 'jp') {
    h += row('赤寶牌', `<input type="checkbox" data-opt="red" ${r.options.red ? 'checked' : ''}>`);
  } else {
    h += row('底／每台', `<div class="pair"><input type="number" data-opt="base" min="0" step="10" value="${r.options.base}">` +
      `<span>／</span><input type="number" data-opt="tai" min="0" step="10" value="${r.options.tai}"></div>`);
  }
  return h;
}

function bindRulesForm(el, onChange) {
  el.addEventListener('click', e => {
    const v = e.target.closest('[data-variant]');
    if (!v || v.dataset.variant === S.rules.variant) return;
    S.rules.variant = v.dataset.variant;
    const fam = VARIANTS[S.rules.variant].family;
    if (!LENGTHS[fam].some(([k]) => k === S.rules.options.length)) S.rules.options.length = 'east';
    onChange();
  });
  el.addEventListener('change', e => {
    const f = e.target.closest('[data-opt]');
    if (!f) return;
    const k = f.dataset.opt;
    S.rules.options[k] = f.type === 'checkbox' ? f.checked : (k === 'length' ? f.value : Number(f.value) || 0);
    onChange();
  });
}

function rulesSummaryHTML(d) {
  const o = d.options, fam = VARIANTS[d.variant].family;
  const chips = [d.variant_label, d.length_label, TIMERS.find(t => t[0] === o.timer)?.[1] || `每步 ${o.timer} 秒`];
  if (fam === 'jp') chips.push(o.red ? '有赤寶牌' : '無赤寶牌');
  else chips.push(`底 ${o.base}／每台 ${o.tai}`);
  return `<div class="rules-summary">${chips.map(c => `<span class="chip">${esc(c)}</span>`).join('')}</div>`;
}

/* ------------------------------------------------------------------ render */
function render() {
  const d = S.data;
  if (!d) return;
  if (!d.game) { hideModal(); renderLobby(d); } else renderGame(d);
}

function renderLobby(d) {
  showScreen('lobby');
  S.seenSeq = null;
  $('#lb-code').textContent = d.room;
  renderInvite();
  let h = '';
  for (let i = 0; i < d.capacity; i++) {
    const m = d.members[i];
    if (!m) { h += '<div class="seat empty">等待玩家加入…</div>'; continue; }
    h += `<div class="seat"><span class="dot ${m.online ? '' : 'off'}"></span><span class="nm">${esc(m.name)}</span>` +
      (m.host ? '<span class="tag">房主</span>' : '') + (i === d.me ? '<span class="tag">你</span>' : '') +
      (d.is_host && i !== d.me ? `<button class="btn kick" data-kick="${i}">請離開</button>` : '') + '</div>';
  }
  $('#lb-seats').innerHTML = h;

  const rkey = JSON.stringify([d.variant, d.options, d.is_host]);
  const rulesEl = $('#lb-rules');
  if (rkey !== S.rulesKey && !(rulesEl.contains(document.activeElement) && document.activeElement.type === 'number')) {
    S.rulesKey = rkey;
    if (d.is_host) {
      S.rules = { variant: d.variant, options: { ...d.options } };
      rulesEl.innerHTML = rulesFormHTML(S.rules);
    } else {
      rulesEl.innerHTML = rulesSummaryHTML(d);
    }
  }
  const full = d.members.length === d.capacity;
  let a = '';
  if (d.is_host) {
    a += `<button class="btn primary" data-start ${full ? '' : 'disabled'}>開始遊戲</button>`;
    a += `<span class="muted">${full ? '人到齊了！' : `還差 ${d.capacity - d.members.length} 人。把房號或連結傳給朋友。`}</span>`;
  } else {
    a += `<span class="muted">${full ? '等待房主開始遊戲…' : `等待其他玩家加入（還差 ${d.capacity - d.members.length} 人）…`}</span>`;
  }
  a += '<button class="btn ghost" data-leave style="margin-left:auto">離開房間</button>';
  $('#lb-actions').innerHTML = a;
  renderChat($('#lb-chat'), d.chat);
}

function renderChat(el, chat) {
  const html = (chat || []).map(m => `<div class="msg"><b>${esc(m.name)}</b>${esc(m.text)}</div>`).join('') ||
    '<div class="muted small">還沒有訊息</div>';
  if (el.innerHTML !== html) {
    el.innerHTML = html;
    el.scrollTop = el.scrollHeight;
  }
}

function posOf(g, seat) {
  const rel = (seat - g.me + g.n) % g.n;
  return g.n === 4 ? ['bottom', 'right', 'top', 'left'][rel] : ['bottom', 'right', 'left'][rel];
}

/* Phones in landscape: short and wide. The table takes the full height above the hand and
   only as much width as it needs; the strips left and right of it hold the menu, my status,
   hints and the call buttons. Everything else (tablets, computers) keeps the square table. */
function isPhone() {
  return window.innerHeight <= 500 && window.innerWidth > window.innerHeight;
}

function safeInsets() {
  let p = $('#safe-probe');
  if (!p) {
    p = document.createElement('div');
    p.id = 'safe-probe';
    p.style.cssText = 'position:fixed;visibility:hidden;pointer-events:none;' +
      'padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)';
    document.body.appendChild(p);
  }
  const cs = getComputedStyle(p);
  return { l: parseFloat(cs.paddingLeft) || 0, r: parseFloat(cs.paddingRight) || 0, b: parseFloat(cs.paddingBottom) || 0 };
}

function handUnits(g) {
  if (!g) return 16;
  const me = g.players[g.me];
  let units = g.hand.length + (g.drawn ? 1.35 : 0) + 0.6;
  for (const m of me.melds) units += 0.78 * (m.tiles.length + (m.side >= 0 ? 0.37 : 0)) + 0.35;
  return units + me.flowers.length * 0.62 + (me.kita ? 1.2 : 0) + (me.melds.length ? 0.4 : 0);
}

function setVars(vars) {
  const st = document.documentElement.style;
  for (const [k, v] of Object.entries(vars)) st.setProperty('--' + k, typeof v === 'number' ? v + 'px' : v);
}

function layout() {
  const d = S.data, g = d && d.game;
  const W = window.innerWidth, H = window.innerHeight;
  S.phone = isPhone();
  document.body.classList.toggle('phone', S.phone);
  if (S.phone) return layoutPhone(g, W, H);
  const topH = H < 520 ? 38 : 44;
  let hw = Math.min(58, (W - 16) / handUnits(g), H * 0.085);
  hw = Math.max(16, hw);
  const handH = Math.round(hw * 1.367 * 1.3 + 40);
  let size = Math.min((H - topH - handH - 6) / 0.93, W - 16);
  size = Math.max(240, Math.floor(size));
  const fam = g ? g.family : 'jp';
  const pw = size * (fam === 'tw' ? 0.041 : 0.05);
  const C = pw * (fam === 'tw' ? 8 : 6);
  const tagH = C * 0.17;
  setVars({
    topH, S: size, C, pw, ow: size * 0.034, hw, tagH, handH, overlap: Math.round(size * 0.07),
    TW: size, TH: size, CX: C, CY: C, pondW: C, pgap: size * 0.02, rOff: -tagH - size * 0.016,
    panelW: 0, safeL: 0, safeR: 0, safeB: 0,
  });
  S.tableSize = size;
  S.ohandFit = { top: size * 0.72, side: size * 0.72, cap: size * 0.034 };
  S.wideLog = (W - size) / 2 > 270 && H >= 560;
}

function layoutPhone(g, W, H) {
  const ins = safeInsets();
  const fam = g ? g.family : 'jp';
  const cols = fam === 'tw' ? 8 : 6;
  // my hand: as big as the width allows, but keep most of the height for the table
  let hw = Math.min((W - ins.l - ins.r - 12) / handUnits(g), Math.max(30, Math.min(46, H * 0.125)));
  hw = Math.max(20, hw);
  const padB = Math.round(ins.b * 0.5 + 4);
  const handH = Math.round(hw * 1.367 * 1.075 + padB + 6);
  const TH = Math.max(160, H - handH - 4);
  // ponds: rows of 6 (jp) / 8 (tw); grow a row only when someone needs it
  let rows = 3;
  if (g) for (const p of g.players) rows = Math.max(rows, Math.ceil(p.discards.length / cols));
  const tagH = 15;
  const CY = 2 * tagH + 38;
  const pitch = 1.367 * 1.075;                         // pond row height, in tile widths
  let pw = (TH - CY - 8) / (2 * (0.45 + rows * pitch) + 1.35);
  pw = Math.max(11, Math.min(26, pw));
  const CX = Math.max(160, 7.5 * pw);
  const reach = CX / 2 + pw * (0.45 + rows * pitch + 1.35); // center -> outer edge of a side seat
  const minPanel = 150;
  const TW = Math.floor(Math.min(2 * reach + 8, W - ins.l - ins.r - 2 * minPanel));
  const panelW = (W - TW) / 2;
  const fontS = Math.max(420, Math.min(560, H * 1.3)); // --S only scales text and small details here
  setVars({
    topH: 0, S: fontS, C: CX, pw, ow: pw * 0.75, hw, tagH, handH, overlap: 0,
    TW, TH, CX, CY, pondW: cols * pw, pgap: Math.max(8, pw * 0.45), rOff: 1,
    panelW, safeL: ins.l, safeR: ins.r, safeB: padB,
  });
  S.tableSize = Math.min(TW, TH);
  // opponents' hands must leave room for the name badges in the table corners
  S.ohandFit = { top: TW - 2 * 86, side: TH - 2 * 46, cap: pw * 0.8 };
  S.wideLog = false;
}

function validateSelection(g) {
  const o = g.options;
  const myTurn = !!(o && o.kind === 'turn');
  if (myTurn && !S.wasMyTurn) { S.sel = null; S.riichiMode = false; }
  S.wasMyTurn = myTurn;
  if (S.sel) {
    const t = S.sel.key === 'd' ? g.drawn : g.hand[+S.sel.key.slice(1)];
    if (t !== S.sel.t) S.sel = null;
  }
  if (S.riichiMode && !(myTurn && o.riichi)) S.riichiMode = false;
}

function renderGame(d) {
  const g = d.game;
  showScreen('game');
  $('#tb-code').textContent = d.room;
  $('#tb-variant').textContent = `${d.variant_label}・${d.length_label}`;
  validateSelection(g);
  layout();
  renderTable(d, g);
  renderHand(d, g);
  renderStatus(d, g);
  renderActions(d, g);
  renderHint(g);
  renderLog(d, g);
  applyMatches();
  renderModal(d, g);
  handleEvents(g);
  handleAuto(g);
  handleSound(g);
  S.deadlineAt = g.deadline != null ? Date.now() + g.deadline * 1000 : null;
  tickTimer();
}

function renderTable(d, g) {
  let h = '<div class="center-box"><div class="cb-info">';
  h += `<div class="cb-round">${esc(g.round_label)}</div>`;
  if (g.family === 'jp') h += `<div>${g.honba} 本場・供託 ${g.sticks}</div>`;
  else if (g.renchan) h += `<div>連莊 ${g.renchan}</div>`;
  h += `<div class="cb-remain">餘 <b>${g.remaining}</b> 張</div>`;
  if (g.family === 'jp') {
    let dora = g.dora.map(t => tileHTML(t)).join('');
    for (let i = g.dora.length; i < 5; i++) dora += tileHTML(null);
    h += `<div class="cb-dora" title="寶牌指示牌">${dora}</div>`;
  }
  h += '</div></div>';

  for (const p of g.players) {
    const pos = posOf(g, p.seat);
    const isTurn = g.phase === 'playing' && g.stage === 'turn' && g.turn === p.seat;
    h += `<div class="zone z-${pos}">`;
    h += `<div class="seat-tag ${isTurn ? 'turn' : ''}"><span class="wd ${p.dealer ? 'dealer' : ''}">${WIND[p.wind]}</span>` +
      `<span class="sc">${fmt(p.score)}</span></div>`;
    if (p.riichi) h += '<div class="riichi-stick"></div>';
    h += `<div class="pond">${pondHTML(p, g)}</div>`;
    if (pos !== 'bottom') h += ohandHTML(p, pos);
    h += '</div>';
    if (pos !== 'bottom') {
      const m = d.members[p.seat] || {};
      h += `<div class="badge b-${pos} ${isTurn ? 'turn' : ''}"><div class="bn"><span class="on ${m.online ? '' : 'off'}"></span>${esc(p.name)}</div>` +
        `<div class="bs">${WIND[p.wind]}${p.dealer ? '・莊' : ''}${p.riichi ? '・立直' : ''}</div></div>`;
    }
  }
  h += '<div id="callout-layer"></div>';
  const table = $('#table');
  const keep = $('#callout-layer', table);
  table.innerHTML = h;
  if (keep) $('#callout-layer', table).replaceWith(keep);
}

function pondHTML(p, g) {
  const cols = g.family === 'tw' ? 8 : 6;
  const last = g.last && g.last[0] === p.seat ? g.last[1] : -1;
  const rows = [];
  let cur = [];
  p.discards.forEach((x, i) => {
    const cls = [];
    if (x.c) cls.push('dim');
    if (x.tg) cls.push('tg');
    if (i === last && !x.c && g.phase === 'playing') cls.push('last');
    cur.push(x.r ? sideHTML(x.t, cls.join(' ')) : tileHTML(x.t, cls.join(' ')));
    if (cur.length === cols) { rows.push(cur); cur = []; }
  });
  if (cur.length) rows.push(cur);
  return rows.map(r => `<div class="prow">${r.join('')}</div>`).join('');
}

function ohandHTML(p, pos) {
  const n = p.count;
  const sep = n % 3 === 2;
  let units = n + (sep ? 0.35 : 0);
  for (const m of p.melds) units += m.tiles.length + (m.side >= 0 ? 0.37 : 0) + 0.3;
  units += p.flowers.length * 0.8 + (p.flowers.length ? 0.3 : 0) + (p.kita ? 1.5 : 0);
  const fit = S.ohandFit || { top: S.tableSize * 0.72, side: S.tableSize * 0.72, cap: S.tableSize * 0.034 };
  const ow = Math.min(fit.cap, (pos === 'top' ? fit.top : fit.side) / Math.max(units, 1));
  let h = `<div class="ohand" style="--ow:${ow.toFixed(2)}px"><div class="backs">`;
  for (let i = 0; i < n; i++) {
    if (sep && i === n - 1) h += '<div class="gap"></div>';
    h += tileHTML(null);
  }
  h += '</div>' + p.melds.map(meldHTML).join('');
  if (p.flowers.length) h += `<div class="flw">${p.flowers.map(f => tileHTML(f)).join('')}</div>`;
  if (p.kita) h += `<div class="kita-badge">北×${p.kita}</div>`;
  return h + '</div>';
}

function renderHand(d, g) {
  const el = $('#myhand');
  const o = g.options;
  const myTurn = !!(o && o.kind === 'turn');
  const allowed = new Set(myTurn ? (S.riichiMode ? (o.riichi || []) : o.allowed) : []);
  const hints = (g.hints && g.hints.discard) || {};
  const me = g.players[g.me];
  const one = (t, key) => {
    const cls = ['htile'];
    if (myTurn && allowed.has(t)) cls.push('can');
    if (myTurn && hints[kindCode(t)]) cls.push('tenpai');
    if (S.sel && S.sel.key === key) cls.push('sel');
    return tileHTML(t, cls.join(' '), `data-key="${key}" data-t="${t}"`);
  };
  let h = g.hand.map((t, i) => one(t, 'h' + i)).join('');
  if (g.drawn) h += `<div class="drawn">${one(g.drawn, 'd')}</div>`;
  if (me.melds.length || me.flowers.length || me.kita) {
    h += '<div class="my-melds">' + me.melds.map(meldHTML).join('');
    if (me.flowers.length) h += `<div class="my-flw">${me.flowers.map(f => tileHTML(f)).join('')}</div>`;
    if (me.kita) h += `<div class="kita-badge">北×${me.kita}</div>`;
    h += '</div>';
  }
  el.innerHTML = h;
  el.className = (myTurn ? 'myturn' : '') + (S.riichiMode ? ' riichi-mode' : '');
}

function renderStatus(d, g) {
  const me = g.players[g.me];
  const o = g.options;
  let msg = '', go = false;
  if (g.phase === 'playing') {
    if (o && o.kind === 'turn') {
      go = true;
      msg = S.riichiMode ? '選一張亮起的牌宣告立直' : (me.riichi ? '立直中' : '輪到你：點牌選取，再點一次打出');
    } else if (o && o.kind === 'call') {
      go = true;
      msg = S.phone ? '可以鳴牌／胡牌 → 看右邊按鈕' : '可以鳴牌／胡牌 → 看右下角按鈕';
    } else if (g.stage === 'turn') {
      msg = `等待 ${esc(g.players[g.turn].name)} 出牌…`;
    } else if (g.waiting_on) {
      msg = '等待其他玩家決定吃碰胡…';
    }
  }
  $('#mystatus').innerHTML =
    `<span class="me-wind ${me.dealer ? 'dealer' : ''}">${WIND[me.wind]}${me.dealer ? '・莊' : ''}</span>` +
    `<span>${esc(me.name)}</span><span>${fmt(me.score)}</span>` +
    (me.riichi ? '<span class="chip">立直</span>' : '') +
    `<span class="msg ${go ? 'go' : ''}">${msg}</span><span class="timer hidden" id="timer"></span>`;
}

function seqHTML(two, called) {
  const all = [...two, called].sort((a, b) => kindCode(a).localeCompare(kindCode(b)));
  let used = false;
  return all.map(t => {
    const c = !used && t === called;
    if (c) used = true;
    return tileHTML(t, c ? 'win' : '');
  }).join('');
}

function renderActions(d, g) {
  const el = $('#actions');
  const o = g.phase === 'playing' ? g.options : null;
  const key = JSON.stringify([o, S.riichiMode]);
  if (key === S.actionsKey) return;
  S.actionsKey = key;
  const b = (act, label, cls) => `<button class="abtn ${cls}" data-act="${act}">${label}</button>`;
  let h = '';
  if (o) {
    const tw = g.family === 'tw';
    if (o.kind === 'turn') {
      if (o.tsumo) h += b('tsumo', '自摸', 'win');
      if (o.riichi) h += S.riichiMode ? b('riichi-cancel', '取消立直', 'pass') : b('riichi', '立直', 'riichi');
      (o.kan || []).forEach((k, i) => { h += b('kan:' + i, `${k.type === 'ankan' ? '暗槓' : '加槓'}${tileHTML(k.tile)}`, 'kan'); });
      if (o.kita) h += b('kita', '拔北', 'kita');
    } else if (o.kind === 'call') {
      const who = g.players[o.from].name;
      h += `<div class="call-info">${esc(who)} ${o.chankan ? '加槓' : '打出'} ${tileHTML(o.tile)}</div>`;
      if (o.ron) h += b('ron', tw ? '胡' : (o.chankan ? '搶槓' : '榮和'), 'win');
      if (o.kan) h += b('minkan', '槓', 'kan');
      if (o.pon) h += b('pon', '碰', 'pon');
      (o.chi || []).forEach((c, i) => { h += b('chi:' + i, '吃' + seqHTML(c, o.tile), 'chi'); });
      h += b('pass', '過', 'pass');
    }
  }
  el.innerHTML = h;
}

function waitsHTML(w) {
  const total = w.reduce((a, [, c]) => a + c, 0);
  return w.map(([t, c]) => `<span class="wt">${tileHTML(t)}<span class="cnt ${c ? '' : 'zero'}">×${c}</span></span>`).join('') +
    `<span class="note">共 ${total} 張</span>`;
}

function renderHint(g) {
  const box = $('#hintbox');
  const o = g.options;
  const myTurn = !!(o && o.kind === 'turn');
  const hints = g.hints || {};
  let h = '';
  if (g.phase === 'playing') {
    if (myTurn && S.sel) {
      const w = (hints.discard || {})[kindCode(S.sel.t)];
      h = `<div class="hrow">打 ${tileHTML(S.sel.t)} ` + (w ? `→ 聽 ${waitsHTML(w)}` : '<span class="note">打出後還沒聽牌</span>') + '</div>';
      h += '<div class="note tapnote">再點一次同一張牌就會打出</div>';
    } else if (myTurn && Object.keys(hints.discard || {}).length) {
      h = '<div class="hrow note">🟢 有綠點的牌打出後就會聽牌，點一下可看聽哪些牌</div>';
    } else if (!myTurn && hints.waits && hints.waits.length) {
      h = `<div class="hrow">聽牌中：${waitsHTML(hints.waits)}</div>`;
      if (hints.furiten) {
        h += g.family === 'tw'
          ? '<div class="warn">過水：這一輪不能胡別人打的牌（可以自摸）</div>'
          : '<div class="warn">振聽：不能榮和，只能自摸</div>';
      }
      for (const [t, how] of hints.noyaku || []) {
        h += `<div class="warn">${tileName(t)} 無役：${how === 'tsumo' ? '只能自摸' : '摸到也不能胡'}</div>`;
      }
    } else if (S.sel) {
      h = `<div class="hrow note">${tileHTML(S.sel.t)} 桌上相同的牌已標成黃色</div>`;
    }
  }
  box.innerHTML = h;
  box.classList.toggle('hidden', !h);
  // Phones: the hint sits in the left strip right under my status and may not grow over it.
  if (S.phone && h) {
    const top = $('#mystatus').getBoundingClientRect().bottom + 6;
    const handH = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--handH')) || 0;
    Object.assign(box.style, { top: top + 'px', bottom: 'auto', maxHeight: Math.max(40, innerHeight - handH - 4 - top) + 'px' });
  } else {
    Object.assign(box.style, { top: '', bottom: '', maxHeight: '' });
  }
}

function applyMatches() {
  document.querySelectorAll('.tile.match').forEach(e => e.classList.remove('match'));
  if (!S.sel) return;
  const k = kindCode(S.sel.t);
  document.querySelectorAll(`#table .tile[data-k="${k}"], #myhand .my-melds .tile[data-k="${k}"]`)
    .forEach(e => e.classList.add('match'));
}

function renderLog(d, g) {
  const list = $('#log-list');
  const html = g.log.map(l => `<div>${esc(l)}</div>`).join('');
  if (S.logKey !== html) {
    S.logKey = html;
    const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
    list.innerHTML = html;
    if (atBottom) list.scrollTop = list.scrollHeight;
  }
  renderChat($('#game-chat'), d.chat);
  const side = $('#sidelog');
  side.classList.toggle('collapsed', S.wideLog ? S.logOpen === 'closed' : S.logOpen !== 'open');
  side.classList.toggle('floating', !S.wideLog);
}

function showCallout(text, pos, big) {
  const layer = $('#callout-layer');
  if (!layer) return;
  const P = { bottom: [50, 73], right: [78, 50], top: [50, 27], left: [22, 50], center: [50, 50] }[pos];
  const el = document.createElement('div');
  el.className = 'callout' + (big ? ' big' : '');
  el.textContent = text;
  el.style.left = P[0] + '%';
  el.style.top = P[1] + '%';
  layer.appendChild(el);
  setTimeout(() => el.remove(), 1500);
}

function handleEvents(g) {
  const evs = g.events || [];
  const maxSeq = evs.length ? evs[evs.length - 1].seq : 0;
  if (S.seenSeq === null || maxSeq < S.seenSeq) { S.seenSeq = maxSeq; return; }
  const tw = g.family === 'tw';
  const T = { pon: '碰', chi: '吃', kan: '槓', riichi: '立直', kita: '拔北', flower: '補花',
              ron: tw ? '胡！' : '榮和！', tsumo: '自摸！', draw: '流局' };
  for (const ev of evs) {
    if (ev.seq <= S.seenSeq) continue;
    S.seenSeq = ev.seq;
    const text = T[ev.type];
    if (!text) continue;
    const pos = ev.type === 'draw' ? 'center' : posOf(g, ev.seat);
    showCallout(text, pos, ['ron', 'tsumo', 'riichi'].includes(ev.type));
  }
}

function promptKey(g) {
  const o = g.options;
  if (!o || g.phase !== 'playing') return null;
  const last = g.events.length ? g.events[g.events.length - 1].seq : 0;
  return [g.stage, g.turn, g.remaining, o.kind, o.tile || '', last].join('|');
}

function handleAuto(g) {
  const o = g.options, key = promptKey(g);
  if (!key || key === S.autoKey) return;
  if (o.kind === 'call') {
    if (S.prefs.autoWin && o.ron) { S.autoKey = key; act({ type: 'ron' }); }
    else if (S.prefs.noCall && !o.ron) { S.autoKey = key; act({ type: 'pass' }); }
  } else if (o.kind === 'turn' && o.tsumo && S.prefs.autoWin) {
    S.autoKey = key; act({ type: 'tsumo' });
  }
}

function handleSound(g) {
  const key = promptKey(g);
  if (!key || key === S.soundKey) return;
  S.soundKey = key;
  if (S.autoKey === key) return;
  const me = g.players[g.me];
  if (g.options.kind === 'turn' && me.riichi && !g.options.tsumo && !g.options.kan) return;
  beep(g.options.kind === 'call');
}

function tickTimer() {
  const el = $('#timer');
  if (!el) return;
  if (S.deadlineAt == null) { el.classList.add('hidden'); return; }
  const s = Math.max(0, Math.ceil((S.deadlineAt - Date.now()) / 1000));
  el.textContent = '⏱ ' + s;
  el.classList.remove('hidden');
}

/* ------------------------------------------------------------------ result modal */
function hideModal() {
  $('#modal').classList.add('hidden');
  $('#modal-tab').classList.add('hidden');
}

function renderModal(d, g) {
  const m = $('#modal');
  let html = null, id = null;
  if (g.phase === 'result' && g.result) {
    id = 'r' + g.result.title + JSON.stringify(g.result.deltas);
    html = resultHTML(d, g);
  } else if (g.phase === 'over' && g.final) {
    id = 'over';
    html = finalHTML(d, g);
  }
  if (!html) { hideModal(); S.modalId = null; return; }
  if (id !== S.modalId) { S.modalId = id; S.modalHidden = false; }
  if (html !== S.modalKey) { S.modalKey = html; m.innerHTML = html; }
  m.classList.toggle('hidden', S.modalHidden);
  $('#modal-tab').classList.toggle('hidden', !S.modalHidden);
}

function resultHTML(d, g) {
  const r = g.result, tw = g.family === 'tw';
  const tag = r.type === 'win' ? (r.wins[0].tsumo ? '自摸' : (tw ? '胡牌' : '榮和')) : '流局';
  let h = `<div class="modal-card"><h2>${esc(r.title)}<span class="tag">${tag}</span></h2>`;
  if (r.type === 'win') {
    for (const w of r.wins) {
      h += '<div class="res-win">';
      h += `<div class="res-head"><b>${esc(w.name)}</b>　${w.tsumo ? '自摸' : `${tw ? '胡' : '榮和'}　（放槍：${esc(r.names[w.from])}）`}</div>`;
      h += `<div class="res-hand">${w.hand.map(t => tileHTML(t)).join('')}<div class="gap"></div>${tileHTML(w.win_tile, 'win')}` +
        w.melds.map(meldHTML).join('') +
        (w.flowers.length ? `<div class="gap"></div>${w.flowers.map(f => tileHTML(f)).join('')}` : '') +
        (w.kita ? `<div class="gap"></div><span class="chip" style="background:#eee">北×${w.kita}</span>` : '') + '</div>';
      if (!tw) {
        h += `<div class="res-dora">寶牌指示 ${r.dora.map(t => tileHTML(t)).join('')}` +
          (w.riichi && r.ura && r.ura.length ? `　裏寶牌指示 ${r.ura.map(t => tileHTML(t)).join('')}` : '') + '</div>';
      }
      h += `<div class="yaku">${w.yaku.map(y => `<div>${esc(y.name)}</div><div class="v">${esc(y.val)}</div>`).join('') ||
        '<div class="muted">（沒有台）</div><div></div>'}</div>`;
      h += `<div class="res-sum">${esc(w.summary)}</div></div>`;
    }
  } else {
    h += '<div class="res-win">';
    if (tw) h += '<p>牌摸完了，這局流局，莊家連莊。</p>';
    else {
      h += r.tenpai.length ? `<p>聽牌：${r.tenpai.map(s => esc(r.names[s])).join('、')}</p>` : '<p>全員未聽牌（莊家下莊）</p>';
      for (const s of r.tenpai) {
        const hd = r.hands[String(s)];
        h += `<div class="res-head" style="font-size:15px">${esc(r.names[s])}</div>` +
          `<div class="res-hand">${hd.hand.map(t => tileHTML(t)).join('')}${hd.melds.map(meldHTML).join('')}</div>`;
      }
    }
    h += '</div>';
  }
  h += '<table class="scores">' + r.names.map((nm, i) => {
    const v = r.deltas[i];
    return `<tr class="${i === g.me ? 'me' : ''}"><td>${WIND[g.players[i].wind]}　${esc(nm)}${i === g.me ? '（你）' : ''}</td>` +
      `<td class="num ${v > 0 ? 'plus' : v < 0 ? 'minus' : ''}">${v > 0 ? '+' : ''}${fmt(v)}</td><td class="num">${fmt(r.scores[i])}</td></tr>`;
  }).join('') + '</table>';
  const meReady = g.players[g.me].ready;
  h += `<div class="modal-foot"><div class="ready-list">${g.players.map(p =>
    `<span class="${p.ready ? 'ok' : ''}">${p.ready ? '✓ ' : ''}${esc(p.name)}</span>`).join('')}</div><div>` +
    '<button class="btn" data-hide-modal>看牌桌</button> ' +
    `<button class="btn primary" data-ready ${meReady ? 'disabled' : ''}>${meReady ? '等其他人…' : (r.over ? '看最終結果' : '下一局')}</button>` +
    '</div></div></div>';
  return h;
}

function finalHTML(d, g) {
  const medal = ['🥇', '🥈', '🥉', '4'];
  let h = '<div class="modal-card"><h2>對局結束</h2><ol class="final-list">';
  g.final.forEach((f, i) => {
    h += `<li class="r${i + 1}"><span class="rank">${medal[i]}</span><span class="fn">${esc(f.name)}${f.seat === g.me ? '（你）' : ''}</span>` +
      `<span class="fs">${fmt(f.score)}</span></li>`;
  });
  h += '</ol><div class="modal-foot"><button class="btn" data-hide-modal>看牌桌</button><div>';
  h += '<button class="btn" data-exit>離開房間</button> ';
  h += d.is_host ? '<button class="btn primary" data-restart>回到房間再開一場</button>' : '<span class="muted">等待房主再開一場…</span>';
  return h + '</div></div></div>';
}

/* ------------------------------------------------------------------ input */
async function discard(t, drawn) {
  if (S.busy) return;
  S.busy = true;
  const riichi = S.riichiMode;
  S.sel = null;
  S.riichiMode = false;
  try {
    await act({ type: 'discard', tile: t, drawn, riichi });
  } finally {
    S.busy = false;
  }
}

function rerenderLocal() {
  const d = S.data;
  if (!d || !d.game) return;
  renderHand(d, d.game);
  renderStatus(d, d.game);
  renderActions(d, d.game);
  renderHint(d.game);
  applyMatches();
  tickTimer();
}

function onHandClick(e, dbl) {
  const el = e.target.closest('.htile');
  const g = S.data && S.data.game;
  if (!el || !g) return;
  const key = el.dataset.key, t = el.dataset.t;
  const o = g.options;
  const myTurn = !!(o && o.kind === 'turn');
  const can = el.classList.contains('can');
  if (myTurn && can && (dbl || (S.sel && S.sel.key === key))) {
    discard(t, key === 'd');
    return;
  }
  if (dbl) return;
  if (myTurn && !can) {
    toast(S.riichiMode ? '這張打出去不能立直' : (g.players[g.me].riichi ? '立直後只能打摸到的牌' : '這張現在不能打（食替限制）'));
  }
  S.sel = (S.sel && S.sel.key === key) ? null : { key, t };
  rerenderLocal();
}

function onActionClick(e) {
  const btn = e.target.closest('[data-act]');
  const g = S.data && S.data.game;
  if (!btn || !g) return;
  const a = btn.dataset.act, o = g.options || {};
  if (a === 'riichi') { S.riichiMode = true; S.sel = null; rerenderLocal(); toast('選一張亮起的牌打出就會立直'); return; }
  if (a === 'riichi-cancel') { S.riichiMode = false; rerenderLocal(); return; }
  let action = null;
  if (a === 'tsumo') action = { type: 'tsumo' };
  else if (a.startsWith('kan:')) action = { type: 'kan', tile: o.kan[+a.slice(4)].tile };
  else if (a === 'kita') action = { type: 'kita' };
  else if (a === 'ron') action = { type: 'ron' };
  else if (a === 'pon') action = { type: 'pon' };
  else if (a === 'minkan') action = { type: 'kan' };
  else if (a.startsWith('chi:')) action = { type: 'chi', tiles: o.chi[+a.slice(4)] };
  else if (a === 'pass') action = { type: 'pass' };
  if (!action) return;
  if (o.kind === 'call') { $('#actions').innerHTML = ''; S.actionsKey = null; }
  // re-sync the buttons with the latest state once the server answered (covers rejected actions)
  act(action).then(() => { S.actionsKey = null; if (S.data && S.data.game) renderActions(S.data, S.data.game); });
}

// The table is landscape-only on phones; home and lobby still work upright.
function checkRotate() {
  const inGame = !$('#screen-game').classList.contains('hidden');
  const phonePortrait = window.innerWidth < window.innerHeight && window.innerWidth < 600;
  $('#rotate-tip').classList.toggle('hidden', !(inGame && phonePortrait));
}

function toggleMenu(open) {
  const m = $('#tb-menu');
  m.classList.toggle('open', open ?? !m.classList.contains('open'));
}

function canFullscreen() {
  const el = document.documentElement;
  return !!(el.requestFullscreen || el.webkitRequestFullscreen);
}

async function toggleFullscreen() {
  const el = document.documentElement;
  try {
    if (document.fullscreenElement || document.webkitFullscreenElement) {
      await (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    } else {
      await (el.requestFullscreen || el.webkitRequestFullscreen).call(el, { navigationUI: 'hide' });
      if (screen.orientation && screen.orientation.lock) screen.orientation.lock('landscape').catch(() => {});
    }
  } catch { toast('這個瀏覽器不支援全螢幕'); }
  toggleMenu(false);
}

function init() {
  $('#title-tiles').innerHTML = ['1z', '2z', '3z', '4z', '5z', '6z', '7z'].map(t => tileHTML(t)).join('');
  $('#in-name').value = localStorage.getItem('mj_name') || '';
  const params = new URLSearchParams(location.search);
  const roomParam = (params.get('room') || '').toUpperCase();
  if (roomParam) $('#in-room').value = roomParam;

  const createRules = $('#create-rules');
  const drawCreate = () => { createRules.innerHTML = rulesFormHTML(S.rules); };
  const saved = safeJSON(localStorage.getItem('mj_rules'));
  if (saved.variant && VARIANTS[saved.variant]) S.rules = { variant: saved.variant, options: { ...S.rules.options, ...saved.options } };
  drawCreate();
  bindRulesForm(createRules, () => { localStorage.setItem('mj_rules', JSON.stringify(S.rules)); drawCreate(); });
  bindRulesForm($('#lb-rules'), () => act({ type: 'rules', variant: S.rules.variant, options: S.rules.options }));

  $('#btn-create').onclick = async () => {
    const name = getName();
    if (!name) return;
    try {
      const r = await api('/api/create', { name, variant: S.rules.variant, options: S.rules.options });
      saveSession(r.room, r.token);
      connect();
    } catch (e) { toast(e.message); }
  };
  const join = async () => {
    const name = getName();
    if (!name) return;
    const room = $('#in-room').value.trim().toUpperCase();
    if (room.length !== 4) { toast('請輸入 4 碼房號'); $('#in-room').focus(); return; }
    try {
      const r = await api('/api/join', { name, room });
      saveSession(r.room, r.token);
      connect();
    } catch (e) { toast(e.message); }
  };
  $('#btn-join').onclick = join;
  $('#in-room').addEventListener('keydown', e => { if (e.key === 'Enter') join(); });
  $('#in-room').addEventListener('input', e => { e.target.value = e.target.value.toUpperCase(); });
  if (roomParam) {
    $('#join-card').style.outline = '2px solid var(--gold)';
    if (!$('#in-name').value) $('#in-name').focus();
  }

  // lobby
  $('#lb-copy').onclick = () => copyText(inviteLink(S.room)).then(() => toast('已複製邀請連結，貼給朋友就好'));
  $('#screen-lobby').addEventListener('click', e => {
    if (e.target.closest('[data-start]')) act({ type: 'start' });
    const k = e.target.closest('[data-kick]');
    if (k) act({ type: 'kick', seat: +k.dataset.kick });
    if (e.target.closest('[data-leave]')) {
      act({ type: 'leave' }).then(() => clearSession());
    }
  });
  document.querySelectorAll('form[data-chat]').forEach(f => f.addEventListener('submit', e => {
    e.preventDefault();
    const inp = $('input', f);
    if (inp.value.trim()) act({ type: 'chat', text: inp.value });
    inp.value = '';
  }));

  // game
  $('#myhand').addEventListener('click', e => onHandClick(e, false));
  $('#myhand').addEventListener('dblclick', e => onHandClick(e, true));
  $('#actions').addEventListener('click', onActionClick);
  document.querySelectorAll('[data-pref]').forEach(inp => {
    inp.checked = !!S.prefs[inp.dataset.pref];
    inp.addEventListener('change', () => {
      S.prefs[inp.dataset.pref] = inp.checked;
      localStorage.setItem('mj_prefs', JSON.stringify(S.prefs));
      document.body.classList.toggle('nums', !!S.prefs.nums);
      if (S.data && S.data.game) { S.autoKey = null; handleAuto(S.data.game); }
    });
  });
  document.body.classList.toggle('nums', !!S.prefs.nums);
  $('#btn-help').onclick = () => $('#help').classList.remove('hidden');
  $('#help').addEventListener('click', e => {
    if (e.target.closest('[data-close-help]') || e.target.id === 'help') $('#help').classList.add('hidden');
  });
  $('#btn-log').onclick = () => {
    const collapsed = $('#sidelog').classList.contains('collapsed');
    S.logOpen = collapsed ? 'open' : 'closed';
    if (S.data && S.data.game) renderLog(S.data, S.data.game);
  };
  $('#btn-exit').onclick = () => {
    if (confirm('要離開牌桌嗎？\n之後用同一個暱稱、同一個房號加入，就能拿回座位。')) clearSession();
  };
  $('#modal').addEventListener('click', e => {
    if (e.target.closest('[data-ready]')) act({ type: 'ready' });
    if (e.target.closest('[data-hide-modal]')) { S.modalHidden = true; render(); }
    if (e.target.closest('[data-restart]')) act({ type: 'restart' });
    if (e.target.closest('[data-exit]')) clearSession();
  });
  $('#modal-tab').onclick = () => { S.modalHidden = false; render(); };
  $('#btn-menu').onclick = e => { e.stopPropagation(); toggleMenu(); };
  $('#tb-menu').addEventListener('click', e => e.stopPropagation());
  document.addEventListener('click', () => toggleMenu(false));
  $('#btn-full').classList.toggle('hidden', !canFullscreen());
  $('#btn-full').onclick = toggleFullscreen;
  const fsLabel = () => {
    $('#btn-full').textContent = (document.fullscreenElement || document.webkitFullscreenElement) ? '離開全螢幕' : '全螢幕';
  };
  document.addEventListener('fullscreenchange', fsLabel);
  document.addEventListener('webkitfullscreenchange', fsLabel);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { S.sel = null; S.riichiMode = false; rerenderLocal(); }
  });
  document.addEventListener('pointerdown', () => {
    if (!audioCtx) { try { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch { /* no audio */ } }
    else if (audioCtx.state === 'suspended') audioCtx.resume();
  });
  let rt = null;
  window.addEventListener('resize', () => {
    clearTimeout(rt);
    rt = setTimeout(() => { checkRotate(); if (S.data && S.data.game) renderGame(S.data); }, 80);
  });
  setInterval(tickTimer, 250);
  // Free cloud hosts (Render) sleep after 15 minutes without new requests, and an open
  // event stream does not count. While someone is in a room, say hello every 4 minutes.
  setInterval(() => { if (S.room) fetch('/api/ping', { cache: 'no-store' }).catch(() => {}); }, 4 * 60 * 1000);

  loadInfo();

  // A "?room=X&token=Y" link re-opens a seat (e.g. on another device); the token is removed from the URL right away.
  const sess = params.get('token') ? { room: roomParam, token: params.get('token') }
    : safeJSON(sessionStorage.getItem('mj_session'));
  if (sess.room && sess.token) {
    saveSession(sess.room, sess.token);
    connect();
  } else {
    showScreen('home');
  }
}

init();
