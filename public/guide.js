'use strict';
/* In-game reference pages: 日麻役種表, 台麻台數表, 美麻牌型卡.
   Uses tileHTML() from app.js at render time. */
(function () {
  // '123m 55z' -> [['1m','2m','3m'], ['5z','5z']]
  function parse(s) {
    return s.split(' ').filter(Boolean).map(part => {
      const out = [];
      let digits = '';
      for (const ch of part) {
        if (/[0-9]/.test(ch)) digits += ch;
        else { for (const d of digits) out.push(d + ch); digits = ''; }
      }
      return out;
    });
  }
  const ex = s => s ? `<div class="g-ex">${parse(s).map(g =>
    `<span class="g-grp">${g.map(t => tileHTML(t)).join('')}</span>`).join('')}</div>` : '';

  /* ---------------------------------------------------------------- 日麻 */
  // [name, han label, tag ('門前' = closed only, '' = may be open, or '鳴牌 −1' text), description, example]
  const JP = [
    ['1 翻', [
      ['立直', '門前', '門前聽牌時宣告，付 1000 點當供託；之後摸到什麼打什麼。'],
      ['一發', '門前', '立直後一巡內胡牌（自己下一次摸牌前，中間沒人鳴牌）。'],
      ['門前清自摸和', '門前', '沒有吃碰明槓，自己摸到胡牌。'],
      ['平和', '門前', '四組都是順子、雀頭不是役牌，而且聽的是兩面。', '234m 567m 345p 678s 99s'],
      ['斷么九', '', '全部都是 2～8 的數牌，沒有 1、9 和字牌。吃碰也算。', '234m 666p 345s 567s 88p'],
      ['一盃口', '門前', '同花色、完全一樣的兩組順子。', '223344m 567p 789s 55p'],
      ['役牌：白／發／中', '', '三元牌的刻子，每一組 1 翻。', '666z 123m 456p 789s 22p'],
      ['役牌：自風', '', '自己座位風的刻子（你是南家就是南）。', '222z 345m 678p 234s 99m'],
      ['役牌：場風', '', '這一圈的風的刻子（東風戰就是東）。', '111z 345m 678p 234s 99m'],
      ['嶺上開花', '', '槓牌之後補摸的那張牌剛好胡。'],
      ['搶槓', '', '別人加槓的那張牌剛好是你要胡的牌。'],
      ['海底摸月', '', '摸牌山最後一張牌自摸胡。'],
      ['河底撈魚', '', '胡最後一張打出來的牌。'],
    ]],
    ['2 翻', [
      ['兩立直', '門前', '第一巡（還沒有人鳴牌）就立直。取代立直。'],
      ['七對子', '門前', '七個不同的對子。固定 25 符。', '1155m 2299p 3366s 77z'],
      ['三色同順', '鳴牌 1 翻', '萬、筒、條各有一組同樣數字的順子。', '123m 123p 123s 789s 55z'],
      ['一氣通貫', '鳴牌 1 翻', '同一花色的 123、456、789。', '123p 456p 789p 234s 11z'],
      ['混全帶么九', '鳴牌 1 翻', '每一組和雀頭都含 1、9 或字牌。', '123m 789p 789s 111z 99m'],
      ['對對和', '', '四組都是刻子（或槓子）。', '222m 555p 888s 444z 66s'],
      ['三暗刻', '', '三組自己摸齊的刻子（暗刻）。', '222m 555p 888s 345s 66s'],
      ['三槓子', '', '一個人槓了三次。'],
      ['三色同刻', '', '萬、筒、條同數字的刻子。', '333m 333p 333s 567s 88p'],
      ['小三元', '', '三元牌兩組刻子＋一對。另外會再加兩個役牌的翻數。', '555z 666z 77z 123m 456p'],
      ['混老頭', '', '全部都是 1、9 和字牌。', '111m 999p 111s 222z 77z'],
    ]],
    ['3 翻', [
      ['二盃口', '門前', '兩組一盃口。不再另算七對子。', '223344m 667788p 55s'],
      ['純全帶么九', '鳴牌 2 翻', '每一組和雀頭都含 1 或 9，而且沒有字牌。', '123m 789m 123p 999s 11s'],
      ['混一色', '鳴牌 2 翻', '只有一種花色，加上字牌。', '123m 456m 789m 555z 33z'],
    ]],
    ['6 翻', [
      ['清一色', '鳴牌 5 翻', '整手只有一種花色，沒有字牌。', '123p 345p 567p 789p 99p'],
    ]],
    ['役滿', [
      ['國士無雙', '門前', '13 種么九牌各一張，其中一種成對。', '119m 19p 19s 1234567z'],
      ['四暗刻', '門前', '四組自己摸齊的刻子。', '111m 333p 555s 777s 22z'],
      ['大三元', '', '白、發、中三組都是刻子。', '555z 666z 777z 123m 44p'],
      ['小四喜', '', '風牌三組刻子＋一對。', '111z 222z 333z 44z 789m'],
      ['大四喜', '', '東南西北四組刻子。', '111z 222z 333z 444z 55m'],
      ['字一色', '', '整手都是字牌。', '111z 222z 555z 777z 33z'],
      ['綠一色', '', '只用 2、3、4、6、8 條和發。', '234s 666s 888s 666z 22s'],
      ['清老頭', '', '只有 1 和 9 的數牌。', '111m 999m 111p 999s 11s'],
      ['四槓子', '', '一個人槓了四次。'],
      ['九蓮寶燈', '門前', '同一花色 1112345678999 再加任一張同色牌。', '11123455678999m'],
      ['天和', '門前', '莊家配牌（第一次摸牌）就胡。'],
      ['地和', '門前', '閒家第一巡自摸胡，而且之前沒人鳴牌。'],
    ]],
  ];

  const ceil100 = x => Math.ceil(x / 100) * 100;
  function jpPoints() {
    const base = (han, fu) => Math.min(2000, fu * 2 ** (han + 2));
    const cell = b => {
      const child = `${fmtN(ceil100(b * 4))}<small>自摸 ${fmtN(ceil100(b))}／${fmtN(ceil100(b * 2))}</small>`;
      const dealer = `${fmtN(ceil100(b * 6))}<small>自摸 ${fmtN(ceil100(b * 2))} 全付</small>`;
      return [child, dealer];
    };
    let rows = '';
    for (const han of [1, 2, 3, 4]) {
      for (const fu of [30, 40]) {
        const b = base(han, fu);
        const [c, d] = cell(b);
        rows += `<tr><td>${han} 翻 ${fu} 符${b >= 2000 ? '（滿貫）' : ''}</td><td>${c}</td><td>${d}</td></tr>`;
      }
    }
    for (const [label, b] of [['滿貫（5 翻）', 2000], ['跳滿（6～7 翻）', 3000], ['倍滿（8～10 翻）', 4000],
      ['三倍滿（11～12 翻）', 6000], ['役滿（13 翻以上）', 8000]]) {
      const [c, d] = cell(b);
      rows += `<tr class="lim"><td>${label}</td><td>${c}</td><td>${d}</td></tr>`;
    }
    return '<table class="g-points"><thead><tr><th></th><th>閒家胡</th><th>莊家胡</th></tr></thead>' +
      `<tbody>${rows}</tbody></table>` +
      '<p class="g-note">「自摸 A／B」：閒家自摸時，其他閒家各付 A、莊家付 B。每個本場再加 300 點。</p>';
  }
  const fmtN = n => Number(n).toLocaleString('en-US');

  function itemHTML([name, han, tag, desc, example], tagClass) {
    const t = tag ? `<span class="g-tag ${tag === '門前' ? 'closed' : 'open'}">${tag === '門前' ? '門前限定' : tag}</span>` : '';
    return `<div class="g-item"><div class="g-top"><b>${name}</b>${han ? `<span class="g-val ${tagClass || ''}">${han}</span>` : ''}${t}</div>` +
      `<div class="g-desc">${desc}</div>${ex(example)}</div>`;
  }

  function jpHTML() {
    let h = '<div class="g-intro"><b>胡牌一定要有一個役。</b>寶牌、赤寶牌、裏寶牌只能加翻，不能當役。' +
      '「門前限定」＝不能吃、碰、明槓（暗槓可以）；「鳴牌 1 翻」＝吃碰後少一翻。</div>';
    for (const [han, list] of JP) {
      h += `<section class="g-sec"><h3>${han}</h3><div class="g-list">` +
        list.map(([n, tag, d, e]) => itemHTML([n, '', tag, d, e])).join('') + '</div></section>';
    }
    h += '<section class="g-sec"><h3>寶牌（不是役）</h3><div class="g-list">' +
      itemHTML(['寶牌', '', '', '指示牌的「下一張」是寶牌，手上每張 +1 翻。數牌 9→1、風 北→東、三元 中→白。', '4m 5m']) +
      itemHTML(['赤寶牌', '', '', '紅色的五萬／五筒／五條，每張 +1 翻（房間設定可以關掉）。', '0m 0p 0s']) +
      itemHTML(['裏寶牌', '', '', '立直的人胡牌時，翻開寶牌指示牌下面那張，再算一次寶牌。']) +
      itemHTML(['拔北（三麻）', '', '', '三人麻將的北可以拔出來放旁邊並補牌，每張 +1 翻。', '4z']) +
      '</div></section>';
    h += `<section class="g-sec"><h3>點數速查（榮和）</h3>${jpPoints()}</section>`;
    return h;
  }

  /* ---------------------------------------------------------------- 台麻 */
  const TW = [
    ['1 台', [
      ['莊家', '', '莊家胡牌，或閒家胡莊家的牌（只算莊家那份）。'],
      ['門清', '', '沒有吃碰明槓，胡別人打的牌。'],
      ['自摸', '', '有吃碰，自己摸到胡。'],
      ['三元牌', '', '白、發、中的刻子，每組 1 台。', '555z'],
      ['圈風／門風', '', '這一圈的風、或自己座位風的刻子，各 1 台。', '111z'],
      ['正花', '', '自己位置的花（東：春、梅；南：夏、蘭；西：秋、竹；北：冬、菊），每張 1 台。', '1f 5f'],
      ['獨聽', '', '只聽一張（邊張、嵌張、單吊）。'],
      ['海底撈月／河底撈魚', '', '摸最後一張自摸，或胡最後一張打出的牌。'],
      ['槓上開花／搶槓', '', '槓後補的牌自摸胡，或胡別人加槓的那張。'],
    ]],
    ['2 台以上', [
      ['連莊', '2n 台', '連 n 拉 n：莊家每連一次多 2 台（只算莊家那份）。'],
      ['平胡', '2 台', '五組順子、沒有字牌和花、胡別人的牌而且聽兩面。'],
      ['全求人', '2 台', '五組都是吃碰來的，單吊胡別人的牌。'],
      ['三暗刻', '2 台', '三組自己摸齊的刻子。'],
      ['花槓', '2 台', '春夏秋冬或梅蘭竹菊一整組。', '1234f'],
      ['門清自摸', '3 台', '沒有吃碰，自己摸到胡（取代門清＋自摸）。'],
      ['碰碰胡', '4 台', '五組都是刻子。', '222m 555p 888s 111z 333z 66s'],
      ['小三元', '4 台', '三元牌兩組刻子＋一對。', '555z 666z 77z'],
      ['混一色', '4 台', '一種花色加字牌。'],
      ['四暗刻', '5 台', '四組自己摸齊的刻子。'],
    ]],
    ['大牌', [
      ['五暗刻', '8 台', '五組自己摸齊的刻子。'],
      ['大三元', '8 台', '白、發、中三組刻子。', '555z 666z 777z'],
      ['小四喜', '8 台', '風牌三組刻子＋一對。'],
      ['清一色', '8 台', '整手只有一種花色。'],
      ['八仙過海', '8 台', '八張花全部到手（直接胡）。', '12345678f'],
      ['大四喜', '16 台', '東南西北四組刻子。'],
      ['字一色', '16 台', '整手都是字牌。'],
      ['地胡', '16 台', '閒家第一巡就胡。'],
      ['天胡', '24 台', '莊家配牌就胡。'],
    ]],
  ];

  function twHTML() {
    let h = '<div class="g-intro">16 張，<b>五組＋一對</b>就能胡，不需要台數。' +
      '結算：<b>底＋台數×每台</b>（房間設定）。自摸三家都付；放槍只有放槍的人付。</div>';
    for (const [title, list] of TW) {
      h += `<section class="g-sec"><h3>${title}</h3><div class="g-list">` +
        list.map(([n, v, d, e]) => itemHTML([n, v, '', d, e], 'tai')).join('') + '</div></section>';
    }
    return h;
  }

  /* ---------------------------------------------------------------- 美麻牌型卡 */
  const SUIT_ORDER = ['m', 'p', 's'];
  const DRAGON_OF = { m: '7z', s: '6z', p: '5z' };    // 中↔萬、發↔條、白↔筒
  const SYM = { 花: '9f', 東: '1z', 南: '2z', 西: '3z', 北: '4z', 白: '5z', 發: '6z', 中: '7z' };

  // One display tile for a card symbol, using A=萬 B=筒 C=條 and the lowest shift.
  function cardTile(sym, suit) {
    if (SYM[sym]) return SYM[sym];
    const s = SUIT_ORDER['ABC'.indexOf(suit)] || 'm';
    if (sym === 'D') return DRAGON_OF[s];
    return sym + s;
  }

  function cardHandHTML(hd, done) {
    const groups = hd.tokens.map(tok => {
      const tiles = [];
      for (const [sym, cnt] of tok.runs) for (let i = 0; i < cnt; i++) tiles.push(cardTile(sym, tok.suit));
      return `<span class="g-grp s${tok.suit || 'x'}">${tiles.map(t => tileHTML(t)).join('')}</span>`;
    }).join('');
    const chips = [];
    if (hd.shift) chips.push('數字可平移');
    if (hd.free) chips.push('任一數字');
    return `<div class="am-hand ${done ? 'mine' : ''}">` +
      `<div class="am-top"><span class="am-id">${hd.id}</span><b>${esc2(hd.name)}</b>` +
      `<span class="am-val">${hd.value}</span><span class="am-xc ${hd.concealed ? 'c' : 'x'}">${hd.concealed ? 'C 門清' : 'X 可碰'}</span>` +
      '</div>' +
      `<div class="g-ex am-tiles">${groups}</div>` +
      `<div class="am-note">${chips.map(c => `<span class="am-chip">${c}</span>`).join('')}${esc2(hd.note || '')}</div></div>`;
  }
  const esc2 = s => String(s ?? '').replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function amHTML(card) {
    if (!card) return '<p>牌型卡載入中…</p>';
    let h = '<div class="g-intro">美國麻將只能用<b>卡上的牌型</b>胡牌（每局 14 張）。' +
      '圖上的花色只是範例：<b>不同顏色框＝不同花色</b>，可以換成任何花色組合；龍跟花色配對：<b>中＝萬、發＝條、白＝筒</b>。' +
      '<b>百搭</b>可以代替 3 張以上那一組裡的任何牌，不能當單張或對子。' +
      '<b>X</b> 的牌型可以碰／槓別人打的牌（沒有吃）；<b>C</b> 只能門清（最後一張胡牌例外）。分數＝胡牌時的基本分。</div>';
    h += '<div class="am-legend"><span class="g-grp sA">A 第一種花色</span><span class="g-grp sB">B 第二種</span><span class="g-grp sC">C 第三種</span></div>';
    for (const sec of card.sections) {
      h += `<section class="g-sec"><h3>${esc2(sec.title)}</h3>${sec.sub ? `<p class="g-sub">${esc2(sec.sub)}</p>` : ''}<div class="am-list">` +
        sec.hands.map(hd => cardHandHTML(hd)).join('') + '</div></section>';
    }
    h += '<section class="g-sec"><h3>換牌（開局）</h3><ul class="g-ul">' +
      '<li><b>第一輪（一定要換）</b>：每人選 3 張，依序傳給右家 → 對家 → 左家。</li>' +
      '<li><b>第二輪（可以不換）</b>：四家都同意才換，順序反過來：左家 → 對家 → 右家。只要一人不要就跳過。</li>' +
      '<li><b>盲傳</b>：每一輪的最後一次（第一輪傳左家、第二輪傳右家），可以把這次別人傳給你的牌不看，拿 1～3 張直接傳出去，不夠的從手牌補滿 3 張。</li>' +
      '<li><b>禮貌換牌（可以不換）</b>：最後跟對家互換 0～3 張，兩人說的張數取比較少的。</li>' +
      '<li>百搭不能傳出。房主可以改成「只換第一輪」或「不換牌」。</li></ul></section>';
    h += '<section class="g-sec"><h3>結算</h3><ul class="g-ul">' +
      '<li>胡別人打的牌：放槍的人付 <b>2 倍</b>分數，另外兩家各付 1 倍。</li>' +
      '<li>自摸：三家各付 <b>2 倍</b>。</li>' +
      '<li>整手沒有用到百搭（無百搭）：分數再 <b>×2</b>（只有單張／對子的牌型不加倍）。</li>' +
      '<li>牌摸完沒人胡：這局不算分，換下一家當莊。</li></ul></section>';
    return h;
  }

  const TABS = [['jp', '日麻役種'], ['tw', '台麻台數'], ['am', '美麻牌型卡']];

  function html(family, ctx = {}) {
    const body = family === 'tw' ? twHTML() : family === 'am' ? amHTML(ctx.card) : jpHTML();
    const tabs = TABS.map(([k, l]) => `<button class="g-tab ${k === family ? 'on' : ''}" data-guide="${k}">${l}</button>`).join('');
    return `<div class="modal-card guide-card"><div class="g-head"><div class="g-tabs">${tabs}</div>` +
      '<button class="icon-btn g-close" data-close-guide title="關閉">✕</button></div>' +
      `<div class="g-body">${body}</div></div>`;
  }

  window.Guide = { html };
})();
