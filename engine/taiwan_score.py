"""Taiwanese 16-tile mahjong: 台數 evaluation (common rule set)."""
from dataclasses import dataclass, field

from .agari import decompose
from .riichi_score import meld_tiles
from .tiles import DRAGONS, WINDS, FLOWER_NAMES, HONOR_NAMES, WIND_CN, counts_of, kind


@dataclass
class TwContext:
    seat_index: int           # 0=東 1=南 2=西 3=北 (relative to dealer)
    round_wind: int           # tile kind 27..30
    tsumo: bool
    flowers: list = field(default_factory=list)
    single_wait: bool = False   # 獨聽
    haitei: bool = False
    houtei: bool = False
    rinshan: bool = False
    chankan: bool = False
    tenhou: bool = False
    chiihou: bool = False


def flower_items(flowers, seat_index):
    if len(flowers) == 8:
        return [('八仙過海', 8)]
    nums = {int(f[0]) for f in flowers}
    items = []
    for start, label in ((1, '春夏秋冬'), (5, '梅蘭竹菊')):
        group = range(start, start + 4)
        if all(i in nums for i in group):
            items.append(('花槓（%s）' % label, 2))
        else:
            mine = start + seat_index
            if mine in nums:
                items.append(('正花 ' + FLOWER_NAMES[mine - 1], 1))
    return items


def evaluate(hand, melds, win_tile, ctx):
    """hand: concealed tiles INCLUDING the winning tile.  None if not complete."""
    c = counts_of(hand)
    decs = decompose(c)
    if not decs:
        return None
    wk = kind(win_tile)
    menzen = all(m['type'] == 'ankan' for m in melds)
    open_melds = sum(1 for m in melds if m['type'] != 'ankan')
    all_tiles = list(hand) + [t for m in melds for t in meld_tiles(m)]
    ac = counts_of(all_tiles)
    honors = any(ac[27:34])
    seat_wind = 27 + ctx.seat_index

    mg = []
    for m in melds:
        ks = sorted(kind(t) for t in meld_tiles(m))
        if m['type'] == 'chi':
            mg.append(('s', ks[0], True))
        elif m['type'] == 'pon':
            mg.append(('t', ks[0], True))
        else:
            mg.append(('k', ks[0], m['type'] != 'ankan'))

    common = []
    if ctx.tenhou:
        common.append(('天胡', 24))
    if ctx.chiihou:
        common.append(('地胡', 16))
    if menzen and ctx.tsumo:
        common.append(('門清自摸', 3))
    elif menzen:
        common.append(('門清', 1))
    elif ctx.tsumo:
        common.append(('自摸', 1))
    if open_melds == 5 and not ctx.tsumo:
        common.append(('全求人', 2))
    suits = {k // 9 for k in range(27) if ac[k]}
    if not suits:
        common.append(('字一色', 16))
    elif len(suits) == 1:
        common.append(('混一色', 4) if honors else ('清一色', 8))
    common += flower_items(ctx.flowers, ctx.seat_index)
    if ctx.haitei:
        common.append(('海底撈月', 1))
    if ctx.houtei:
        common.append(('河底撈魚', 1))
    if ctx.rinshan:
        common.append(('槓上開花', 1))
    if ctx.chankan:
        common.append(('搶槓', 1))

    best = None
    for pair, groups in decs:
        cg = [(t, k, False) for t, k in groups]
        assigns, seen = [], set()
        if pair == wk:
            assigns.append(('pair', -1))
        for idx, (t, k, _) in enumerate(cg):
            if (t == 't' and k == wk) or (t == 's' and k <= wk <= k + 2):
                if (t, k) not in seen:
                    seen.add((t, k))
                    assigns.append((t, idx))
        for atype, idx in assigns:
            gs = list(cg)
            if atype == 'pair':
                wait = 'tanki'
            elif atype == 't':
                wait = 'shanpon'
                if not ctx.tsumo:
                    gs[idx] = ('t', gs[idx][1], True)
            else:
                k = gs[idx][1]
                if wk == k + 1:
                    wait = 'kanchan'
                elif wk == k:
                    wait = 'penchan' if k % 9 == 6 else 'ryanmen'
                else:
                    wait = 'penchan' if k % 9 == 0 else 'ryanmen'
            allg = gs + mg
            seqs = [g for g in allg if g[0] == 's']
            trips = [g for g in allg if g[0] in 'tk']
            tk = [g[1] for g in trips]
            items = list(common)
            if (not ctx.flowers and not honors and len(seqs) == 5 and not ctx.tsumo
                    and wait == 'ryanmen' and not ctx.single_wait):
                items.append(('平胡', 2))
            if len(trips) == 5:
                items.append(('碰碰胡', 4))
            ankou = sum(1 for g in trips if not g[2])
            if ankou >= 5:
                items.append(('五暗刻', 8))
            elif ankou == 4:
                items.append(('四暗刻', 5))
            elif ankou == 3:
                items.append(('三暗刻', 2))
            nd = sum(1 for k in tk if k in DRAGONS)
            if nd == 3:
                items.append(('大三元', 8))
            elif nd == 2 and pair in DRAGONS:
                items.append(('小三元', 4))
            else:
                for k in tk:
                    if k in DRAGONS:
                        items.append(('三元牌 ' + HONOR_NAMES[k - 27], 1))
            nw = sum(1 for k in tk if k in WINDS)
            if nw == 4:
                items.append(('大四喜', 16))
            elif nw == 3 and pair in WINDS:
                items.append(('小四喜', 8))
            else:
                for k in tk:
                    if k == ctx.round_wind:
                        items.append(('圈風 ' + WIND_CN[k - 27], 1))
                    if k == seat_wind:
                        items.append(('門風 ' + WIND_CN[k - 27], 1))
            if ctx.single_wait:
                items.append(('獨聽', 1))
            total = sum(v for _, v in items)
            if best is None or total > best['total']:
                best = {'items': items, 'total': total}
    best['yaku'] = [{'name': n, 'val': '%d 台' % v} for n, v in best['items']]
    return best
