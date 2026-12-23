"""Japanese riichi hand evaluation: yaku, han, fu and base points."""
from collections import Counter
from dataclasses import dataclass, field

from .agari import decompose, is_chiitoi, is_kokushi
from .tiles import (DRAGONS, HAKU, HATSU, CHUN, WINDS, YAOCHU, WIND_CN, counts_of,
                    dora_from_indicator, is_red, is_yaochu, kind)

GREEN = {19, 20, 21, 23, 25, HATSU}          # 2s 3s 4s 6s 8s 發
DRAGON_CN = {HAKU: '白', HATSU: '發', CHUN: '中'}


@dataclass
class JpContext:
    seat_wind: int            # tile kind 27..30
    round_wind: int           # tile kind 27..30
    tsumo: bool
    riichi: bool = False
    double_riichi: bool = False
    ippatsu: bool = False
    haitei: bool = False
    houtei: bool = False
    rinshan: bool = False
    chankan: bool = False
    tenhou: bool = False
    chiihou: bool = False
    dora_indicators: list = field(default_factory=list)
    ura_indicators: list = field(default_factory=list)
    kita: int = 0
    sanma: bool = False


def meld_tiles(m):
    return list(m['tiles']) + ([m['added']] if m.get('added') else [])


def _meld_groups(melds):
    gs = []
    for m in melds:
        ks = sorted(kind(t) for t in meld_tiles(m))
        typ = m['type']
        if typ == 'chi':
            gs.append(('s', ks[0], True))
        elif typ == 'pon':
            gs.append(('t', ks[0], True))
        elif typ == 'ankan':
            gs.append(('k', ks[0], False))
        else:                                   # minkan / kakan
            gs.append(('k', ks[0], True))
    return gs


def ceil10(x):
    return -(-x // 10) * 10


def ceil100(x):
    return -(-x // 100) * 100


def base_points(han, fu):
    if han >= 13:
        return 8000
    if han >= 11:
        return 6000
    if han >= 8:
        return 4000
    if han >= 6:
        return 3000
    if han >= 5:
        return 2000
    return min(2000, fu * 2 ** (han + 2))


def limit_label(han, base, yakuman):
    if yakuman:
        return '役滿' if yakuman == 1 else '%d倍役滿' % yakuman
    if han >= 13:
        return '累計役滿'
    if han >= 11:
        return '三倍滿'
    if han >= 8:
        return '倍滿'
    if han >= 6:
        return '跳滿'
    if base >= 2000:
        return '滿貫'
    return ''


def _dora(all_tiles, ctx):
    ks = [kind(t) for t in all_tiles] + [30] * ctx.kita   # 拔北 tiles are 北
    c = Counter(ks)
    dora = sum(c[dora_from_indicator(kind(i), ctx.sanma)] for i in ctx.dora_indicators)
    aka = sum(1 for t in all_tiles if is_red(t))
    ura = 0
    if ctx.riichi or ctx.double_riichi:
        ura = sum(c[dora_from_indicator(kind(i), ctx.sanma)] for i in ctx.ura_indicators)
    return dora, aka, ura, ctx.kita


def _situational(ctx, menzen):
    y = []
    if ctx.double_riichi:
        y.append(('兩立直', 2))
    elif ctx.riichi:
        y.append(('立直', 1))
    if ctx.ippatsu and (ctx.riichi or ctx.double_riichi):
        y.append(('一發', 1))
    if ctx.tsumo and menzen:
        y.append(('門前清自摸和', 1))
    if ctx.haitei and ctx.tsumo:
        y.append(('海底摸月', 1))
    if ctx.houtei and not ctx.tsumo:
        y.append(('河底撈魚', 1))
    if ctx.rinshan and ctx.tsumo:
        y.append(('嶺上開花', 1))
    if ctx.chankan:
        y.append(('搶槓', 1))
    return y


def _situational_yakuman(ctx):
    y = []
    if ctx.tenhou:
        y.append('天和')
    if ctx.chiihou:
        y.append('地和')
    return y


def _flush_yaku(ac, menzen):
    suits = {k // 9 for k in range(27) if ac[k]}
    honors = any(ac[27:34])
    if len(suits) == 1:
        if honors:
            return [('混一色', 3 if menzen else 2)]
        return [('清一色', 6 if menzen else 5)]
    return []


def _terminal_yaku(ac):
    """混老頭 (all terminals+honours, both present)."""
    if any(ac[k] for k in range(34) if k not in YAOCHU):
        return []
    honors = any(ac[27:34])
    terms = any(ac[k] for k in YAOCHU if k < 27)
    if honors and terms:
        return [('混老頭', 2)]
    return []


def _pack(yaku, fu, dora_info, yakuman_names=None):
    """Build the final result dict."""
    if yakuman_names:
        n = len(yakuman_names)
        return {
            'yaku': [{'name': y, 'val': '役滿'} for y in yakuman_names],
            'han': 13 * n, 'fu': fu, 'yakuman': n, 'base': 8000 * n,
            'label': limit_label(0, 0, n),
        }
    han = sum(h for _, h in yaku)
    out = [{'name': y, 'val': '%d 翻' % h} for y, h in yaku]
    dora, aka, ura, kita = dora_info
    for name, v in (('寶牌', dora), ('赤寶牌', aka), ('裏寶牌', ura), ('拔北寶牌', kita)):
        if v:
            out.append({'name': name, 'val': '%d 翻' % v})
            han += v
    base = base_points(han, fu)
    return {'yaku': out, 'han': han, 'fu': fu, 'yakuman': 0, 'base': base,
            'label': limit_label(han, base, 0)}


def _key(r):
    return (r['base'], r['han'], r['fu'])


def evaluate(hand, melds, win_tile, ctx):
    """hand: concealed tiles INCLUDING the winning tile.

    Returns the best-scoring interpretation, or None when the hand is not
    complete or has no yaku.
    """
    c = counts_of(hand)
    wk = kind(win_tile)
    menzen = all(m['type'] == 'ankan' for m in melds)
    all_tiles = list(hand) + [t for m in melds for t in meld_tiles(m)]
    ac = counts_of(all_tiles)
    mg = _meld_groups(melds)
    sit = _situational(ctx, menzen)
    sit_ym = _situational_yakuman(ctx)
    dora_info = _dora(all_tiles, ctx)
    best = None

    def consider(r):
        nonlocal best
        if r is not None and (best is None or _key(r) > _key(best)):
            best = r

    if not melds and is_kokushi(c):
        consider(_pack([], 0, dora_info, ['國士無雙'] + sit_ym))

    if not melds and is_chiitoi(c):
        ym = list(sit_ym)
        if all(ac[k] == 0 for k in range(27)):
            ym.append('字一色')
        if ym:
            consider(_pack([], 25, dora_info, ym))
        else:
            yaku = sit + [('七對子', 2)]
            if all(ac[k] == 0 for k in YAOCHU):
                yaku.append(('斷么九', 1))
            yaku += _terminal_yaku(ac)
            yaku += _flush_yaku(ac, True)
            consider(_pack(yaku, 25, dora_info))

    for pair, groups in decompose(c):
        cg = [(t, k, False) for (t, k) in groups]
        seen = set()
        assigns = []
        if pair == wk:
            assigns.append(('pair', -1))
        for idx, (t, k, _) in enumerate(cg):
            if (t == 't' and k == wk) or (t == 's' and k <= wk <= k + 2):
                if (t, k) not in seen:
                    seen.add((t, k))
                    assigns.append((t, idx))
        for a in assigns:
            consider(_eval_standard(pair, cg, mg, a, wk, ctx, menzen, ac, c,
                                    sit, sit_ym, dora_info, bool(melds)))
    return best


def _eval_standard(pair, cg, mg, assign, wk, ctx, menzen, ac, c, sit, sit_ym,
                   dora_info, has_melds):
    groups = list(cg)
    atype, idx = assign
    if atype == 'pair':
        wait = 'tanki'
    elif atype == 't':
        wait = 'shanpon'
        if not ctx.tsumo:                       # ron-completed triplet is "open"
            groups[idx] = ('t', groups[idx][1], True)
    else:
        k = groups[idx][1]
        if wk == k + 1:
            wait = 'kanchan'
        elif wk == k:
            wait = 'penchan' if k % 9 == 6 else 'ryanmen'
        else:
            wait = 'penchan' if k % 9 == 0 else 'ryanmen'
    allg = groups + mg
    seqs = [g for g in allg if g[0] == 's']
    trips = [g for g in allg if g[0] in 'tk']
    tk = [g[1] for g in trips]
    ankou = sum(1 for g in trips if not g[2])
    kongs = sum(1 for g in allg if g[0] == 'k')
    n_dragon = sum(1 for k in tk if k in DRAGONS)
    n_wind = sum(1 for k in tk if k in WINDS)

    # ---- yakuman ----
    ym = list(sit_ym)
    if ankou == 4:
        ym.append('四暗刻')
    if n_dragon == 3:
        ym.append('大三元')
    if n_wind == 4:
        ym.append('大四喜')
    elif n_wind == 3 and pair in WINDS:
        ym.append('小四喜')
    if all(ac[k] == 0 for k in range(27)):
        ym.append('字一色')
    if all(ac[k] == 0 for k in range(34) if k not in GREEN):
        ym.append('綠一色')
    if all(ac[k] == 0 for k in range(34) if k not in YAOCHU or k >= 27):
        ym.append('清老頭')
    if kongs == 4:
        ym.append('四槓子')
    if not has_melds:
        suits = {k // 9 for k in range(27) if c[k]}
        if len(suits) == 1 and not any(c[27:34]):
            s = suits.pop()
            cc = c[s * 9:s * 9 + 9]
            need = [3, 1, 1, 1, 1, 1, 1, 1, 3]
            if all(cc[i] >= need[i] for i in range(9)):
                ym.append('九蓮寶燈')
    if ym:
        return _pack([], 0, dora_info, ym)

    # ---- regular yaku ----
    yaku = list(sit)
    yakuhai_pair = pair in DRAGONS or pair == ctx.seat_wind or pair == ctx.round_wind
    pinfu = menzen and len(seqs) == 4 and not yakuhai_pair and wait == 'ryanmen'
    if pinfu:
        yaku.append(('平和', 1))
    if all(ac[k] == 0 for k in YAOCHU):
        yaku.append(('斷么九', 1))
    if menzen:
        peiko = sum(v // 2 for v in Counter(g[1] for g in seqs).values())
        if peiko >= 2:
            yaku.append(('二盃口', 3))
        elif peiko == 1:
            yaku.append(('一盃口', 1))
    for k in tk:
        if k in DRAGONS:
            yaku.append(('役牌 ' + DRAGON_CN[k], 1))
        if k == ctx.seat_wind:
            yaku.append(('自風 ' + WIND_CN[k - 27], 1))
        if k == ctx.round_wind:
            yaku.append(('場風 ' + WIND_CN[k - 27], 1))
    sk = {g[1] for g in seqs}
    if any(all(s * 9 + n in sk for s in range(3)) for n in range(7)):
        yaku.append(('三色同順', 2 if menzen else 1))
    if any({s * 9, s * 9 + 3, s * 9 + 6} <= sk for s in range(3)):
        yaku.append(('一氣通貫', 2 if menzen else 1))

    def has_yao(g):
        t, k, _ = g
        return (k % 9 in (0, 6)) if t == 's' else is_yaochu(k)

    if seqs and is_yaochu(pair) and all(has_yao(g) for g in allg):
        if any(ac[27:34]):
            yaku.append(('混全帶么九', 2 if menzen else 1))
        else:
            yaku.append(('純全帶么九', 3 if menzen else 2))
    if len(trips) == 4:
        yaku.append(('對對和', 2))
    if ankou == 3:
        yaku.append(('三暗刻', 2))
    if kongs == 3:
        yaku.append(('三槓子', 2))
    ts = set(tk)
    if any(all(s * 9 + n in ts for s in range(3)) for n in range(9)):
        yaku.append(('三色同刻', 2))
    yaku += _terminal_yaku(ac)
    if n_dragon == 2 and pair in DRAGONS:
        yaku.append(('小三元', 2))
    yaku += _flush_yaku(ac, menzen)
    if not yaku:
        return None

    # ---- fu ----
    if pinfu:
        fu = 20 if ctx.tsumo else 30
    else:
        fu = 20
        if menzen and not ctx.tsumo:
            fu += 10
        if ctx.tsumo:
            fu += 2
        for t, k, opened in trips:
            f = 2
            if is_yaochu(k):
                f *= 2
            if not opened:
                f *= 2
            if t == 'k':
                f *= 4
            fu += f
        if pair in DRAGONS:
            fu += 2
        if pair == ctx.seat_wind:
            fu += 2
        if pair == ctx.round_wind:
            fu += 2
        if wait in ('kanchan', 'penchan', 'tanki'):
            fu += 2
        fu = max(30, ceil10(fu))
    return _pack(yaku, fu, dora_info)
