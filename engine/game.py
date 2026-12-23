"""Game flow for Japanese riichi (3p / 4p) and Taiwanese 16-tile (4p).

The Game object is fully server-authoritative.  Every mutation happens through
`act(seat, action)` or `tick(now)`; clients receive `view(seat)`, which hides
other players' hands and the wall.
"""
import random
import time

from . import american
from . import riichi_score as jps
from . import taiwan_score as tws
from .agari import is_complete, waits as agari_waits
from .riichi_score import ceil100, meld_tiles
from .tiles import (EAST, NORTH, WIND_CN, build_wall, code, counts_of, dora_from_indicator,
                    is_flower, kind, sort_tiles, tile_name)

VARIANTS = {
    'jp4': {'family': 'jp', 'n': 4, 'label': '日本麻將・四人'},
    'jp3': {'family': 'jp', 'n': 3, 'label': '日本麻將・三人'},
    'tw4': {'family': 'tw', 'n': 4, 'label': '台灣麻將・十六張'},
    'am4': {'family': 'am', 'n': 4, 'label': '美國麻將'},
}

LENGTHS = {
    'jp': {'one': ('單局', 0), 'east': ('東風戰', 1), 'south': ('半莊戰', 2)},
    'tw': {'one': ('單局', 0), 'east': ('一圈（東風）', 1), 'south': ('兩圈', 2), 'full': ('一將（四圈）', 4)},
    'am': american.LENGTHS,
}

DEFAULT_OPTS = {
    'length': 'east',
    'timer': 0,          # seconds per decision, 0 = unlimited
    'red': True,         # jp: red fives
    'base': 300,         # tw: 底
    'tai': 100,          # tw: per 台
    'charleston': 'full',  # am: full / one / none
    'minval': 0,         # am: lowest hand value that may win
}


def create_game(variant, names, options=None, seed=None):
    if variant in VARIANTS and VARIANTS[variant]['family'] == 'am':
        return american.AmericanGame(variant, names, options, seed)
    return Game(variant, names, options, seed)


class GameError(Exception):
    pass


class Player:
    def __init__(self, seat, name):
        self.seat = seat
        self.name = name
        self.score = 0
        self.ready = False
        self.reset_hand()

    def reset_hand(self):
        self.hand = []
        self.melds = []
        self.discards = []        # {'t': tile, 'tg': tsumogiri, 'r': riichi tile, 'c': called away}
        self.flowers = []
        self.kita = []
        self.riichi = False
        self.riichi_pending = False
        self.double_riichi = False
        self.ippatsu = False
        self.temp_furiten = False
        self.riichi_furiten = False
        self.discard_count = 0
        self.kuikae = set()

    @property
    def menzen(self):
        return all(m['type'] == 'ankan' for m in self.melds)


class Game:
    def __init__(self, variant, names, options=None, seed=None):
        if variant not in VARIANTS:
            raise GameError('未知的規則')
        self.variant = variant
        self.family = VARIANTS[variant]['family']
        self.n = len(names)
        if self.n != VARIANTS[variant]['n']:
            raise GameError('人數不符')
        self.opts = dict(DEFAULT_OPTS)
        self.opts.update(options or {})
        if self.opts['length'] not in LENGTHS[self.family]:
            self.opts['length'] = 'east'
        self.rng = random.Random(seed)
        self.players = [Player(i, nm) for i, nm in enumerate(names)]
        self.seq = 0
        self.events = []
        self.logs = []
        self.result = None
        self.final = None
        self.deadline = None
        self.auto_at = None
        self.dealer = 0
        self.round_wind = 0
        self.hand_no = 0
        self.honba = 0
        self.sticks = 0
        self.renchan = 0
        self.dealer_moves = 0
        self.hands_played = 0
        start = 0
        if self.family == 'jp':
            start = 25000 if self.n == 4 else 35000
        for p in self.players:
            p.score = start
        self.start_hand()

    # ------------------------------------------------------------------ utils
    @property
    def rounds_total(self):
        return LENGTHS[self.family][self.opts['length']][1]

    def seat_wind(self, seat):
        return (seat - self.dealer) % self.n

    def log(self, text):
        self.logs.append(text)
        del self.logs[:-80]

    def add_event(self, typ, seat, tile=None):
        self.seq += 1
        self.events.append({'seq': self.seq, 'type': typ, 'seat': seat, 'tile': tile})
        del self.events[:-30]

    def round_label(self):
        if self.family == 'jp':
            return '%s%d局' % (WIND_CN[self.round_wind], self.hand_no + 1)
        return '%s風%s局' % (WIND_CN[self.round_wind % 4], WIND_CN[self.dealer_moves % 4])

    def remaining(self):
        if self.family == 'jp':
            return len(self.wall)
        return max(0, len(self.wall) - 16)

    def name(self, seat):
        return self.players[seat].name

    # ------------------------------------------------------------- hand setup
    def start_hand(self):
        for p in self.players:
            p.reset_hand()
            p.ready = False
        self.phase = 'playing'
        self.result = None
        self.wall = build_wall(self.variant, self.rng, red=self.opts.get('red', True))
        self.kan_count = 0
        self.any_call = False
        self.pending = {}
        self.responses = {}
        self.call_tile = None
        self.call_from = None
        self.last_discard = None
        self.drawn = None
        self.kan_flag = False
        self.last_tile_draw = False
        self.stage = 'turn'
        self.turn = self.dealer
        if self.family == 'jp':
            dead = self.wall[-14:]
            del self.wall[-14:]
            self.dora_all = dead[:5]
            self.ura_all = dead[5:10]
            self.rinshan = dead[10:]
            self.dora_revealed = 1
            size = 13
        else:
            size = 16
        order = [(self.dealer + i) % self.n for i in range(self.n)]
        for _ in range(size):
            for s in order:
                self.players[s].hand.append(self.wall.pop(0))
        if self.family == 'tw':
            for s in order:
                p = self.players[s]
                while True:
                    fl = [t for t in p.hand if is_flower(t)]
                    if not fl:
                        break
                    for f in fl:
                        p.hand.remove(f)
                        p.flowers.append(f)
                        p.hand.append(self.wall.pop())
        label = self.round_label()
        if self.family == 'jp':
            label += ' %d本場' % self.honba
        elif self.renchan:
            label += ' 連%d' % self.renchan
        self.log('—— %s 開始，莊家：%s ——' % (label, self.name(self.dealer)))
        self.add_event('start', self.dealer)
        self.draw_for(self.dealer)

    def take(self, replacement):
        if self.family == 'jp':
            if replacement:
                if not self.rinshan:
                    return None
                t = self.rinshan.pop(0)
                if self.wall:
                    self.rinshan.append(self.wall.pop())
                return t
            return self.wall.pop(0) if self.wall else None
        if len(self.wall) <= 16:
            return None
        return self.wall.pop() if replacement else self.wall.pop(0)

    def draw_for(self, seat, replacement=False):
        p = self.players[seat]
        t = self.take(replacement)
        if t is None:
            return self.exhaustive_draw()
        if self.family == 'tw':
            while is_flower(t):
                p.flowers.append(t)
                self.add_event('flower', seat, t)
                self.log('%s 補花 %s' % (p.name, tile_name(t)))
                replacement = True
                t = self.take(True)
                if t is None:
                    return self.exhaustive_draw()
        p.hand.append(t)
        self.drawn = t
        self.last_tile_draw = (not replacement) and self.remaining() == 0
        self.turn = seat
        self.stage = 'turn'
        self.pending = {}
        self.responses = {}
        self.start_turn_timers()

    def reveal_dora(self):
        if self.family == 'jp' and self.dora_revealed < 5:
            self.dora_revealed += 1

    # ------------------------------------------------------------- timers
    def _timer(self):
        t = int(self.opts.get('timer') or 0)
        return time.time() + t if t > 0 else None

    def start_turn_timers(self):
        self.deadline = self._timer()
        self.auto_at = None
        p = self.players[self.turn]
        if p.riichi and self.drawn is not None:
            o = self.turn_options(self.turn) or {}
            if not o.get('tsumo') and not o.get('kan') and not o.get('kita'):
                self.auto_at = time.time() + 0.9

    def tick(self, now):
        if self.phase == 'playing':
            if self.auto_at and now >= self.auto_at and self.stage == 'turn':
                self.auto_at = None
                if self.drawn is not None:
                    self.act_discard(self.turn, self.drawn, from_drawn=True)
                    return True
            if self.deadline and now >= self.deadline:
                self.deadline = None
                self.on_timeout()
                return True
        elif self.phase == 'result' and self.deadline and now >= self.deadline:
            self.deadline = None
            for p in self.players:
                p.ready = True
            self.advance_match()
            return True
        return False

    def auto_act(self, seat):
        """Default move for an absent (disconnected) player.  True if anything changed."""
        if self.phase == 'result':
            if not self.players[seat].ready:
                self.act_ready(seat)
                return True
            return False
        if self.phase != 'playing':
            return False
        if self.stage == 'turn' and self.turn == seat:
            allowed = self.turn_options(seat)['allowed']
            tile = self.drawn if self.drawn in allowed else allowed[-1]
            self.act_discard(seat, tile, from_drawn=(tile == self.drawn))
            return True
        if self.stage in ('call', 'chankan') and seat in self.pending and seat not in self.responses:
            self.act(seat, {'type': 'pass'})
            return True
        return False

    def on_timeout(self):
        if self.stage == 'turn':
            o = self.turn_options(self.turn)
            allowed = o['allowed']
            tile = self.drawn if self.drawn in allowed else allowed[-1]
            self.log('%s 超時，自動打牌' % self.name(self.turn))
            self.act_discard(self.turn, tile, from_drawn=(tile == self.drawn))
        elif self.stage in ('call', 'chankan'):
            for s in self.pending:
                if s not in self.responses:
                    self.responses[s] = {'type': 'pass'}
            self.resolve_calls()

    # ------------------------------------------------------------- evaluation
    def _concealed_waits(self, tiles):
        return agari_waits(counts_of(tiles), self.family == 'jp')

    def is_tenpai(self, seat):
        return bool(self._concealed_waits(self.players[seat].hand))

    def eval_win(self, seat, hand, tile, tsumo, chankan=False):
        """hand includes the winning tile."""
        p = self.players[seat]
        if not is_complete(counts_of(hand), self.family == 'jp'):
            return None
        first = p.discard_count == 0 and not self.any_call
        haitei = tsumo and self.last_tile_draw and not self.kan_flag
        houtei = (not tsumo) and (not chankan) and self.remaining() == 0
        rinshan = tsumo and self.kan_flag
        if self.family == 'jp':
            ctx = jps.JpContext(
                seat_wind=EAST + self.seat_wind(seat), round_wind=EAST + self.round_wind,
                tsumo=tsumo, riichi=p.riichi, double_riichi=p.double_riichi,
                ippatsu=p.ippatsu, haitei=haitei, houtei=houtei, rinshan=rinshan,
                chankan=chankan,
                tenhou=tsumo and first and seat == self.dealer,
                chiihou=tsumo and first and seat != self.dealer,
                dora_indicators=self.dora_all[:self.dora_revealed],
                ura_indicators=self.ura_all[:self.dora_revealed] if p.riichi else [],
                kita=len(p.kita), sanma=self.n == 3)
            return jps.evaluate(hand, p.melds, tile, ctx)
        rest = list(hand)
        rest.remove(tile)
        single = len(agari_waits(counts_of(rest), False)) == 1
        ctx = tws.TwContext(
            seat_index=self.seat_wind(seat), round_wind=EAST + self.round_wind % 4,
            tsumo=tsumo, flowers=list(p.flowers), single_wait=single,
            haitei=haitei, houtei=houtei, rinshan=rinshan, chankan=chankan,
            tenhou=tsumo and first and seat == self.dealer,
            chiihou=tsumo and first and seat != self.dealer)
        return tws.evaluate(hand, p.melds, tile, ctx)

    def is_furiten(self, seat):
        p = self.players[seat]
        if p.temp_furiten or p.riichi_furiten:
            return True
        if self.family != 'jp':
            return False
        w = self._concealed_waits(p.hand)
        disc = {kind(d['t']) for d in p.discards}
        return any(k in disc for k in w)

    # ------------------------------------------------------------- options
    def turn_options(self, seat):
        if self.phase != 'playing' or self.stage != 'turn' or seat != self.turn:
            return None
        p = self.players[seat]
        o = {'kind': 'turn'}
        uniq = sort_tiles(set(p.hand))
        if p.riichi and self.drawn is not None:
            allowed = [self.drawn]
        else:
            allowed = [t for t in uniq if kind(t) not in p.kuikae] or uniq
        o['allowed'] = allowed
        if self.drawn is not None:
            if self.eval_win(seat, p.hand, self.drawn, tsumo=True):
                o['tsumo'] = True
        if (self.family == 'jp' and not p.riichi and p.menzen and p.score >= 1000
                and self.remaining() >= self.n):
            rt = []
            for t in uniq:
                rest = list(p.hand)
                rest.remove(t)
                if self._concealed_waits(rest):
                    rt.append(t)
            if rt:
                o['riichi'] = rt
        kan_ok = self.drawn is not None and self.remaining() > 0 and (
            self.family == 'tw' or self.kan_count < 4)
        if kan_ok:
            c = counts_of(p.hand)
            kans = []
            for k in range(34):
                if c[k] == 4 and (not p.riichi or self._riichi_ankan_ok(p, k)):
                    kans.append({'tile': code(k), 'type': 'ankan'})
            if not p.riichi:
                for m in p.melds:
                    if m['type'] == 'pon' and c[kind(m['tiles'][0])] >= 1:
                        kans.append({'tile': code(kind(m['tiles'][0])), 'type': 'kakan'})
            if kans:
                o['kan'] = kans
        if (self.variant == 'jp3' and '4z' in p.hand and self.remaining() > 0
                and (not p.riichi or self.drawn == '4z')):
            o['kita'] = True
        return o

    def _riichi_ankan_ok(self, p, k):
        if self.drawn is None or kind(self.drawn) != k:
            return False
        before = list(p.hand)
        before.remove(self.drawn)
        w1 = self._concealed_waits(before)
        after = [t for t in p.hand if kind(t) != k]
        w2 = agari_waits(counts_of(after), False)
        return bool(w1) and sorted(w1) == sorted(w2)

    def call_options(self, seat, from_seat, tile, chankan=False):
        p = self.players[seat]
        o = {}
        if self.eval_win(seat, p.hand + [tile], tile, tsumo=False, chankan=chankan) \
                and not self.is_furiten(seat):
            o['ron'] = True
        if not chankan and self.remaining() > 0 and not p.riichi:
            k = kind(tile)
            c = counts_of(p.hand)
            if c[k] >= 2:
                o['pon'] = True
            if c[k] >= 3 and (self.family == 'tw' or self.kan_count < 4):
                o['kan'] = True
            if self.n == 4 and seat == (from_seat + 1) % self.n and k < 27:
                chi = self._chi_options(p, k)
                if chi:
                    o['chi'] = chi
        if not o:
            return None
        o.update({'kind': 'call', 'tile': tile, 'from': from_seat, 'chankan': chankan})
        return o

    def _chi_options(self, p, k):
        s, n = divmod(k, 9)
        res = []
        for a, b in ((n - 2, n - 1), (n - 1, n + 1), (n + 1, n + 2)):
            if a < 0 or b > 8:
                continue
            ta = sort_tiles({t for t in p.hand if kind(t) == s * 9 + a})
            tb = sort_tiles({t for t in p.hand if kind(t) == s * 9 + b})
            for x in ta:
                for y in tb:
                    res.append([x, y])
        return res

    def options_for(self, seat):
        if self.phase != 'playing':
            return None
        if self.stage == 'turn':
            return self.turn_options(seat)
        if seat in self.pending and seat not in self.responses:
            return self.pending[seat]
        return None

    # ------------------------------------------------------------- actions
    def act(self, seat, a):
        t = a.get('type')
        if t == 'ready':
            return self.act_ready(seat)
        if self.phase != 'playing':
            raise GameError('現在不能行動')
        if self.stage == 'turn':
            if seat != self.turn:
                raise GameError('還沒輪到你')
            if t == 'discard':
                return self.act_discard(seat, a.get('tile'), riichi=bool(a.get('riichi')),
                                        from_drawn=bool(a.get('drawn')))
            if t == 'tsumo':
                return self.act_tsumo(seat)
            if t == 'kan':
                return self.act_kan(seat, a.get('tile'))
            if t == 'kita':
                return self.act_kita(seat)
            raise GameError('現在只能打牌')
        if seat not in self.pending or seat in self.responses:
            raise GameError('現在沒有可以做的動作')
        o = self.pending[seat]
        if t == 'pass':
            pass
        elif t in ('ron', 'pon', 'kan') and o.get(t):
            pass
        elif t == 'chi' and o.get('chi') and list(a.get('tiles') or []) in o['chi']:
            pass
        else:
            raise GameError('不能這樣做')
        self.responses[seat] = {'type': t, 'tiles': a.get('tiles')}
        if self._can_resolve():
            self.resolve_calls()

    def _can_resolve(self):
        waiting = [s for s in self.pending if s not in self.responses]
        if not waiting:
            return True
        if any(self.pending[s].get('ron') for s in waiting):
            return False
        if any(r['type'] == 'ron' for r in self.responses.values()):
            return True
        if any(self.pending[s].get('pon') or self.pending[s].get('kan') for s in waiting):
            return False
        return any(r['type'] in ('pon', 'kan') for r in self.responses.values())

    def act_discard(self, seat, tile, riichi=False, from_drawn=False):
        o = self.turn_options(seat)
        p = self.players[seat]
        if not o or tile not in p.hand:
            raise GameError('手上沒有這張牌')
        if riichi:
            if tile not in o.get('riichi', []):
                raise GameError('打這張不能立直')
        elif tile not in o['allowed']:
            raise GameError('這張牌現在不能打（立直中或食替限制）')
        tg = bool(from_drawn and self.drawn == tile)
        p.hand.remove(tile)
        if p.riichi:
            p.ippatsu = False
        if riichi:
            p.double_riichi = p.discard_count == 0 and not self.any_call
            p.riichi = True
            p.riichi_pending = True
            p.ippatsu = True
            self.add_event('riichi', seat)
            self.log('%s 立直！' % p.name)
        p.discards.append({'t': tile, 'tg': tg, 'r': riichi, 'c': False})
        p.discard_count += 1
        p.temp_furiten = False
        p.kuikae = set()
        self.drawn = None
        self.kan_flag = False
        self.auto_at = None
        self.last_discard = (seat, len(p.discards) - 1)
        self.add_event('discard', seat, tile)
        self.open_calls(seat, tile)

    def open_calls(self, seat, tile, chankan=False):
        self.pending = {}
        self.responses = {}
        self.call_tile = tile
        self.call_from = seat
        self.stage = 'chankan' if chankan else 'call'
        for i in range(1, self.n):
            s = (seat + i) % self.n
            o = self.call_options(s, seat, tile, chankan=chankan)
            if o:
                self.pending[s] = o
        self.auto_at = None
        if not self.pending:
            self.resolve_calls()
        else:
            self.deadline = self._timer()

    def resolve_calls(self):
        seat, tile = self.call_from, self.call_tile
        chankan = self.stage == 'chankan'
        order = [(seat + i) % self.n for i in range(1, self.n)]
        rons = [s for s in order if self.responses.get(s, {}).get('type') == 'ron']
        for s in order:
            if s in rons:
                continue
            p = self.players[s]
            if self.pending.get(s, {}).get('ron'):
                p.temp_furiten = True
                if p.riichi:
                    p.riichi_furiten = True
            elif p.riichi and is_complete(counts_of(p.hand + [tile]), self.family == 'jp'):
                p.riichi_furiten = True
        if rons:
            if self.family == 'tw':
                rons = rons[:1]
            return self.win_ron(rons, seat, tile, chankan)
        responses = self.responses
        self.pending = {}
        self.responses = {}
        if chankan:
            return self.finish_kakan(seat)
        d = self.players[seat]
        if d.riichi_pending:
            d.riichi_pending = False
            d.score -= 1000
            self.sticks += 1
        for s in order:
            r = responses.get(s)
            if r and r['type'] in ('pon', 'kan'):
                return self.do_call_meld(s, r['type'])
        for s in order:
            r = responses.get(s)
            if r and r['type'] == 'chi':
                return self.do_chi(s, r['tiles'])
        self.draw_for((seat + 1) % self.n)

    def _take_kind(self, p, k, count):
        got = sorted([t for t in p.hand if kind(t) == k], key=lambda t: t[0] != '0')[:count]
        for t in got:
            p.hand.remove(t)
        return got

    def _mark_called(self):
        seat, idx = self.last_discard
        self.players[seat].discards[idx]['c'] = True

    def _after_call(self, seat):
        self.any_call = True
        for q in self.players:
            q.ippatsu = False
        self.turn = seat
        self.stage = 'turn'
        self.drawn = None
        self.kan_flag = False

    def do_call_meld(self, seat, typ):
        p = self.players[seat]
        tile, frm = self.call_tile, self.call_from
        k = kind(tile)
        own = self._take_kind(p, k, 2 if typ == 'pon' else 3)
        mtype = 'pon' if typ == 'pon' else 'minkan'
        p.melds.append({'type': mtype, 'tiles': own + [tile], 'called': tile, 'from': frm})
        self._mark_called()
        self._after_call(seat)
        label = '碰' if typ == 'pon' else '槓'
        self.add_event(typ, seat, tile)
        self.log('%s %s %s' % (p.name, label, tile_name(tile)))
        if typ == 'pon':
            if self.family == 'jp':
                p.kuikae = {k}
            self.start_turn_timers()
        else:
            self.kan_count += 1
            self.reveal_dora()
            self.kan_flag = True
            self.draw_for(seat, replacement=True)

    def do_chi(self, seat, tiles):
        p = self.players[seat]
        tile, frm = self.call_tile, self.call_from
        for t in tiles:
            p.hand.remove(t)
        p.melds.append({'type': 'chi', 'tiles': list(tiles) + [tile], 'called': tile, 'from': frm})
        self._mark_called()
        self._after_call(seat)
        if self.family == 'jp':
            ks = sorted(kind(t) for t in tiles + [tile])
            k = kind(tile)
            ban = {k}
            if k == ks[0] and ks[2] % 9 != 8:
                ban.add(ks[2] + 1)
            if k == ks[2] and ks[0] % 9 != 0:
                ban.add(ks[0] - 1)
            p.kuikae = ban
        self.add_event('chi', seat, tile)
        self.log('%s 吃 %s' % (p.name, tile_name(tile)))
        self.start_turn_timers()

    def act_kan(self, seat, tile):
        o = self.turn_options(seat)
        choice = None
        for kc in o.get('kan', []):
            if tile and kind(kc['tile']) == kind(tile):
                choice = kc
        if not choice:
            raise GameError('不能槓這張')
        p = self.players[seat]
        k = kind(choice['tile'])
        if choice['type'] == 'ankan':
            own = self._take_kind(p, k, 4)
            p.melds.append({'type': 'ankan', 'tiles': own, 'called': None, 'from': None})
            self.any_call = True
            for q in self.players:
                q.ippatsu = False
            self.kan_count += 1
            self.reveal_dora()
            self.add_event('kan', seat, own[0])
            self.log('%s 暗槓' % p.name)
            self.drawn = None
            self.kan_flag = True
            self.draw_for(seat, replacement=True)
            return
        added = self._take_kind(p, k, 1)[0]
        for m in p.melds:
            if m['type'] == 'pon' and kind(m['tiles'][0]) == k:
                m['type'] = 'kakan'
                m['added'] = added
        self.add_event('kan', seat, added)
        self.log('%s 加槓 %s' % (p.name, tile_name(added)))
        self.drawn = None
        self.open_calls(seat, added, chankan=True)

    def finish_kakan(self, seat):
        self.any_call = True
        for q in self.players:
            q.ippatsu = False
        self.kan_count += 1
        self.reveal_dora()
        self.turn = seat
        self.kan_flag = True
        self.draw_for(seat, replacement=True)

    def act_kita(self, seat):
        o = self.turn_options(seat)
        if not o.get('kita'):
            raise GameError('不能拔北')
        p = self.players[seat]
        p.hand.remove('4z')
        p.kita.append('4z')
        self.add_event('kita', seat, '4z')
        self.log('%s 拔北' % p.name)
        self.drawn = None
        self.kan_flag = True
        self.draw_for(seat, replacement=True)

    def act_tsumo(self, seat):
        o = self.turn_options(seat)
        if not o.get('tsumo'):
            raise GameError('現在不能自摸')
        p = self.players[seat]
        res = self.eval_win(seat, p.hand, self.drawn, tsumo=True)
        self.add_event('tsumo', seat, self.drawn)
        self.log('%s 自摸！' % p.name)
        self.settle_win([(seat, res)], True, None, self.drawn)

    def win_ron(self, seats, frm, tile, chankan):
        if chankan:
            for m in self.players[frm].melds:
                if m['type'] == 'kakan' and m.get('added') == tile:
                    m['type'] = 'pon'
                    del m['added']
                    break
        results = []
        for s in seats:
            p = self.players[s]
            res = self.eval_win(s, p.hand + [tile], tile, tsumo=False, chankan=chankan)
            results.append((s, res))
            self.add_event('ron', s, tile)
            self.log('%s %s %s 的 %s' % (p.name, '胡' if self.family == 'tw' else '榮和',
                                        self.name(frm), tile_name(tile)))
        self.players[frm].riichi_pending = False
        self.settle_win(results, False, frm, tile)

    def act_ready(self, seat):
        if self.phase != 'result':
            return
        self.players[seat].ready = True
        if all(p.ready for p in self.players):
            self.advance_match()

    # ------------------------------------------------------------- settlement
    def _win_record(self, seat, res, tsumo, frm, tile):
        p = self.players[seat]
        hand = list(p.hand) if tsumo else p.hand + [tile]
        hand.remove(tile)
        return {
            'seat': seat, 'name': p.name, 'tsumo': tsumo, 'from': frm,
            'hand': sort_tiles(hand), 'win_tile': tile,
            'melds': [self.meld_view(p, m) for m in p.melds],
            'flowers': list(p.flowers), 'kita': len(p.kita),
            'yaku': res['yaku'], 'riichi': p.riichi,
        }

    def settle_win(self, results, tsumo, frm, tile):
        deltas = [0] * self.n
        wins = []
        title = self.round_label()
        if self.family == 'jp':
            title += ' %d本場' % self.honba
            first = True
            for s, res in results:
                base = res['base']
                dealer_win = s == self.dealer
                got = 0
                if tsumo:
                    for o in range(self.n):
                        if o == s:
                            continue
                        mult = 2 if (dealer_win or o == self.dealer) else 1
                        amt = ceil100(base * mult) + self.honba * 100
                        deltas[o] -= amt
                        got += amt
                else:
                    amt = ceil100(base * (6 if dealer_win else 4))
                    if first:
                        amt += self.honba * 100 * (self.n - 1)
                    deltas[frm] -= amt
                    got += amt
                deltas[s] += got
                if first and self.sticks:
                    deltas[s] += self.sticks * 1000
                    self.sticks = 0
                first = False
                rec = self._win_record(s, res, tsumo, frm, tile)
                if res['yakuman']:
                    summary = '%s　%d 點' % (res['label'], got)
                else:
                    summary = '%d 符 %d 翻%s　%d 點' % (
                        res['fu'], res['han'], ('　' + res['label']) if res['label'] else '', got)
                rec['summary'] = summary
                rec['points'] = got
                wins.append(rec)
            result = {'type': 'win', 'title': title, 'wins': wins,
                      'dora': self.dora_all[:self.dora_revealed],
                      'ura': self.ura_all[:self.dora_revealed]
                      if any(self.players[s].riichi for s, _ in results) else []}
            dealer_keeps = any(s == self.dealer for s, _ in results)
        else:
            s, res = results[0]
            base, per = int(self.opts['base']), int(self.opts['tai'])
            dealer_tai = 1 + 2 * self.renchan
            payers = [o for o in range(self.n) if o != s] if tsumo else [frm]
            got = 0
            for o in payers:
                tai = res['total'] + (dealer_tai if (s == self.dealer or o == self.dealer) else 0)
                amt = base + per * tai
                deltas[o] -= amt
                got += amt
            deltas[s] += got
            rec = self._win_record(s, res, tsumo, frm, tile)
            yaku = list(res['yaku'])
            if s == self.dealer or self.dealer in payers:
                note = '' if s == self.dealer else '（只算莊家那份）'
                yaku.append({'name': '莊家' + note, 'val': '1 台'})
                if self.renchan:
                    yaku.append({'name': '連%d拉%d' % (self.renchan, self.renchan) + note,
                                 'val': '%d 台' % (2 * self.renchan)})
            rec['yaku'] = yaku
            if s == self.dealer or not tsumo:
                involved = s == self.dealer or frm == self.dealer
                tai_txt = '%d 台' % (res['total'] + (dealer_tai if involved else 0))
            else:
                tai_txt = '%d 台（莊家付 %d 台）' % (res['total'], res['total'] + dealer_tai)
            rec['summary'] = '%s　底 %d／每台 %d　共 +%d' % (tai_txt, base, per, got)
            rec['points'] = got
            wins.append(rec)
            if self.renchan:
                title += ' 連%d' % self.renchan
            result = {'type': 'win', 'title': title, 'wins': wins}
            dealer_keeps = s == self.dealer
        for i, p in enumerate(self.players):
            p.score += deltas[i]
        result['deltas'] = deltas
        self.end_hand(result, dealer_keeps, False)

    def exhaustive_draw(self):
        deltas = [0] * self.n
        title = self.round_label()
        tenpai = []
        hands = {}
        if self.family == 'jp':
            title += ' %d本場' % self.honba
            tenpai = [s for s in range(self.n) if self.is_tenpai(s)]
            if 0 < len(tenpai) < self.n:
                total = 1000 * (self.n - 1)
                get = total // len(tenpai)
                pay = total // (self.n - len(tenpai))
                for s in range(self.n):
                    deltas[s] = get if s in tenpai else -pay
            for s in tenpai:
                p = self.players[s]
                hands[s] = {'hand': sort_tiles(p.hand),
                            'melds': [self.meld_view(p, m) for m in p.melds]}
            dealer_keeps = self.dealer in tenpai
        else:
            if self.renchan:
                title += ' 連%d' % self.renchan
            dealer_keeps = True
        for i, p in enumerate(self.players):
            p.score += deltas[i]
        self.add_event('draw', self.dealer)
        self.log('流局')
        result = {'type': 'draw', 'title': title, 'tenpai': tenpai,
                  'hands': {str(k): v for k, v in hands.items()}, 'deltas': deltas}
        self.end_hand(result, dealer_keeps, True)

    def end_hand(self, result, dealer_keeps, draw):
        self.phase = 'result'
        self.stage = 'ended'
        self.pending = {}
        self.responses = {}
        self.auto_at = None
        self.hands_played += 1
        for p in self.players:
            p.ready = False
        nxt = {'dealer': self.dealer, 'round_wind': self.round_wind, 'hand_no': self.hand_no,
               'honba': self.honba, 'renchan': self.renchan, 'dealer_moves': self.dealer_moves}
        over = False
        if self.opts['length'] == 'one':
            over = True
        elif self.family == 'jp':
            if any(p.score < 0 for p in self.players):
                over = True
            elif dealer_keeps:
                nxt['honba'] += 1
                last = (self.round_wind == self.rounds_total - 1 and self.hand_no == self.n - 1)
                d = self.players[self.dealer].score
                if last and all(d > p.score for p in self.players if p.seat != self.dealer):
                    over = True
            else:
                nxt['honba'] = self.honba + 1 if draw else 0
                nxt['hand_no'] += 1
                nxt['dealer'] = (self.dealer + 1) % self.n
                if nxt['hand_no'] >= self.n:
                    nxt['hand_no'] = 0
                    nxt['round_wind'] += 1
                if nxt['round_wind'] >= self.rounds_total:
                    over = True
        else:
            if dealer_keeps:
                nxt['renchan'] += 1
            else:
                nxt['renchan'] = 0
                nxt['dealer'] = (self.dealer + 1) % self.n
                nxt['dealer_moves'] += 1
                if nxt['dealer_moves'] % self.n == 0:
                    nxt['round_wind'] += 1
                if nxt['round_wind'] >= self.rounds_total:
                    over = True
        self._next = nxt
        result['over'] = over
        result['scores'] = [p.score for p in self.players]
        result['names'] = [p.name for p in self.players]
        self.result = result
        t = int(self.opts.get('timer') or 0)
        self.deadline = time.time() + 30 if t > 0 else None

    def advance_match(self):
        if self.result and self.result.get('over'):
            if self.family == 'jp' and self.sticks:
                top = max(self.players, key=lambda p: (p.score, -self.seat_wind(p.seat)))
                top.score += 1000 * self.sticks
                self.sticks = 0
            ranking = sorted(self.players, key=lambda p: -p.score)
            self.final = [{'seat': p.seat, 'name': p.name, 'score': p.score} for p in ranking]
            self.phase = 'over'
            self.deadline = None
            self.log('—— 對局結束 ——')
            self.add_event('over', 0)
            return
        for k, v in self._next.items():
            setattr(self, k, v)
        self.start_hand()

    # ------------------------------------------------------------- views
    def meld_view(self, owner, m):
        typ = m['type']
        if typ == 'ankan':
            return {'type': typ, 'tiles': sort_tiles(m['tiles']), 'side': -1}
        called = m['called']
        own = list(m['tiles'])
        own.remove(called)
        own = sort_tiles(own)
        rel = (m['from'] - owner.seat) % self.n
        if typ == 'chi':
            side = 0
        elif rel == self.n - 1:
            side = 0
        elif rel == 1:
            side = len(own)
        else:
            side = 1
        out = {'type': typ, 'tiles': own[:side] + [called] + own[side:], 'side': side}
        if typ == 'kakan':
            out['added'] = m['added']
        return out

    def visible_counts(self, seat):
        c = counts_of(self.players[seat].hand)
        for p in self.players:
            for d in p.discards:
                if not d['c']:
                    c[kind(d['t'])] += 1
            for m in p.melds:
                for t in meld_tiles(m):
                    c[kind(t)] += 1
            c[NORTH] += len(p.kita)
        if self.family == 'jp':
            for t in self.dora_all[:self.dora_revealed]:
                c[kind(t)] += 1
        return c

    def _wait_list(self, tiles, vis):
        return [[code(k), max(0, 4 - vis[k])] for k in self._concealed_waits(tiles)]

    def hints_for(self, seat):
        """Discard hints during own turn, wait info otherwise."""
        p = self.players[seat]
        vis = self.visible_counts(seat)
        if self.phase != 'playing':
            return None
        if self.stage == 'turn' and self.turn == seat:
            out = {}
            for t in set(p.hand):
                key = code(kind(t))
                if key in out:
                    continue
                rest = list(p.hand)
                rest.remove(t)
                w = self._wait_list(rest, vis)
                if w:
                    out[key] = w
            return {'discard': out}
        if len(p.hand) % 3 != 1:
            return None
        w = self._wait_list(p.hand, vis)
        if not w:
            return {'waits': []}
        info = {'waits': w, 'furiten': self.is_furiten(seat)}
        if self.family == 'jp' and not p.riichi:
            noyaku = []
            for wc, _ in w:
                ok = self.eval_win(seat, p.hand + [wc], wc, tsumo=False)
                if not ok:
                    tsumo_ok = p.menzen and self.eval_win(seat, p.hand + [wc], wc, tsumo=True)
                    noyaku.append([wc, 'tsumo' if tsumo_ok else 'none'])
            info['noyaku'] = noyaku
        return info

    def view(self, seat):
        now = time.time()
        players = []
        for p in self.players:
            players.append({
                'seat': p.seat, 'name': p.name, 'score': p.score,
                'wind': self.seat_wind(p.seat), 'dealer': p.seat == self.dealer,
                'melds': [self.meld_view(p, m) for m in p.melds],
                'discards': p.discards, 'flowers': p.flowers, 'kita': len(p.kita),
                'riichi': p.riichi, 'count': len(p.hand), 'ready': p.ready,
            })
        me = self.players[seat]
        hand = list(me.hand)
        drawn = None
        if self.phase == 'playing' and self.stage == 'turn' and self.turn == seat and self.drawn:
            drawn = self.drawn
            hand.remove(drawn)
        waiting_on = []
        if self.stage in ('call', 'chankan'):
            waiting_on = [s for s in self.pending if s not in self.responses]
        return {
            'variant': self.variant, 'family': self.family, 'n': self.n, 'me': seat,
            'phase': self.phase, 'stage': self.stage, 'turn': self.turn,
            'dealer': self.dealer, 'round_label': self.round_label(),
            'round_wind': self.round_wind, 'honba': self.honba, 'sticks': self.sticks,
            'renchan': self.renchan, 'remaining': self.remaining(),
            'dora': self.dora_all[:self.dora_revealed] if self.family == 'jp' else [],
            'players': players,
            'hand': sort_tiles(hand), 'drawn': drawn,
            'options': self.options_for(seat),
            'hints': self.hints_for(seat),
            'call': {'tile': self.call_tile, 'from': self.call_from}
            if self.stage in ('call', 'chankan') else None,
            'waiting_on': len(waiting_on),
            'deadline': max(0.0, self.deadline - now) if self.deadline else None,
            'last': list(self.last_discard) if self.last_discard else None,
            'events': self.events[-12:],
            'log': self.logs[-40:],
            'result': self.result if self.phase in ('result', 'over') else None,
            'final': self.final,
            'opts': self.opts,
        }
