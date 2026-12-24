// Original SVG tile faces. Each face is cached as a data: URL.
'use strict';
(function () {
  const FONT = "'Noto Serif TC','Noto Serif CJK TC','Source Han Serif TC','PMingLiU','MingLiU','Songti TC','STSong','Microsoft JhengHei',serif";
  const BLUE = '#1d4f91', GREEN = '#15803d', RED = '#c62828', INK = '#1b1b1b';
  const DARK = { [GREEN]: '#0b5a27', [RED]: '#8e1b1b', [BLUE]: '#123566' };
  const NUM = '一二三四五六七八九';
  const cache = {};

  const svg = inner =>
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 60 82">${inner}</svg>`;
  const text = (x, y, size, fill, s, extra = '') =>
    `<text x="${x}" y="${y}" font-size="${size}" text-anchor="middle" font-family="${FONT}" font-weight="700" fill="${fill}" ${extra}>${s}</text>`;

  function man(n, red) {
    return text(30, 37, 30, red ? RED : INK, NUM[n - 1]) + text(30, 73, 30, RED, '萬');
  }

  function circle(cx, cy, r, c) {
    return `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${c}"/>` +
      `<circle cx="${cx}" cy="${cy}" r="${(r * 0.74).toFixed(2)}" fill="#fff"/>` +
      `<circle cx="${cx}" cy="${cy}" r="${(r * 0.55).toFixed(2)}" fill="${c}"/>` +
      `<circle cx="${cx}" cy="${cy}" r="${(r * 0.2).toFixed(2)}" fill="#fff"/>`;
  }

  const PIN = {
    2: [[30, 23, 12, BLUE], [30, 59, 12, GREEN]],
    3: [[15, 17, 10, BLUE], [30, 41, 10, RED], [45, 65, 10, GREEN]],
    4: [[18, 23, 10.5, BLUE], [42, 23, 10.5, GREEN], [18, 59, 10.5, GREEN], [42, 59, 10.5, BLUE]],
    5: [[16, 17, 10, BLUE], [44, 17, 10, GREEN], [30, 41, 10, RED], [16, 65, 10, GREEN], [44, 65, 10, BLUE]],
    6: [[18, 15, 9, GREEN], [42, 15, 9, GREEN], [18, 44, 9, RED], [42, 44, 9, RED], [18, 67, 9, RED], [42, 67, 9, RED]],
    7: [[14, 11, 7.5, GREEN], [30, 19, 7.5, GREEN], [46, 27, 7.5, GREEN],
        [18, 48, 8.5, RED], [42, 48, 8.5, RED], [18, 68, 8.5, RED], [42, 68, 8.5, RED]],
    8: [[18, 12, 8, BLUE], [42, 12, 8, BLUE], [18, 31, 8, BLUE], [42, 31, 8, BLUE],
        [18, 51, 8, BLUE], [42, 51, 8, BLUE], [18, 70, 8, BLUE], [42, 70, 8, BLUE]],
    9: [[14, 16, 8, BLUE], [30, 16, 8, BLUE], [46, 16, 8, BLUE],
        [14, 41, 8, RED], [30, 41, 8, RED], [46, 41, 8, RED],
        [14, 66, 8, GREEN], [30, 66, 8, GREEN], [46, 66, 8, GREEN]],
  };

  function pin(n, red) {
    if (n === 1) {
      let s = `<circle cx="30" cy="41" r="22" fill="${GREEN}"/>`;
      for (let i = 0; i < 12; i++) {
        const a = i * Math.PI / 6;
        s += `<circle cx="${(30 + 18.5 * Math.cos(a)).toFixed(2)}" cy="${(41 + 18.5 * Math.sin(a)).toFixed(2)}" r="2" fill="#fff"/>`;
      }
      return s + `<circle cx="30" cy="41" r="15" fill="#fff"/><circle cx="30" cy="41" r="12.5" fill="${RED}"/>` +
        `<circle cx="30" cy="41" r="8" fill="#fff"/><circle cx="30" cy="41" r="5.5" fill="${BLUE}"/>`;
    }
    return PIN[n].map(([x, y, r, c]) => circle(x, y, r, red ? RED : c)).join('');
  }

  // rot: degrees clockwise around the stick's center (used by the slanted sticks of 8 bamboo).
  function stick(x, y, h, c, w = 7, rot = 0) {
    const body = `<rect x="${x - w / 2}" y="${y}" width="${w}" height="${h}" rx="3.2" fill="${c}"/>` +
      `<rect x="${x - 0.9}" y="${y + 2.5}" width="1.8" height="${h - 5}" rx=".9" fill="#fff" opacity=".45"/>` +
      `<rect x="${x - w / 2 - 0.6}" y="${y + h / 2 - 1.3}" width="${w + 1.2}" height="2.6" rx="1" fill="${DARK[c]}"/>`;
    return rot ? `<g transform="rotate(${rot} ${x} ${y + h / 2})">${body}</g>` : body;
  }

  const SOU = {
    2: [[30, 7, 31], [30, 44, 31]],
    3: [[30, 7, 31], [17, 44, 31], [43, 44, 31]],
    4: [[18, 7, 31], [42, 7, 31], [18, 44, 31], [42, 44, 31]],
    5: [[14, 7, 31], [46, 7, 31], [30, 25.5, 31, RED], [14, 44, 31], [46, 44, 31]],
    6: [[14, 7, 31], [30, 7, 31], [46, 7, 31], [14, 44, 31], [30, 44, 31], [46, 44, 31]],
    7: [[30, 3, 22, RED], [14, 29, 22], [30, 29, 22], [46, 29, 22], [14, 55, 22], [30, 55, 22], [46, 55, 22]],
    // Standard 8 bamboo: upright sticks at the sides; the middle sticks lean ~31° and run from
    // the side sticks to the center line: an upside-down M on top, an M below.
    8: [[10, 7, 31], [22.2, 5.6, 27.4, 0, 30.8], [37.8, 5.6, 27.4, 0, -30.8], [50, 7, 31],
        [10, 44, 31], [22.2, 49.1, 27.4, 0, -30.8], [37.8, 49.1, 27.4, 0, 30.8], [50, 44, 31]],
    9: [[14, 4, 22], [30, 4, 22, RED], [46, 4, 22], [14, 30, 22], [30, 30, 22, RED], [46, 30, 22],
        [14, 56, 22], [30, 56, 22, RED], [46, 56, 22]],
  };

  function sou(n, red) {
    if (n === 1) {
      return `<path d="M30 70 C 18 58, 14 40, 22 22 C 26 14, 34 14, 38 22 C 46 40, 42 58, 30 70 Z" fill="${GREEN}"/>` +
        `<path d="M30 66 L30 24" stroke="#fff" stroke-width="1.6" opacity=".6"/>` +
        `<path d="M30 48 L21 38 M30 40 L39 31 M30 56 L39 47" stroke="#fff" stroke-width="1.4" opacity=".6"/>` +
        `<circle cx="30" cy="15" r="5.5" fill="${RED}"/><circle cx="30" cy="15" r="2" fill="#fff"/>` +
        `<rect x="27" y="68" width="6" height="8" rx="2" fill="${DARK[GREEN]}"/>`;
    }
    const w = n === 8 ? 6 : 7;
    return SOU[n].map(([x, y, h, c, rot]) => stick(x, y, h, red ? RED : (c || GREEN), w, rot)).join('');
  }

  const HON = [['東', INK], ['南', INK], ['西', INK], ['北', INK], null, ['發', GREEN], ['中', RED]];

  function honor(n) {
    if (n === 5) {
      return `<rect x="12" y="13" width="36" height="56" rx="3" fill="none" stroke="${BLUE}" stroke-width="3.6"/>` +
        `<rect x="17.5" y="18.5" width="25" height="45" rx="2" fill="none" stroke="${BLUE}" stroke-width="1.4"/>`;
    }
    const [ch, c] = HON[n - 1];
    return text(30, 57, 42, c, ch);
  }

  const FLW = [['春', '#2e7d32'], ['夏', '#c62828'], ['秋', '#e65100'], ['冬', '#1565c0'],
               ['梅', '#ad1457'], ['蘭', '#6a1b9a'], ['竹', '#2e7d32'], ['菊', '#b7791f']];

  function flower(n) {
    const [ch, c] = FLW[n - 1];
    const num = ((n - 1) % 4) + 1;
    return `<circle cx="13" cy="13" r="8" fill="${c}"/>` + text(13, 17.5, 12, '#fff', num) +
      text(31, 56, 36, c, ch) +
      `<path d="M14 70 Q30 63 46 70" stroke="${c}" stroke-width="2" fill="none" opacity=".6"/>`;
  }

  // American mahjong: one generic flower (9f) and the joker (1j), both drawn for this game.
  function anyFlower() {
    let s = '';
    for (let i = 0; i < 5; i++) {
      const a = -Math.PI / 2 + i * 2 * Math.PI / 5;
      s += `<ellipse cx="${(30 + 10 * Math.cos(a)).toFixed(2)}" cy="${(31 + 10 * Math.sin(a)).toFixed(2)}" rx="8.5" ry="7" ` +
        `transform="rotate(${(a * 180 / Math.PI + 90).toFixed(1)} ${(30 + 10 * Math.cos(a)).toFixed(2)} ${(31 + 10 * Math.sin(a)).toFixed(2)})" fill="#d94c7a"/>`;
    }
    return s + '<circle cx="30" cy="31" r="6.5" fill="#f4c542"/><circle cx="30" cy="31" r="2.6" fill="#b7791f"/>' +
      '<path d="M30 44 Q27 52 30 58" stroke="#2e7d32" stroke-width="2.2" fill="none"/>' +
      '<path d="M29 52 Q22 48 19 51 Q24 55 29 53 Z" fill="#2e7d32"/>' +
      text(30, 77, 17, '#2e7d32', '花');
  }

  function joker() {
    const pts = [];
    for (let i = 0; i < 10; i++) {
      const r = i % 2 ? 4.2 : 10, a = -Math.PI / 2 + i * Math.PI / 5;
      pts.push(`${(30 + r * Math.cos(a)).toFixed(2)},${(17 + r * Math.sin(a)).toFixed(2)}`);
    }
    return '<rect x="6" y="4" width="48" height="74" rx="7" fill="none" stroke="#7b1fa2" stroke-width="2.4"/>' +
      `<polygon points="${pts.join(' ')}" fill="#f2b705" stroke="#b7791f" stroke-width="1"/>` +
      text(30, 50, 23, '#7b1fa2', '百') + text(30, 73, 23, '#c62828', '搭');
  }

  function face(t) {
    if (!t) return '';
    if (cache[t]) return cache[t];
    let n = +t[0];
    const s = t[1];
    const red = n === 0;
    if (red) n = 5;
    let inner = '';
    if (s === 'm') inner = man(n, red);
    else if (s === 'p') inner = pin(n, red);
    else if (s === 's') inner = sou(n, red);
    else if (s === 'z') inner = honor(n);
    else if (s === 'f') inner = n === 9 ? anyFlower() : flower(n);
    else if (s === 'j') inner = joker();
    cache[t] = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg(inner));
    return cache[t];
  }

  window.TileArt = { face };
})();
