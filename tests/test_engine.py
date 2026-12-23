"""Engine tests: scoring examples + randomized full games.

Run:  python -m tests.test_engine
"""
import random
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine import riichi_score as jps, taiwan_score as tws  # noqa: E402
from engine.game import Game, GameError  # noqa: E402
from engine.tiles import EAST, SOUTH  # noqa: E402


def T(s):
    """'123m456p11z' -> ['1m','2m','3m','4p','5p','6p','1z','1z']"""
    out, digits = [], ''
    for ch in s:
        if ch.isdigit():
            digits += ch
        else:
            out += [d + ch for d in digits]
            digits = ''
    return out


def jp(hand, win, melds=(), **kw):
    ctx = jps.JpContext(seat_wind=kw.pop('seat', SOUTH), round_wind=kw.pop('rnd', EAST),
                        tsumo=kw.pop('tsumo', False), **kw)
    return jps.evaluate(T(hand), list(melds), win, ctx)


def names(r):
    return sorted(y['name'] for y in r['yaku'])


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_jp_scoring():
    # 平和 ron, 30 fu 1 han = 1000 (non-dealer)
    r = jp('234m456p678s23455s', '2s')
    check(r is not None, 'pinfu hand should win')
    check('平和' in names(r), names(r))
    check(r['fu'] == 30, r)

    # 斷么九+平和 tsumo -> 20 fu
    r = jp('234m456p678s34566s', '3s', tsumo=True)
    check({'平和', '斷么九', '門前清自摸和'} <= set(names(r)), names(r))
    check(r['fu'] == 20 and r['han'] == 3, r)

    # 七對子
    r = jp('1133m2255p6688s77z', '7z')
    check('七對子' in names(r) and r['fu'] == 25, r)

    # 無役 open hand -> None
    pon = {'type': 'pon', 'tiles': ['9p', '9p', '9p'], 'called': '9p', 'from': 0}
    r = jp('234m567p345s11s', '1s', melds=[pon])
    check(r is None, 'open hand without yaku must not win')

    # 役牌 中
    pon = {'type': 'pon', 'tiles': ['7z', '7z', '7z'], 'called': '7z', 'from': 0}
    r = jp('234m567p345s11s', '1s', melds=[pon])
    check(r is not None and '役牌 中' in names(r), r)

    # 國士無雙
    r = jp('19m19p19s12345677z', '7z')
    check(r['yakuman'] == 1 and '國士無雙' in names(r), r)

    # 四暗刻 tsumo
    r = jp('111m333p555s777s22z', '2z', tsumo=True)
    check('四暗刻' in names(r), r)
    # 同樣的牌 ron 在雙碰 -> 三暗刻+對對和
    r = jp('111m333p555s777s22z', '7s')
    check('四暗刻' not in names(r) and '三暗刻' in names(r) and '對對和' in names(r), names(r))

    # 清一色 一氣通貫
    r = jp('12223455556789m', '9m')
    check(r is not None, 'chinitsu')
    check({'清一色', '一氣通貫'} <= set(names(r)), names(r))
    # 九蓮寶燈
    r = jp('11123456789999m', '9m')
    check('九蓮寶燈' in names(r), names(r))

    # 立直 一發 + 裏寶牌
    r = jp('234m456p678s23455s', '2s', riichi=True, ippatsu=True,
           dora_indicators=['1m'], ura_indicators=['4s'])
    check({'立直', '一發', '平和', '裏寶牌', '寶牌'} <= set(names(r)), names(r))

    # 滿貫 cap: open 清一色 = 5 han -> base 2000
    chi = {'type': 'chi', 'tiles': ['1p', '2p', '3p'], 'called': '1p', 'from': 0}
    r = jp('456789p555p11p', '1p', melds=[chi])
    check(r['han'] == 5 + 1 and r['base'] == 3000, r)   # 清一色5 + 一氣通貫1 = 6 -> 跳滿
    print('  jp scoring ok')


def test_tw_scoring():
    ctx = tws.TwContext(seat_index=0, round_wind=EAST, tsumo=True, flowers=['1f'])
    r = tws.evaluate(T('123456789m234p55s'), [], '5s', ctx)
    check(r is not None, 'tw hand')
    n = {i[0] for i in r['items']}
    check('門清自摸' in n and '正花 春' in n, n)

    ctx = tws.TwContext(seat_index=1, round_wind=EAST, tsumo=False, flowers=[])
    r = tws.evaluate(T('123m456m789m234p678s55s'), [], '8s', ctx)
    n = {i[0] for i in r['items']}
    check('平胡' in n and '門清' in n, n)

    ctx = tws.TwContext(seat_index=1, round_wind=EAST, tsumo=True)
    r = tws.evaluate(T('111222333444m55m777p'), [], '7p', ctx)
    n = {i[0] for i in r['items']}
    check({'碰碰胡', '五暗刻', '門清自摸'} <= n, n)
    print('  tw scoring ok')


def _isolation_discard(hand, allowed):
    from engine.tiles import kind
    ks = [kind(t) for t in hand]

    def score(t):
        k = kind(t)
        sc = 0
        for o in ks:
            if o == k:
                sc += 3
            elif k < 27 and o < 27 and o // 9 == k // 9 and abs(o - k) <= 2:
                sc += 3 - abs(o - k)
        return sc
    return min(allowed, key=score)


def random_play(variant, seed, length='east', max_steps=40000, call_rate=0.3):
    rng = random.Random(seed)
    n = int(variant[-1])
    g = Game(variant, ['P%d' % i for i in range(n)], {'length': length}, seed=seed)
    total = {'jp4': 136, 'jp3': 108, 'tw4': 144}[variant]
    steps = 0
    wins = draws = 0
    while g.phase != 'over' and steps < max_steps:
        steps += 1
        if g.phase == 'result':
            if g.result['type'] == 'win':
                wins += 1
            else:
                draws += 1
            for s in range(n):
                g.act(s, {'type': 'ready'})
            continue
        # tile conservation (called discards live in melds, so skip them in ponds)
        cnt = len(g.wall)
        for p in g.players:
            cnt += len(p.hand) + len(p.flowers) + len(p.kita)
            cnt += sum(1 for d in p.discards if not d['c'])
            cnt += sum(len(m['tiles']) + (1 if m.get('added') else 0) for m in p.melds)
        if g.family == 'jp':
            cnt += len(g.rinshan) + 10
        if cnt != total:
            raise AssertionError('tile count %d != %d (%s seed %d)' % (cnt, total, variant, seed))
        g.view(steps % n)
        if g.stage == 'turn':
            seat = g.turn
            o = g.turn_options(seat)
            hints = (g.hints_for(seat) or {}).get('discard', {})
            from engine.tiles import kind, code
            good = [t for t in o['allowed'] if code(kind(t)) in hints]
            if o.get('tsumo') and rng.random() < 0.95:
                g.act(seat, {'type': 'tsumo'})
            elif o.get('kan') and rng.random() < 0.5:
                g.act(seat, {'type': 'kan', 'tile': rng.choice(o['kan'])['tile']})
            elif o.get('kita') and rng.random() < 0.8:
                g.act(seat, {'type': 'kita'})
            elif o.get('riichi') and rng.random() < 0.7:
                g.act(seat, {'type': 'discard', 'tile': rng.choice(o['riichi']), 'riichi': True})
            elif good:
                best = max(good, key=lambda t: sum(c for _, c in hints[code(kind(t))]))
                g.act(seat, {'type': 'discard', 'tile': best, 'drawn': best == g.drawn})
            else:
                g.act(seat, {'type': 'discard', 'tile': _isolation_discard(g.players[seat].hand, o['allowed'])})
        else:
            for s, o in list(g.pending.items()):
                if g.stage not in ('call', 'chankan') or s not in g.pending or s in g.responses:
                    continue
                if o.get('ron') and rng.random() < 0.95:
                    a = {'type': 'ron'}
                elif o.get('kan') and rng.random() < call_rate:
                    a = {'type': 'kan'}
                elif o.get('pon') and rng.random() < call_rate:
                    a = {'type': 'pon'}
                elif o.get('chi') and rng.random() < call_rate:
                    a = {'type': 'chi', 'tiles': rng.choice(o['chi'])}
                else:
                    a = {'type': 'pass'}
                g.act(s, a)
    if g.phase != 'over':
        raise AssertionError('game did not finish: %s seed %d' % (variant, seed))
    return wins, draws, g


def test_random_games():
    import json
    for variant in ('jp4', 'jp3', 'tw4'):
        t0 = time.time()
        W = D = 0
        for seed in range(40):
            w, d, g = random_play(variant, seed, length='one' if variant == 'tw4' and seed % 2 else 'east')
            W += w
            D += d
            json.dumps(g.view(0), ensure_ascii=False)
        print('  %s: 40 games ok, %d wins / %d draws (%.1fs)' % (variant, W, D, time.time() - t0))


if __name__ == '__main__':
    test_jp_scoring()
    test_tw_scoring()
    test_random_games()
    print('ALL OK')
