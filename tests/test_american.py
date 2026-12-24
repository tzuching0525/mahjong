"""American mahjong engine tests: card, matcher, Charleston (with blind passes), exposures,
jokers, scoring.

Run:  python tests/test_american.py
"""
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from engine import american as am  # noqa: E402
from engine.game import create_game  # noqa: E402

J = am.JOKER_CODE
F = am.FLOWER_CODE


def tiles(s):
    """'111m 9f 1j' -> list of codes (digits expand; 'f' and 'j' keep their digit)."""
    out = []
    for part in s.split():
        suit = part[-1]
        for d in part[:-1]:
            out.append(d + suit)
    return out


def hand_by_id(hid):
    return next(h for h in am.HANDS if h.id == hid)


def test_card():
    ids = [h.id for h in am.HANDS]
    assert len(ids) == len(set(ids))
    for h in am.HANDS:
        assert h.insts, h.id
        for inst in h.insts:
            assert sum(c for _, c in inst.groups) == 14
            for k, c in inst.groups:
                if c > 4 and k != am.FLOWER:
                    assert c == 5      # quints need a joker
    assert len(am.ALL_INSTS) > 100
    pub = am.card_public()
    assert sum(len(s['hands']) for s in pub['sections']) == len(am.HANDS)
    print('card ok: %d hands, %d readings' % (len(am.HANDS), len(am.ALL_INSTS)))


def test_matcher():
    def dist(hid, s, exps=()):
        t = tiles(s)
        c = am.counts_of(t)
        return min(d for d in (am.distance(i, c, c[am.JOKER], list(exps)) for i in hand_by_id(hid).insts)
                   if d is not None)
    # hand 1: 花花 111A 222A 333A 444A, shifted to 4-7 in 筒
    assert dist('1', '99f 444p 555p 666p 777p') == 0
    assert dist('1', '99f 444p 555p 666p 77p 1j') == 0          # joker in a pung
    assert dist('1', '9f 1j 444p 555p 666p 777p') == 1          # joker cannot be the flower pair
    assert dist('1', '99f 444p 555p 666p 7p 1j 1j') == 0
    # hand 7: 11A 333A 555A 777A 999A
    assert dist('7', '11s 333s 555s 777s 999s') == 0
    assert dist('7', '1s 1j 333s 555s 777s 999s') == 1          # pair needs a natural
    # hand 34: singles only
    assert dist('34', '1234567z 19m 19p 19s 9f') == 0
    # exposure must match a group of the same size
    c = am.counts_of(tiles('99f 555p 666p 777p'))
    inst = next(i for i in hand_by_id('1').insts if i.where.get(am.akind('4p')) is not None
                and i.where.get(am.akind('7p')) is not None)
    assert am.distance(inst, c, 0, [(am.akind('4p'), 3)]) == 0
    assert am.distance(inst, c, 0, [(am.akind('4p'), 4)]) is None
    print('matcher ok')


def fresh(seed=1, **opts):
    o = {'length': 'one', 'charleston': 'none'}
    o.update(opts)
    return create_game('am4', ['A', 'B', 'C', 'D'], o, seed=seed)


def test_charleston():
    g = fresh(seed=3, charleston='full')
    assert g.stage == 'charleston' and g.ch_step == 'R'
    before = [Counter(p.hand) for p in g.players]
    sent = {}
    for s in range(4):
        p = g.players[s]
        pick = [t for t in p.hand if t != J][:3]
        sent[s] = pick
        g.act(s, {'type': 'pass_tiles', 'tiles': pick})
    assert g.ch_step == 'A'
    for s in range(4):
        got = Counter(g.players[(s + 1) % 4].received)
        assert got == Counter(sent[s])
        after = Counter(g.players[s].hand)
        assert after == before[s] - Counter(sent[s]) + Counter(sent[(s - 1) % 4])
    # jokers may not be passed
    p0 = g.players[0]
    if J in p0.hand:
        try:
            g.act(0, {'type': 'pass_tiles', 'tiles': [J] + [t for t in p0.hand if t != J][:2]})
            raise AssertionError('passed a joker')
        except am.GameError:
            pass
    for _ in range(2):
        for s in range(4):
            g.auto_charleston(s)
    assert g.ch_step == 'vote'
    for s in range(4):
        g.act(s, {'type': 'vote', 'yes': True})
    assert g.ch_steps[g.ch_i] == 'L' and g.ch_round() == 2
    for _ in range(3):
        for s in range(4):
            g.auto_charleston(s)
    assert g.ch_step == 'cvote'
    for s, n in enumerate([2, 1, 3, 0]):
        g.act(s, {'type': 'courtesy', 'n': n})
    # pair 0-2 swaps min(2,3)=2, pair 1-3 swaps 0
    assert g.ch_step == 'cpass'
    assert g.ch_need(0) == 2 and g.ch_need(2) == 2 and g.ch_need(1) == 0 and g.ch_done(1)
    for s in (0, 2):
        g.auto_charleston(s)
    assert g.stage == 'turn' and g.turn == g.dealer
    assert len(g.players[g.dealer].hand) == 14
    assert all(len(p.hand) == 13 for p in g.players if p.seat != g.dealer)
    total = Counter(t for p in g.players for t in p.hand) + Counter(g.wall)
    assert sum(total.values()) == 152 and total[J] == 8 and total[F] == 8
    print('charleston ok')


def test_win_and_payment():
    g = fresh(seed=5)
    # rig seat 1 to wait on 7p for hand 1, seat 0 (dealer) discards it
    g.players[1].hand = tiles('99f 444p 555p 666p 77p 1j')[:-1]  # 13 tiles: missing one 7p
    assert len(g.players[1].hand) == 13
    g.players[0].hand = tiles('7p 1m 2m 3m 4m 5m 6m 7m 8m 9m 1s 2s 3s 4s')
    g.act(0, {'type': 'discard', 'tile': '7p'})
    o = g.options_for(1)
    assert o and o.get('mahjong'), o
    g.act(1, {'type': 'mahjong'})
    for s in (2, 3):
        if s in g.pending and s not in g.responses:
            g.act(s, {'type': 'pass'})
    assert g.phase == 'result'
    w = g.result['wins'][0]
    assert w['seat'] == 1 and not w['tsumo']
    # jokerless 25 doubled = 50: discarder pays 100, others 50
    assert g.result['deltas'] == [-100, 200, -50, -50], g.result['deltas']
    assert sum(g.result['deltas']) == 0
    print('win/payment ok')


def all_tiles(g):
    return Counter(t for p in g.players for t in p.hand) + Counter(g.wall)


def test_blind_pass():
    g = fresh(seed=21, charleston='full')
    # not allowed on the first right / across
    assert not g.blind_ok() and 'blind' not in g.options_for(0)
    p0 = g.players[0]
    try:
        g.act(0, {'type': 'pass_tiles', 'tiles': [t for t in p0.hand if t != J][:2], 'blind': 1})
        raise AssertionError('blind pass on the first right')
    except am.GameError:
        pass
    for _ in range(2):
        for s in range(4):
            g.auto_charleston(s)
    # first left: blind allowed
    assert g.ch_step == 'L' and g.blind_ok()
    assert g.options_for(0)['blind'] and g.view(0)['charleston']['blind']
    before = [Counter(p.hand) for p in g.players]
    total = all_tiles(g)
    try:
        g.act(1, {'type': 'pass_tiles', 'tiles': [t for t in g.players[1].hand if t != J][:3], 'blind': 1})
        raise AssertionError('4 tiles passed')
    except am.GameError:
        pass
    sel = {}
    sel[0] = []
    g.act(0, {'type': 'pass_tiles', 'tiles': [], 'blind': 3})
    sel[1] = [t for t in g.players[1].hand if t != J][:2]
    g.act(1, {'type': 'pass_tiles', 'tiles': sel[1], 'blind': 1})
    for s in (2, 3):
        sel[s] = [t for t in g.players[s].hand if t != J][:3]
        g.act(s, {'type': 'pass_tiles', 'tiles': sel[s]})
    assert g.ch_step == 'vote'
    rec = {s: Counter(g.players[s].received) for s in range(4)}
    # left pass: seat s receives from s+1. Seat 0 forwards all 3 it gets (from seat 1) to seat 3;
    # seat 1 forwards one of seat 2's tiles and keeps the other two.
    assert rec[0] == Counter()
    assert Counter(g.players[0].hand) == before[0]
    assert rec[2] == Counter(sel[3])
    assert sum(rec[3].values()) == 3 and not (Counter(sel[1]) - rec[3])
    assert sum(rec[1].values()) == 2 and rec[1] + rec[3] == Counter(sel[1]) + Counter(sel[2])
    assert all_tiles(g) == total
    for s in range(4):
        assert len(g.players[s].hand) == sum(before[s].values())
    # second Charleston: blind only on the last right
    for s in range(4):
        g.act(s, {'type': 'vote', 'yes': True})
    seen = []
    while g.stage == 'charleston' and g.ch_step in ('L', 'A', 'R'):
        seen.append((g.ch_step, g.blind_ok()))
        for s in range(4):
            if g.ch_step == 'R':
                g.act(s, {'type': 'pass_tiles', 'tiles': [], 'blind': 3})   # everyone blind: no change
            else:
                g.auto_charleston(s)
        if seen[-1][0] == 'A':
            hands = [Counter(p.hand) for p in g.players]
    assert seen == [('L', False), ('A', False), ('R', True)], seen
    assert [Counter(p.hand) for p in g.players] == hands
    assert g.ch_step == 'cvote' and not g.blind_ok()
    assert all_tiles(g) == total
    # 'one' mode: its left pass is the first left, so blind is allowed there
    g1 = fresh(seed=22, charleston='one')
    for _ in range(2):
        for s in range(4):
            g1.auto_charleston(s)
    assert g1.ch_step == 'L' and g1.blind_ok()
    print('blind pass ok')


def test_expose_and_swap():
    g = fresh(seed=7)
    g.players[1].hand = tiles('99f 44p 1j 555p 666p 7p 3m')   # 13
    g.players[2].hand = tiles('4p 1m 2m 3m 4m 5m 6m 7m 8m 9m 1s 2s 3s')
    g.players[0].hand = tiles('4p 1s 2s 3s 4s 5s 6s 7s 8s 9s 1z 2z 3z 4z')
    g.act(0, {'type': 'discard', 'tile': '4p'})
    o = g.options_for(1)
    assert o and 3 in o.get('expose', []), o
    assert 4 in o['expose']                                  # 44p + joker + discard = kong (hand 5? no: any X hand)
    g.act(1, {'type': 'expose', 'size': 3})
    for s in (2, 3):
        if s in g.pending and s not in g.responses:
            g.act(s, {'type': 'pass'})
    assert g.turn == 1 and g.players[1].melds[0]['own'] == ['4p', '4p']
    g.act(1, {'type': 'discard', 'tile': '3m'})
    # now seat 2 holds a natural 4p? exposure has no joker -> no swap; give seat 1 a joker exposure instead
    g2 = fresh(seed=8)
    g2.players[1].hand = tiles('99f 4p 1j 555p 666p 7p 1m 2m')
    g2.players[0].hand = tiles('4p 1s 2s 3s 4s 5s 6s 7s 8s 9s 1z 2z 3z 4z')
    g2.players[2].hand = tiles('4p 1m 2m 3m 4m 5m 6m 7m 8m 9m 1s 2s 3s')
    g2.act(0, {'type': 'discard', 'tile': '4p'})
    g2.act(1, {'type': 'expose', 'size': 3})
    for s in (2, 3):
        if s in g2.pending and s not in g2.responses:
            g2.act(s, {'type': 'pass'})
    m = g2.players[1].melds[0]
    assert sorted(m['own']) == sorted(['4p', J])
    g2.act(1, {'type': 'discard', 'tile': '1m'})
    for s in (2, 3, 0):
        if s in g2.pending and s not in g2.responses:
            g2.act(s, {'type': 'pass'})
    assert g2.turn == 2
    sw = g2.turn_options(2)['swaps']
    assert sw == [{'seat': 1, 'meld': 0, 'tile': '4p'}], sw
    g2.act(2, {'type': 'swap', 'seat': 1, 'meld': 0})
    assert J in g2.players[2].hand and J not in m['own']
    print('expose/swap ok')


def play(seed, charleston='full'):
    rng = random.Random(seed)
    g = create_game('am4', ['A', 'B', 'C', 'D'],
                    {'length': 'east', 'charleston': charleston}, seed=seed)
    wins = draws = 0
    for _ in range(20000):
        if g.phase == 'over':
            break
        if g.phase == 'result':
            if g.result['type'] == 'win':
                wins += 1
                assert sum(g.result['deltas']) == 0
            else:
                draws += 1
            for s in range(4):
                g.act(s, {'type': 'ready'})
            continue
        if g.stage == 'charleston':
            total = all_tiles(g)
            for s in range(4):
                if g.stage == 'charleston' and not g.ch_done(s):
                    if g.blind_ok() and rng.random() < 0.4:
                        b = rng.randint(1, 3)
                        g.act(s, {'type': 'pass_tiles', 'tiles': g.worst_tiles(g.players[s], 3 - b), 'blind': b})
                    else:
                        g.auto_charleston(s)
            assert all_tiles(g) == total
            continue
        if g.stage == 'turn':
            s = g.turn
            o = g.turn_options(s)
            if o['mahjong']:
                g.act(s, {'type': 'mahjong'})
            elif o['swaps'] and rng.random() < 0.7:
                x = o['swaps'][0]
                g.act(s, {'type': 'swap', 'seat': x['seat'], 'meld': x['meld']})
            else:
                g.auto_discard(s)
            continue
        if g.stage == 'call':
            for s in list(g.pending):
                if g.stage != 'call' or s in g.responses:
                    continue
                o = g.pending[s]
                if o.get('mahjong'):
                    g.act(s, {'type': 'mahjong'})
                elif o.get('expose') and rng.random() < 0.6:
                    g.act(s, {'type': 'expose', 'size': max(o['expose'])})
                else:
                    g.act(s, {'type': 'pass'})
            continue
        raise AssertionError('stuck in %s/%s' % (g.phase, g.stage))
    assert g.phase == 'over', 'match did not finish'
    assert sum(p.score for p in g.players) == 0
    # tile conservation is checked at every hand start implicitly; check views render
    for s in range(4):
        g.view(s)
    return wins, draws


def test_random_matches():
    tw = td = 0
    for seed in range(12):
        w, d = play(seed, charleston=['full', 'one', 'none'][seed % 3])
        tw += w
        td += d
    print('random matches ok: %d wins, %d wall games' % (tw, td))


def test_views_midgame():
    g = fresh(seed=11, charleston='full')
    v = g.view(0)
    assert v['charleston']['step'] == 'R' and v['options']['kind'] == 'charleston'
    assert v['hints']['cands'] and len(v['hints']['cands']) <= 3
    for c in v['hints']['cands']:
        assert sum(len(gp) for gp in c['groups']) == 14
    print('views ok')


if __name__ == '__main__':
    test_card()
    test_matcher()
    test_charleston()
    test_win_and_payment()
    test_blind_pass()
    test_expose_and_swap()
    test_views_midgame()
    test_random_matches()
    print('ALL OK')
