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
  am4: { label: '美國麻將', desc: '換牌・百搭・照牌型卡胡', family: 'am' },
};
const LENGTHS = {
  jp: [['one', '單局（試玩）'], ['east', '東風戰'], ['south', '半莊戰']],
  tw: [['one', '單局（試玩）'], ['east', '一圈（東風）'], ['south', '兩圈'], ['full', '一將（四圈）']],
  am: [['one', '單局（試玩）'], ['east', '一圈（4 局）'], ['south', '兩圈（8 局）'], ['full', '四圈（16 局）']],
};
const CHARLESTONS = [['full', '標準：兩輪＋禮貌換牌'], ['one', '只換第一輪'], ['none', '不換牌']];
const EXPOSE = { 3: ['碰', 'pon'], 4: ['槓', 'kan'], 5: ['五同', 'kan'] };
const TIMERS = [[0, '不限時'], [15, '每步 15 秒'], [30, '每步 30 秒'], [60, '每步 60 秒']];

const S = {
  room: null, token: null, data: null, es: null, info: null,
  sel: null, riichiMode: false, busy: false, wasMyTurn: false,
  seenSeq: null, autoKey: null, soundKey: null, actionsKey: null, logKey: null,
  modalKey: null, modalId: null, modalHidden: false, rulesKey: null,
  deadlineAt: null, tableSize: 600, logOpen: false, phone: false,
  prefs: Object.assign({ autoWin: false, noCall: false, sound: true, nums: false }, safeJSON(localStorage.getItem('mj_prefs'))),
  rules: { variant: 'jp4', options: { length: 'east', timer: 0, red: true, base: 300, tai: 100, charleston: 'full' } },
  chSel: [], chKey: null,
  drag: null, handDirty: false, noClickUntil: 0, lastTap: null, drawKey: null,
  showDiff: false, diffTimer: null, chatSeenT: null, unread: 0, rotated: false,
  tableKey: null, handKey: null, modalFoot: null,
};

/* ------------------------------------------------------------------ tiles */
function tileName(t) {
  const n = +t[0], s = t[1];
  if (s === 'z') return HONOR[n - 1];
  if (s === 'f') return n === 9 ? '花' : FLOWER[n - 1];
  if (s === 'j') return '百搭';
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
  Object.assign(S, { room: null, token: null, data: null, seenSeq: null, sel: null, riichiMode: false, rulesKey: null,
    tableKey: null, handKey: null, modalKey: null, modalFoot: null, chatSeenT: null, unread: 0, drawKey: null });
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
  if (name !== 'game') $('#chatbox').classList.add('hidden');
  // the game screen turns on an upright phone; home and lobby stay upright for typing
  if (S.rotated !== wantRotate()) applyRotation();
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
  const ICON = { jp4: '0m', jp3: '4z', tw4: '1f', am4: '1j' };
  for (const [k, v] of Object.entries(VARIANTS)) {
    h += `<div class="vcard ${k === r.variant ? 'on' : ''}" data-variant="${k}"><div class="vicon">${tileHTML(ICON[k])}</div>` +
      `<div><b>${v.label}</b><span>${v.desc}</span></div></div>`;
  }
  h += '</div>';
  h += row('局數', sel('length', LENGTHS[fam], r.options.length));
  h += row('思考時間', sel('timer', TIMERS, r.options.timer));
  if (fam === 'jp') {
    h += row('赤寶牌', `<input type="checkbox" data-opt="red" ${r.options.red ? 'checked' : ''}>`);
  } else if (fam === 'am') {
    h += row('換牌', sel('charleston', CHARLESTONS, r.options.charleston || 'full'));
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
    S.rules.options[k] = f.type === 'checkbox' ? f.checked : (['length', 'charleston'].includes(k) ? f.value : Number(f.value) || 0);
    onChange();
  });
}

function rulesSummaryHTML(d) {
  const o = d.options, fam = VARIANTS[d.variant].family;
  const chips = [d.variant_label, d.length_label, TIMERS.find(t => t[0] === o.timer)?.[1] || `每步 ${o.timer} 秒`];
  if (fam === 'jp') chips.push(o.red ? '有赤寶牌' : '無赤寶牌');
  else if (fam === 'am') chips.push('換牌：' + (CHARLESTONS.find(c => c[0] === o.charleston) || CHARLESTONS[0])[1]);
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
  const codeHTML = [...d.room].map(c => `<span>${esc(c)}</span>`).join('');
  if ($('#lb-code').innerHTML !== codeHTML) $('#lb-code').innerHTML = codeHTML;
  renderInvite();
  let h = '';
  for (let i = 0; i < d.capacity; i++) {
    const m = d.members[i];
    if (!m) { h += '<div class="seat empty">等待玩家加入…</div>'; continue; }
    h += `<div class="seat"><span class="av" style="--h:${hueOf(m.name)}">${esc([...m.name][0] || '?')}</span>` +
      `<span class="dot ${m.online ? '' : 'off'}"></span><span class="nm">${esc(m.name)}</span>` +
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

function hueOf(name) {
  let h = 0;
  for (const c of String(name)) h = (h * 31 + c.codePointAt(0)) % 360;
  return h;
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
  return vpH() <= 500 && vpW() > vpH();
}

/* A phone held upright shows the table turned a quarter turn (body.rotated), so the game is
   landscape no matter how the phone is held, even with the screen rotation lock on. The page
   then works in "app" coordinates: vpW() x vpH() is the landscape size, and appRect/appPoint
   turn the browser's screen coordinates into it. */
function wantRotate() {
  const inGame = !$('#screen-game').classList.contains('hidden');
  return inGame && window.innerWidth < window.innerHeight && window.innerWidth < 600;
}
const vpW = () => S.rotated ? window.innerHeight : window.innerWidth;
const vpH = () => S.rotated ? window.innerWidth : window.innerHeight;

function applyRotation() {
  S.rotated = wantRotate();
  const b = document.body;
  b.classList.toggle('rotated', S.rotated);
  Object.assign(b.style, S.rotated
    ? { width: innerHeight + 'px', height: innerWidth + 'px', transform: `translateX(${innerWidth}px) rotate(90deg)` }
    : { width: '', height: '', transform: '' });
  setVars({ vw: vpW() / 100, vh: vpH() / 100 });
}

function appPoint(x, y) {
  return S.rotated ? { x: y, y: window.innerWidth - x } : { x, y };
}

function appRect(el) {
  const r = el.getBoundingClientRect();
  if (!S.rotated) return r;
  const W = window.innerWidth;
  return { left: r.top, right: r.bottom, top: W - r.right, bottom: W - r.left, width: r.height, height: r.width };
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
  const px = k => parseFloat(cs['padding' + k]) || 0;
  // turned a quarter turn: the screen's top edge is the game's left edge, its bottom the right
  if (S.rotated) return { l: px('Top'), r: px('Bottom'), b: px('Left') };
  return { l: px('Left'), r: px('Right'), b: px('Bottom') };
}

// Room for the drawn tile is kept even before it arrives, so drawing never moves the hand.
const drawSlot = g => !!g.drawn || g.hand.length % 3 === 1;

function handUnits(g) {
  if (!g) return 16;
  const me = g.players[g.me];
  let units = g.hand.length + (drawSlot(g) ? 1.35 : 0) + 0.6;
  for (const m of me.melds) units += 0.78 * (m.tiles.length + (m.side >= 0 ? 0.37 : 0)) + 0.35;
  return units + me.flowers.length * 0.62 + (me.kita ? 1.2 : 0) + (me.melds.length ? 0.4 : 0);
}

function setVars(vars) {
  const st = document.documentElement.style;
  for (const [k, v] of Object.entries(vars)) st.setProperty('--' + k, typeof v === 'number' ? v + 'px' : v);
}

function layout() {
  const d = S.data, g = d && d.game;
  const W = vpW(), H = vpH();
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
  const pw = size * (fam === 'jp' ? 0.05 : 0.041);
  const C = pw * (fam === 'jp' ? 6 : 8);
  const tagH = C * 0.17;
  setVars({
    topH, S: size, C, pw, ow: size * 0.034, hw, tagH, handH, overlap: Math.round(size * 0.07),
    TW: size, TH: size, CX: C, CY: C, pondW: C, pgap: size * 0.02, rOff: -tagH - size * 0.016,
    panelW: 0, safeL: 0, safeR: 0, safeB: 0,
  });
  S.tableSize = size;
  S.tableW = size;
  S.topH = topH;
  S.ohandFit = { top: size * 0.72, side: size * 0.72, cap: size * 0.034 };
  S.wideLog = (W - size) / 2 > 270 && H >= 560;
}

function layoutPhone(g, W, H) {
  const ins = safeInsets();
  const fam = g ? g.family : 'jp';
  const cols = fam === 'jp' ? 6 : 8;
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
  S.tableW = TW;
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
  // Charleston: the picked tiles stay picked until the step changes
  const c = g.charleston;
  const chKey = c ? JSON.stringify([c.step, c.label, c.done, g.hand.length]) : null;
  if (chKey !== S.chKey) { S.chKey = chKey; S.chSel = []; }
  S.chSel = S.chSel.filter(x => g.hand[+x.key.slice(1)] === x.t);
}

function chPicking(g) {
  const o = g.options;
  return !!(o && o.kind === 'charleston' && o.need);
}

function renderGame(d) {
  const g = d.game;
  showScreen('game');
  $('#tb-code').textContent = d.room;
  $('#tb-variant').textContent = `${d.variant_label}・${d.length_label}`;
  guideButton();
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
  handleChat(d);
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

  const myScore = g.players[g.me].score;
  for (const p of g.players) {
    const pos = posOf(g, p.seat);
    const isTurn = g.phase === 'playing' && g.stage === 'turn' && g.turn === p.seat;
    h += `<div class="zone z-${pos}">`;
    // tapping a score shows, for a few seconds, how far each other player is above or below me
    let sc = `<span class="sc">${fmt(p.score)}</span>`;
    if (S.showDiff && p.seat !== g.me) {
      const v = p.score - myScore;
      sc = `<span class="sc diff ${v > 0 ? 'plus' : v < 0 ? 'minus' : ''}">${v > 0 ? '+' : v < 0 ? '−' : '±'}${fmt(Math.abs(v))}</span>`;
    }
    h += `<div class="seat-tag ${isTurn ? 'turn' : ''}" data-diff title="點一下看分差"><span class="wd ${p.dealer ? 'dealer' : ''}">${WIND[p.wind]}</span>${sc}</div>`;
    if (p.riichi) h += '<div class="riichi-stick"></div>';
    h += `<div class="pond">${pondHTML(p, g)}</div>`;
    if (pos !== 'bottom') h += ohandHTML(p, pos);
    h += '</div>';
    if (pos !== 'bottom') {
      const m = d.members[p.seat] || {};
      h += `<div class="badge b-${pos} ${isTurn ? 'turn' : ''}"><div class="bn"><span class="on ${m.online ? '' : 'off'}"></span>${esc(p.name)}</div>` +
        `<div class="bs">${WIND[p.wind]}${p.dealer ? '・莊' : ''}${p.riichi ? '・立直' : ''}` +
        `${p.ch_done === false ? '<span class="think">・選牌中</span>' : p.ch_done ? '・✓' : ''}</div></div>`;
    }
  }
  h += '<div id="callout-layer"></div>';
  const table = $('#table');
  if (h === S.tableKey && table.firstChild) return;   // nothing changed: keep the tiles as they are
  S.tableKey = h;
  const keep = $('#callout-layer', table);
  table.innerHTML = h;
  if (keep) $('#callout-layer', table).replaceWith(keep);
}

function toggleDiff(on) {
  S.showDiff = on ?? !S.showDiff;
  clearTimeout(S.diffTimer);
  if (S.showDiff) S.diffTimer = setTimeout(() => toggleDiff(false), 6000);
  if (S.data && S.data.game) { renderTable(S.data, S.data.game); renderStatus(S.data, S.data.game); applyMatches(); }
}

function pondHTML(p, g) {
  const cols = g.family === 'jp' ? 6 : 8;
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
  const slot = n % 3 === 1;   // waiting to draw: keep the drawn tile's place, so the hand does not move
  let units = n + 0.35 + (slot ? 1 : 0);
  for (const m of p.melds) units += m.tiles.length + (m.side >= 0 ? 0.37 : 0) + 0.3;
  units += p.flowers.length * 0.8 + (p.flowers.length ? 0.3 : 0) + (p.kita ? 1.5 : 0);
  const fit = S.ohandFit || { top: S.tableSize * 0.72, side: S.tableSize * 0.72, cap: S.tableSize * 0.034 };
  const ow = Math.min(fit.cap, (pos === 'top' ? fit.top : fit.side) / Math.max(units, 1));
  let h = `<div class="ohand" style="--ow:${ow.toFixed(2)}px"><div class="backs">`;
  for (let i = 0; i < n; i++) {
    if (sep && i === n - 1) h += '<div class="gap"></div>';
    h += tileHTML(null);
  }
  if (slot) h += '<div class="gap"></div>' + tileHTML(null, 'ph');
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
  const spare = new Set((g.family === 'am' && g.hints && g.hints.spare) || []);
  const picking = chPicking(g);
  const recv = {};
  for (const t of g.received || []) recv[t] = (recv[t] || 0) + 1;
  const me = g.players[g.me];
  const one = (t, key) => {
    const cls = ['htile'];
    if ((myTurn && allowed.has(t)) || (picking && t !== '1j')) cls.push('can');
    if (myTurn && hints[kindCode(t)]) cls.push('tenpai');
    if (spare.has(t)) cls.push('spare');
    if (recv[t]) { recv[t]--; cls.push('recv'); }
    if ((S.sel && S.sel.key === key) || S.chSel.some(x => x.key === key)) cls.push('sel');
    return tileHTML(t, cls.join(' '), `data-key="${key}" data-t="${t}"`);
  };
  let h = g.hand.map((t, i) => one(t, 'h' + i)).join('');
  if (g.drawn) {
    // the drawn tile drops in once, when it arrives (not on every redraw)
    const dk = [g.round_label, g.remaining, g.drawn].join('|');
    const fresh = dk !== S.drawKey;
    S.drawKey = dk;
    h += `<div class="drawn ${fresh ? 'fresh' : ''}">${one(g.drawn, 'd')}</div>`;
  } else if (drawSlot(g)) {
    h += `<div class="drawn ph">${tileHTML(null)}</div>`;   // empty slot: the hand stays put
  }
  if (me.melds.length || me.flowers.length || me.kita) {
    h += '<div class="my-melds">' + me.melds.map(meldHTML).join('');
    if (me.flowers.length) h += `<div class="my-flw">${me.flowers.map(f => tileHTML(f)).join('')}</div>`;
    if (me.kita) h += `<div class="kita-badge">北×${me.kita}</div>`;
    h += '</div>';
  }
  const cls = (myTurn || picking ? 'myturn' : '') + (S.riichiMode ? ' riichi-mode' : '');
  // A tile being dragged must not be swapped out under the finger: redraw after the drop.
  if (S.drag && S.drag.active) { S.handDirty = true; return; }
  S.handDirty = false;
  const key = cls + h.replace(' fresh', '');
  if (key === S.handKey && el.firstChild) return;
  S.handKey = key;
  el.innerHTML = h;
  el.className = cls;
}

function renderStatus(d, g) {
  const me = g.players[g.me];
  const o = g.options;
  let msg = '', go = false;
  if (g.phase === 'playing' && g.stage === 'charleston' && g.charleston) {
    const c = g.charleston;
    go = !c.done;
    msg = c.done ? `等其他人決定（還有 ${c.waiting} 人）…` :
      esc(c.label) + (c.need ? `　已選 ${S.chSel.length}／${c.need}` : '');
  } else if (g.phase === 'playing') {
    if (o && o.kind === 'turn') {
      go = true;
      msg = S.riichiMode ? '選一張亮起的牌宣告立直' : (me.riichi ? '立直中' : '輪到你：點兩下或往上滑出牌');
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
    `<span>${esc(me.name)}</span><span class="my-sc ${S.showDiff ? 'on' : ''}" data-diff title="點一下看分差">${fmt(me.score)}</span>` +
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
  const key = JSON.stringify([o, S.riichiMode, S.chSel.length]);
  if (key === S.actionsKey) return;
  S.actionsKey = key;
  const b = (act, label, cls) => `<button class="abtn ${cls}" data-act="${act}">${label}</button>`;
  let h = '';
  if (o && g.family === 'am') {
    if (o.kind === 'charleston') {
      if (o.step === 'vote') {
        h += b('vote:1', '再換一輪', 'pon') + b('vote:0', '不換了', 'pass');
      } else if (o.step === 'cvote') {
        for (let n = 0; n <= o.max; n++) h += b('cour:' + n, n ? `換 ${n} 張` : '不換', n ? 'chi' : 'pass');
      } else {
        const n = S.chSel.length;
        h += b('suggest', '幫我選', 'pass');
        h += `<button class="abtn pon" data-act="passsel" ${n === o.need ? '' : 'disabled'}>傳出 ${n}/${o.need}</button>`;
        // Blind pass: the missing tiles come, unseen, from the ones being passed to me
        if (o.blind && n < o.need) h += b('blind', `盲傳 ${o.need - n} 張<small>${n ? `＋手牌 ${n} 張` : '全部盲傳'}</small>`, 'chi');
      }
    } else if (o.kind === 'turn') {
      if (o.mahjong) h += b('mahjong', '胡！', 'win');
      (o.swaps || []).forEach((x, i) => {
        const who = x.seat === g.me ? '' : `<small>${esc(g.players[x.seat].name)}</small>`;
        h += b('swap:' + i, `換百搭${tileHTML(x.tile)}${who}`, 'kan');
      });
    } else if (o.kind === 'call') {
      const who = g.players[o.from].name;
      h += `<div class="call-info">${esc(who)} 打出 ${tileHTML(o.tile)}</div>`;
      if (o.mahjong) h += b('mahjong', '胡', 'win');
      for (const sz of o.expose || []) h += b('expose:' + sz, EXPOSE[sz][0], EXPOSE[sz][1]);
      h += b('pass', '過', 'pass');
    }
  } else if (o) {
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
  if (g.family === 'am') {
    if (g.phase === 'playing') h = amHintHTML(g);
  } else if (g.phase === 'playing') {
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
  const am = g.family === 'am';
  const big = !!(am && h && S.amHintBig && !amRoomy());
  box.classList.toggle('am', am);
  box.classList.toggle('tap', am && !amRoomy());
  box.classList.toggle('big', big);
  const reset = { top: '', bottom: '', left: '', right: '', maxHeight: '', maxWidth: '', width: '' };
  const side = (vpW() - (S.tableW || 0)) / 2;
  // Phones: the hint sits in the left strip right under my status and may not grow over it.
  if (big && S.phone) {
    const pw = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--panelW')) || 0;
    Object.assign(box.style, reset, { top: '8px', bottom: 'auto', left: Math.max(4, pw - 40) + 'px', right: Math.max(4, pw - 40) + 'px', maxWidth: 'none' });
  } else if (big) {
    const w = Math.min(470, vpW() - 20);
    Object.assign(box.style, reset, { top: (S.topH || 44) + 12 + 'px', bottom: 'auto', left: (vpW() - w) / 2 + 'px', width: w + 'px', maxWidth: 'none' });
  } else if (S.phone && h) {
    const top = appRect($('#mystatus')).bottom + 6;
    const handH = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--handH')) || 0;
    Object.assign(box.style, reset, { top: top + 'px', bottom: 'auto', maxHeight: Math.max(40, vpH() - handH - 4 - top) + 'px' });
  } else if (g.family === 'am' && h && side >= 330) {
    // American hints stay up all hand: use the empty strip right of the table
    Object.assign(box.style, reset, { left: 'auto', right: '12px', top: (S.topH || 44) + 12 + 'px', bottom: 'auto', maxWidth: Math.min(420, side - 24) + 'px' });
  } else {
    Object.assign(box.style, reset);
  }
}

// Desktop with room beside the table shows the American hints in full; phones and narrow
// windows show only the hand names, and a tap opens the tiles over the table.
const amRoomy = () => !S.phone && (vpW() - (S.tableW || 0)) / 2 >= 330;

function amHintHTML(g) {
  const hints = g.hints || {};
  const roomy = amRoomy();
  const all = hints.cands || [];
  if (!all.length) return '<div class="hrow note">目前的牌湊不出卡上的牌型（打開「卡」看看）</div>';
  if (!roomy && !S.amHintBig) {
    return '<div class="am-ht">最接近的牌型 <span class="note">點我看牌</span></div>' + all.slice(0, 2).map(c =>
      `<div class="am-ct"><b>#${esc(c.id)} ${esc(c.name)}</b>${c.need === 0 ? '<span class="need ok">可以胡！</span>' : `<span class="need">差 ${c.need}</span>`}</div>`).join('');
  }
  const cands = all.slice(0, 3);
  let h = '<div class="am-ht">最接近的牌型<span class="note">　淡色＝還缺的牌' + (roomy ? '' : '・點一下收起') + '</span></div>';
  for (const c of cands) {
    const need = c.need === 0 ? '<span class="need ok">可以胡！</span>' : `<span class="need">差 ${c.need} 張</span>`;
    h += `<div class="am-cand"><div class="am-ct"><b>#${esc(c.id)} ${esc(c.name)}</b><span class="v">${c.value} 分${c.concealed ? '・門清' : ''}</span>${need}</div>` +
      `<div class="am-slots">${c.groups.map(gp => `<span class="g-grp">${gp.map(([t, st]) => tileHTML(t, 'st-' + st)).join('')}</span>`).join('')}</div></div>`;
  }
  if ((hints.spare || []).length) h += '<div class="note">手牌上有橘點的牌，第一個牌型用不到</div>';
  return h;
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
  const side = $('#sidelog');
  side.classList.toggle('collapsed', S.wideLog ? S.logOpen === 'closed' : S.logOpen !== 'open');
  side.classList.toggle('floating', !S.wideLog);
}

/* In-game chat: the 💬 panel, plus a speech bubble next to whoever spoke, so nobody has to
   keep the panel open to notice. Messages from before this page loaded are not news. */
function handleChat(d) {
  const chat = d.chat || [];
  renderChat($('#game-chat'), chat);
  const last = chat.length ? chat[chat.length - 1].t : 0;
  if (S.chatSeenT == null) { S.chatSeenT = last; return; }
  const fresh = chat.filter(m => m.t > S.chatSeenT);
  if (!fresh.length) return;
  S.chatSeenT = last;
  const g = d.game;
  const open = !$('#chatbox').classList.contains('hidden');
  for (const m of fresh) {
    if (!g) continue;
    const seat = g.players.findIndex(p => p.name === m.name);
    if (seat < 0) continue;
    showBubble(m.text, posOf(g, seat));
    if (!open && seat !== g.me) S.unread++;
  }
  updateChatBadge();
}

function showBubble(text, pos) {
  const layer = $('#callout-layer');
  if (!layer) return;
  for (const old of layer.querySelectorAll('.bubble.at-' + pos)) old.remove();   // one per seat
  const el = document.createElement('div');
  el.className = 'bubble at-' + pos;
  el.textContent = text;
  layer.appendChild(el);
  setTimeout(() => el.remove(), 5000);
}

function updateChatBadge() {
  document.querySelectorAll('[data-chat-count]').forEach(el => {
    el.textContent = S.unread > 9 ? '9+' : String(S.unread);
    el.classList.toggle('hidden', !S.unread);
  });
}

function toggleChat(open) {
  const box = $('#chatbox');
  open = open ?? box.classList.contains('hidden');
  box.classList.toggle('hidden', !open);
  if (!open) return;
  S.unread = 0;
  updateChatBadge();
  const list = $('#game-chat');
  list.scrollTop = list.scrollHeight;
  if (!S.phone) $('input', box).focus();   // phones: no keyboard until they tap the box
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
  const plain = g.family !== 'jp';
  const T = { pon: '碰', chi: '吃', kan: '槓', riichi: '立直', kita: '拔北', flower: '補花', quint: '五同',
              swap: '換百搭', pass3: '換牌',
              ron: plain ? '胡！' : '榮和！', tsumo: '自摸！', draw: '流局' };
  for (const ev of evs) {
    if (ev.seq <= S.seenSeq) continue;
    S.seenSeq = ev.seq;
    const text = T[ev.type];
    if (!text) continue;
    const pos = ['draw', 'pass3'].includes(ev.type) ? 'center' : posOf(g, ev.seat);
    showCallout(text, pos, ['ron', 'tsumo', 'riichi'].includes(ev.type));
  }
}

function promptKey(g) {
  const o = g.options;
  if (!o || g.phase !== 'playing') return null;
  const last = g.events.length ? g.events[g.events.length - 1].seq : 0;
  return [g.stage, g.turn, g.remaining, o.kind, o.tile || '', o.step || '', last].join('|');
}

function handleAuto(g) {
  const o = g.options, key = promptKey(g);
  if (!key || key === S.autoKey) return;
  const am = g.family === 'am';
  if (o.kind === 'call') {
    const win = o.ron || o.mahjong;
    if (S.prefs.autoWin && win) { S.autoKey = key; act({ type: am ? 'mahjong' : 'ron' }); }
    else if (S.prefs.noCall && !win) { S.autoKey = key; act({ type: 'pass' }); }
  } else if (o.kind === 'turn' && (o.tsumo || o.mahjong) && S.prefs.autoWin) {
    S.autoKey = key; act({ type: am ? 'mahjong' : 'tsumo' });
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

/* The card is built once per result. While it is up only its footer changes (who pressed
   下一局, the buttons), so only the footer is redrawn: the card does not pop in again and
   keeps its scroll position each time someone gets ready. */
function renderModal(d, g) {
  const m = $('#modal');
  let parts = null, id = null;
  if (g.phase === 'result' && g.result) {
    id = 'r' + g.result.title + JSON.stringify(g.result.deltas);
    parts = resultHTML(d, g);
  } else if (g.phase === 'over' && g.final) {
    id = 'over';
    parts = finalHTML(d, g);
  }
  if (!parts) { hideModal(); S.modalId = null; S.modalKey = null; return; }
  if (id !== S.modalId) { S.modalId = id; S.modalHidden = false; }
  const chatBtn = '<button class="btn chat-mini" data-open-chat>💬 聊天<span class="cbadge hidden" data-chat-count></span></button>';
  const foot = chatBtn + parts.foot;
  if (parts.body !== S.modalKey || !$('.modal-foot', m)) {
    S.modalKey = parts.body;
    S.modalFoot = foot;
    m.innerHTML = `<div class="modal-card">${parts.body}<div class="modal-foot">${foot}</div></div>`;
    updateChatBadge();
  } else if (foot !== S.modalFoot) {
    S.modalFoot = foot;
    $('.modal-foot', m).innerHTML = foot;
    updateChatBadge();
  }
  m.classList.toggle('hidden', S.modalHidden);
  $('#modal-tab').classList.toggle('hidden', !S.modalHidden);
}

function resultHTML(d, g) {
  const r = g.result, tw = g.family !== 'jp';
  const tag = r.type === 'win' ? (r.wins[0].tsumo ? '自摸' : (tw ? '胡牌' : '榮和')) : '流局';
  let h = `<h2>${esc(r.title)}<span class="tag">${tag}</span></h2>`;
  if (r.type === 'win') {
    for (const w of r.wins) {
      h += '<div class="res-win">';
      h += `<div class="res-head"><b>${esc(w.name)}</b>　${w.tsumo ? '自摸' : `${tw ? '胡' : '榮和'}　（放槍：${esc(r.names[w.from])}）`}</div>`;
      if (w.arranged) {
        let marked = false;
        h += `<div class="res-hand am-arr">${w.arranged.map(gp => `<span class="g-grp">${gp.map(t => {
          const m = !marked && t === w.win_tile;
          if (m) marked = true;
          return tileHTML(t, m ? 'win' : '');
        }).join('')}</span>`).join('')}</div>`;
      } else h += `<div class="res-hand">${w.hand.map(t => tileHTML(t)).join('')}<div class="gap"></div>${tileHTML(w.win_tile, 'win')}` +
        w.melds.map(meldHTML).join('') +
        (w.flowers.length ? `<div class="gap"></div>${w.flowers.map(f => tileHTML(f)).join('')}` : '') +
        (w.kita ? `<div class="gap"></div><span class="chip" style="background:#eee">北×${w.kita}</span>` : '') + '</div>';
      if (g.family === 'jp') {
        h += `<div class="res-dora">寶牌指示 ${r.dora.map(t => tileHTML(t)).join('')}` +
          (w.riichi && r.ura && r.ura.length ? `　裏寶牌指示 ${r.ura.map(t => tileHTML(t)).join('')}` : '') + '</div>';
      }
      h += `<div class="yaku">${w.yaku.map(y => `<div>${esc(y.name)}</div><div class="v">${esc(y.val)}</div>`).join('') ||
        '<div class="muted">（沒有台）</div><div></div>'}</div>`;
      h += `<div class="res-sum">${esc(w.summary)}</div></div>`;
    }
  } else {
    h += '<div class="res-win">';
    if (g.family === 'am') h += '<p>牌摸完了，這局不算分，換下一家當莊。</p>';
    else if (tw) h += '<p>牌摸完了，這局流局，莊家連莊。</p>';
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
  const foot = `<div class="ready-list">${g.players.map(p =>
    `<span class="${p.ready ? 'ok' : ''}">${p.ready ? '✓ ' : ''}${esc(p.name)}</span>`).join('')}</div><div>` +
    '<button class="btn" data-hide-modal>看牌桌</button> ' +
    `<button class="btn primary" data-ready ${meReady ? 'disabled' : ''}>${meReady ? '等其他人…' : (r.over ? '看最終結果' : '下一局')}</button>` +
    '</div>';
  return { body: h, foot };
}

function finalHTML(d, g) {
  const medal = ['🥇', '🥈', '🥉', '4'];
  let h = '<h2>對局結束</h2><ol class="final-list">';
  g.final.forEach((f, i) => {
    h += `<li class="r${i + 1}"><span class="rank">${medal[i]}</span><span class="fn">${esc(f.name)}${f.seat === g.me ? '（你）' : ''}</span>` +
      `<span class="fs">${fmt(f.score)}</span></li>`;
  });
  h += '</ol>';
  let foot = '<button class="btn" data-hide-modal>看牌桌</button><div>';
  foot += '<button class="btn" data-exit>離開房間</button> ';
  foot += d.is_host ? '<button class="btn primary" data-restart>回到房間再開一場</button>' : '<span class="muted">等待房主再開一場…</span>';
  return { body: h, foot: foot + '</div>' };
}

/* ------------------------------------------------------------------ reference pages */
function currentFamily() {
  const d = S.data;
  if (d && d.game) return d.game.family;
  if (d && d.variant && VARIANTS[d.variant]) return VARIANTS[d.variant].family;
  return VARIANTS[S.rules.variant].family;
}

function openGuide(family, retried) {
  family = family || currentFamily();
  const box = $('#guide');
  const scroll = box.dataset.family === family ? ($('.g-body', box) || {}).scrollTop || 0 : 0;
  box.dataset.family = family;
  box.innerHTML = Guide.html(family, { card: S.info && S.info.am_card });
  box.classList.remove('hidden');
  const body = $('.g-body', box);
  if (body) body.scrollTop = scroll;
  if (family === 'am' && !(S.info && S.info.am_card) && !retried) {
    loadInfo().then(() => { if (!box.classList.contains('hidden') && box.dataset.family === 'am') openGuide('am', true); });
  }
}

function guideButton() {
  const fam = currentFamily();
  const [label, title] = { jp: ['役', '役種表'], tw: ['台', '台數表'], am: ['卡', '美麻牌型卡'] }[fam] || ['役', '役種表'];
  const b = $('#btn-guide');
  if (b.textContent !== label) { b.textContent = label; b.title = title; }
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
  if (Date.now() < S.noClickUntil) return;   // the click that ends a swipe
  const key = el.dataset.key, t = el.dataset.t;
  const o = g.options;
  if (chPicking(g)) {
    if (dbl) return;
    if (t === '1j') { toast('百搭不能傳出'); return; }
    const i = S.chSel.findIndex(x => x.key === key);
    if (i >= 0) S.chSel.splice(i, 1);
    else if (S.chSel.length >= o.need) { toast(`只要選 ${o.need} 張，先點一下已選的牌取消`); return; }
    else S.chSel.push({ key, t });
    rerenderLocal();
    return;
  }
  const myTurn = !!(o && o.kind === 'turn');
  const can = el.classList.contains('can');
  if (myTurn && can && (dbl || (S.sel && S.sel.key === key))) {
    discard(t, key === 'd');
    return;
  }
  if (dbl) return;
  if (myTurn && !can) {
    toast(cantDiscardMsg(g));
  }
  S.sel = (S.sel && S.sel.key === key) ? null : { key, t };
  rerenderLocal();
}

function cantDiscardMsg(g) {
  return S.riichiMode ? '這張打出去不能立直' : (g.players[g.me].riichi ? '立直後只能打摸到的牌' : '這張現在不能打（食替限制）');
}

// 摸切: double-tap anywhere off the hand discards the tile just drawn.
function tsumogiri() {
  const g = S.data && S.data.game;
  const o = g && g.phase === 'playing' && g.options;
  if (!o || o.kind !== 'turn' || !g.drawn) return;
  const allowed = S.riichiMode ? (o.riichi || []) : (o.allowed || []);
  if (!allowed.includes(g.drawn)) { toast(cantDiscardMsg(g)); return; }
  discard(g.drawn, true);
}

const TAP_IGNORE = 'button, input, label, a, select, .htile, #actions, #topbar, #sidelog, #hintbox.tap, [data-diff]';
function onScreenTap(e) {
  if (!e.isPrimary || e.button > 0 || e.target.closest(TAP_IGNORE)) { S.lastTap = null; return; }
  const p = appPoint(e.clientX, e.clientY), now = Date.now(), l = S.lastTap;
  if (l && now - l.t < 400 && Math.hypot(p.x - l.x, p.y - l.y) < 40) {
    S.lastTap = null;
    tsumogiri();
  } else {
    S.lastTap = { t: now, x: p.x, y: p.y };
  }
}

/* Swipe to discard: drag a tile up out of the hand and let go. A short drag snaps back.
   Coordinates are app coordinates, so "up" stays up on a turned phone too. */
function onHandDown(e) {
  if (!e.isPrimary || e.button > 0) return;
  const el = e.target.closest('.htile');
  const g = S.data && S.data.game;
  if (!el || !g || chPicking(g) || !(g.options && g.options.kind === 'turn')) return;
  const p = appPoint(e.clientX, e.clientY);
  S.drag = { id: e.pointerId, el, key: el.dataset.key, t: el.dataset.t, x: p.x, y: p.y, active: false, ghost: null };
}

function dragLimit(d) {
  return Math.max(30, d.el.offsetHeight * 0.75);
}

function onHandMove(e) {
  const d = S.drag;
  if (!d || e.pointerId !== d.id) return;
  const p = appPoint(e.clientX, e.clientY);
  const dx = p.x - d.x, dy = p.y - d.y;
  if (!d.active) {
    if (Math.hypot(dx, dy) < 10) return;
    d.active = true;
    const r = appRect(d.el);
    const ghost = d.el.cloneNode(true);
    ghost.classList.remove('sel', 'tenpai', 'spare');
    ghost.classList.add('drag-ghost');
    Object.assign(ghost.style, { left: r.left + 'px', top: r.top + 'px' });
    ghost.style.setProperty('--w', d.el.offsetWidth + 'px');
    document.body.appendChild(ghost);
    d.ghost = ghost;
    d.el.classList.add('dragging');
  }
  e.preventDefault();
  d.ghost.style.transform = `translate(${dx}px, ${dy}px)`;
  d.ghost.classList.toggle('armed', dy < -dragLimit(d));
}

function onHandUp(e, cancelled) {
  const d = S.drag;
  if (!d || e.pointerId !== d.id) return;
  S.drag = null;
  if (!d.active) return;   // a plain tap: the click handler takes it
  S.noClickUntil = Date.now() + 350;
  d.ghost.remove();
  d.el.classList.remove('dragging');
  const p = appPoint(e.clientX, e.clientY);
  const g = S.data && S.data.game;
  const out = !cancelled && p.y - d.y < -dragLimit(d);
  if (out && g && g.options && g.options.kind === 'turn') {
    if (d.el.classList.contains('can')) { discard(d.t, d.key === 'd'); return; }
    toast(cantDiscardMsg(g));
  }
  if (S.handDirty && S.data && S.data.game) rerenderLocal();
}

function onActionClick(e) {
  const btn = e.target.closest('[data-act]');
  const g = S.data && S.data.game;
  if (!btn || !g) return;
  const a = btn.dataset.act, o = g.options || {};
  if (a === 'riichi') { S.riichiMode = true; S.sel = null; rerenderLocal(); toast('選一張亮起的牌打出就會立直'); return; }
  if (a === 'riichi-cancel') { S.riichiMode = false; rerenderLocal(); return; }
  if (a === 'suggest') {
    const spare = (g.hints && g.hints.spare) || [];
    const pick = [];
    g.hand.forEach((t, i) => { if (pick.length < o.need && spare.includes(t)) pick.push({ key: 'h' + i, t }); });
    g.hand.forEach((t, i) => {   // not enough spare tiles: add the loneliest remaining ones
      if (pick.length < o.need && t !== '1j' && !pick.some(x => x.key === 'h' + i) &&
          g.hand.filter(x => x === t).length === 1) pick.push({ key: 'h' + i, t });
    });
    S.chSel = pick.slice(0, o.need);
    rerenderLocal();
    return;
  }
  let action = null;
  if (a === 'passsel') {
    if (S.chSel.length !== o.need) return;
    action = { type: 'pass_tiles', tiles: S.chSel.map(x => x.t) };
    S.chSel = [];
  }
  else if (a === 'blind') {
    if (!o.blind || S.chSel.length >= o.need) return;
    action = { type: 'pass_tiles', tiles: S.chSel.map(x => x.t), blind: o.need - S.chSel.length };
    S.chSel = [];
  }
  else if (a.startsWith('vote:')) action = { type: 'vote', yes: a === 'vote:1' };
  else if (a.startsWith('cour:')) action = { type: 'courtesy', n: +a.slice(5) };
  else if (a === 'mahjong') action = { type: 'mahjong' };
  else if (a.startsWith('swap:')) { const x = o.swaps[+a.slice(5)]; action = { type: 'swap', seat: x.seat, meld: x.meld }; }
  else if (a.startsWith('expose:')) action = { type: 'expose', size: +a.slice(7) };
  else if (a === 'tsumo') action = { type: 'tsumo' };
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

  // in-game chat
  $('#chatbox').addEventListener('click', e => {
    const q = e.target.closest('[data-quick]');
    if (q) act({ type: 'chat', text: q.dataset.quick });
    if (e.target.closest('[data-close-chat]')) toggleChat(false);
  });
  document.addEventListener('click', e => { if (e.target.closest('[data-open-chat]')) toggleChat(); });
  document.addEventListener('click', e => { if (e.target.closest('[data-diff]')) toggleDiff(); });

  // game
  $('#myhand').addEventListener('click', e => onHandClick(e, false));
  $('#myhand').addEventListener('dblclick', e => onHandClick(e, true));
  $('#myhand').addEventListener('pointerdown', onHandDown);
  window.addEventListener('pointermove', onHandMove, { passive: false });
  window.addEventListener('pointerup', e => onHandUp(e, false));
  window.addEventListener('pointercancel', e => onHandUp(e, true));
  $('#screen-game').addEventListener('pointerdown', onScreenTap);
  $('#actions').addEventListener('click', onActionClick);
  $('#hintbox').addEventListener('click', () => {
    const g = S.data && S.data.game;
    if (!g || g.family !== 'am' || amRoomy()) return;
    S.amHintBig = !S.amHintBig;
    renderHint(g);
  });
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
  $('#btn-exit').onclick = $('#btn-exit2').onclick = () => {
    toggleMenu(false);
    if (confirm('要離開牌桌嗎？\n之後用同一個暱稱、同一個房號加入，就能拿回座位。')) clearSession();
  };
  $('#btn-guide').onclick = () => openGuide();
  document.addEventListener('click', e => { if (e.target.closest('[data-open-guide]')) openGuide(); });
  $('#guide').addEventListener('click', e => {
    const tab = e.target.closest('[data-guide]');
    if (tab) return openGuide(tab.dataset.guide);
    if (e.target.closest('[data-close-guide]') || e.target.id === 'guide') $('#guide').classList.add('hidden');
  });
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
    if (e.key === 'Escape') {
      $('#guide').classList.add('hidden');
      $('#help').classList.add('hidden');
      S.sel = null; S.riichiMode = false; rerenderLocal();
    }
  });
  document.addEventListener('pointerdown', () => {
    if (!audioCtx) { try { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch { /* no audio */ } }
    else if (audioCtx.state === 'suspended') audioCtx.resume();
  });
  let rt = null;
  const relayout = () => {
    // typing on a turned phone: the keyboard shrinks the window; keep the layout until it closes
    const typing = S.rotated && document.activeElement && document.activeElement.matches('input');
    if (typing) return;
    applyRotation();
    if (S.data && S.data.game) renderGame(S.data);
  };
  window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(relayout, 80); });
  document.addEventListener('focusout', () => { if (S.rotated) { clearTimeout(rt); rt = setTimeout(relayout, 300); } });
  applyRotation();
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
