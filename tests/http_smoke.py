"""End-to-end smoke test against a running server.

    python server.py 8800        # in another terminal
    python -m tests.http_smoke 8800 [jp4|jp3|tw4] [hands]

Creates a room, joins the other players, starts, and plays hands with a
simple bot through the real HTTP API.  Leaves the room open at the end and
prints each player's token so a browser can be pointed at it.
"""
import json
import random
import sys
import threading
import urllib.request

from tests.test_engine import _isolation_discard

BASE = 'http://127.0.0.1:8800'
VARIANT, HANDS = 'jp4', 2


def post(path, body):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def state(room, token):
    with urllib.request.urlopen('%s/api/state?room=%s&token=%s' % (BASE, room, token), timeout=10) as r:
        return json.loads(r.read())


def main():
    n = int(VARIANT[-1])
    names = ['阿明', '小華', '美玲', '大雄'][:n]
    r = post('/api/create', {'name': names[0], 'variant': VARIANT, 'options': {'length': 'east'}})
    room, tokens = r['room'], [r['token']]
    for nm in names[1:]:
        tokens.append(post('/api/join', {'room': room, 'name': nm})['token'])
    assert 'error' in post('/api/join', {'room': room, 'name': 'extra'}), 'room should be full'
    # an SSE stream must deliver data
    sse = urllib.request.urlopen('%s/api/stream?room=%s&token=%s' % (BASE, room, tokens[0]), timeout=10)
    line = sse.readline()
    assert line.startswith(b'data: '), line
    sse.close()
    assert post('/api/action', {'room': room, 'token': tokens[1], 'action': {'type': 'start'}}).get('error')
    assert post('/api/action', {'room': room, 'token': tokens[0], 'action': {'type': 'start'}}).get('ok')
    print('room', room, 'started')
    rng = random.Random(1)
    hands = 0
    steps = 0
    while hands < HANDS and steps < 5000:
        steps += 1
        views = [state(room, t) for t in tokens]
        g0 = views[0]['game']
        if g0['phase'] == 'over':
            break
        if g0['phase'] == 'result':
            hands += 1
            r = g0['result']
            print('  hand %d: %s %s' % (hands, r['title'], r['type']),
                  [w['summary'] for w in r.get('wins', [])])
            for i, t in enumerate(tokens):
                post('/api/action', {'room': room, 'token': t, 'action': {'type': 'ready'}})
            continue
        acted = False
        for v, t in zip(views, tokens):
            g = v['game']
            o = g['options']
            if not o:
                continue
            if o['kind'] == 'turn':
                if o.get('tsumo'):
                    a = {'type': 'tsumo'}
                elif o.get('riichi'):
                    a = {'type': 'discard', 'tile': o['riichi'][0], 'riichi': True}
                else:
                    hints = (g.get('hints') or {}).get('discard', {})
                    good = [x for x in o['allowed'] if (('5' + x[1]) if x[0] == '0' else x) in hints]
                    hand = g['hand'] + ([g['drawn']] if g['drawn'] else [])
                    tile = good[0] if good else _isolation_discard(hand, o['allowed'])
                    a = {'type': 'discard', 'tile': tile, 'drawn': tile == g['drawn']}
            else:
                if o.get('ron'):
                    a = {'type': 'ron'}
                elif o.get('pon') and rng.random() < 0.3:
                    a = {'type': 'pon'}
                elif o.get('chi') and rng.random() < 0.3:
                    a = {'type': 'chi', 'tiles': o['chi'][0]}
                else:
                    a = {'type': 'pass'}
            res = post('/api/action', {'room': room, 'token': t, 'action': a})
            if res.get('error'):
                # riichi auto-discard may race us; that's fine
                if '還沒輪到你' not in res['error'] and '現在沒有' not in res['error']:
                    print('    action error:', a, res['error'])
            acted = True
            break
        if not acted:
            threading.Event().wait(0.3)   # e.g. waiting for riichi auto-tsumogiri
    print('OK: %d hands played over HTTP' % hands)
    print('ROOM', room)
    for nm, t in zip(names, tokens):
        print('TOKEN', nm, t)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        BASE = 'http://127.0.0.1:%d' % int(sys.argv[1])
    VARIANT = sys.argv[2] if len(sys.argv) > 2 else VARIANT
    HANDS = int(sys.argv[3]) if len(sys.argv) > 3 else HANDS
    main()
