"""American-style mahjong for 4 players, played with our own original hand card.

The official NMJL card is copyrighted and sold every year, so this game uses a card
written for this project instead: the standard mechanics (fixed hand patterns,
14 tiles, jokers, the Charleston with blind passes and the courtesy pass, exposures,
joker redemption), different hands.

Tiles (152): the 136 usual tiles, 8 flowers (all alike, code '9f') and 8 jokers ('1j').
Card patterns use suit letters A/B/C (three different suits), digits for numbers
(shifted together when the hand allows it), D for "the dragon of that suit"
(中=萬, 發=條, 白=筒) and the symbols 花 東 南 西 北 白 發 中.
"""
import itertools
import random
import time
from collections import Counter

from .errors import GameError
from .tiles import WIND_CN, code as tcode, kind as tkind, tile_name as ttile_name

FLOWER, JOKER = 34, 35
FLOWER_CODE, JOKER_CODE = '9f', '1j'
SUITS = 'mps'
DRAGON_OF_SUIT = {'m': 33, 's': 32, 'p': 31}
SYMBOL_KIND = {'東': 27, '南': 28, '西': 29, '北': 30, '白': 31, '發': 32, '中': 33, '花': FLOWER}
SIZE_NAME = {3: '碰', 4: '槓', 5: '五同'}
SIZE_EVENT = {3: 'pon', 4: 'kan', 5: 'quint'}

LENGTHS = {'one': ('單局', 0), 'east': ('一圈（4 局）', 1), 'south': ('兩圈（8 局）', 2),
           'full': ('四圈（16 局）', 4)}
CHARLESTON = ('full', 'one', 'none')

# ---------------------------------------------------------------------- the card
# (id, name, pattern, value, concealed, numbers-may-shift, note)
CARD = [
    ('連號', '數字可以整組往上平移（例如 1-2-3-4 也可以是 5-6-7-8）', [
        ('1', '連刻花', '花花 111A 222A 333A 444A', 25, False, True, '一種花色四組連續刻子'),
        ('2', '三連槓', '1111A 2222A 3333A 44A', 30, False, True, '三組連續槓，再接下一個數字的對子'),
        ('3', '龍伴連刻', '花花 111A 222A 333A DDDA', 25, False, True, '三組連續刻子配同花色的龍'),
        ('4', '三色連號', '111A 2222B 3333C 444A', 30, False, True, '四個連續數字分在三種花色'),
        ('5', '三色連槓', '花花 1111A 2222B 3333C', 30, False, True, '三個連續數字的槓，三種花色各一'),
        ('6', '雙順一槓', '12345A 12345B 1111C', 40, True, True, '兩種花色的五連張（單張不能用百搭）'),
    ]),
    ('單數 1 3 5 7 9', '', [
        ('7', '一色單數', '11A 333A 555A 777A 999A', 35, False, False, ''),
        ('8', '單數雙色', '1111A 333A 555B 7777B', 25, False, False, ''),
        ('9', '單數三槓 135', '花花 1111A 3333B 5555C', 30, False, False, ''),
        ('10', '單數三槓 579', '花花 5555A 7777B 9999C', 30, False, False, ''),
        ('11', '單數雙順', '13579A 13579B 5555C', 45, True, False, '單張不能用百搭'),
    ]),
    ('雙數 2 4 6 8', '', [
        ('12', '一色雙數', '花花 222A 444A 666A 888A', 30, False, False, ''),
        ('13', '雙數配龍', '22A 444A 666A 888A DDDA', 30, False, False, '龍要跟數字同花色'),
        ('14', '雙數雙色', '2222A 444A 666B 8888B', 25, False, False, ''),
        ('15', '雙數三元對', '22A 44A 66A 88A 中中 發發 白白', 40, True, False, '七個對子'),
    ]),
    ('同數', '圖上的 1 可以換成任何一個數字，整手一起換', [
        ('16', '同數三槓', '花花 1111A 1111B 1111C', 30, False, True, ''),
        ('17', '同數配龍', '111A DDDA 111B DDDB 11C', 30, False, True, '兩種花色各帶自己的龍'),
        ('18', '同數四風對', '11A 11B 11C 東東 南南 西西 北北', 40, True, True, '七個對子'),
        ('19', '東西同數', '東東東 西西西 1111A 1111B', 30, False, True, ''),
        ('20', '南北連槓', '南南南 北北北 1111A 2222A', 30, False, True, '兩個連續數字，同一花色'),
    ]),
    ('1 4 7・2 5 8・3 6 9', '', [
        ('21', '147 三色', '花花 1111A 4444B 7777C', 30, False, False, ''),
        ('22', '258 三色', '花花 2222A 5555B 8888C', 30, False, False, ''),
        ('23', '369 一色', '花花花 3333A 666A 9999A', 30, False, False, ''),
        ('24', '258 雙色對', '22A 55A 88A 22B 55B 88B DDC', 40, True, False, '龍是第三種花色的龍；七個對子'),
    ]),
    ('風・龍', '', [
        ('25', '四風會', '花花 東東東 南南南 西西西 北北北', 35, False, False, ''),
        ('26', '三元齊', '花花 中中中中 發發發發 白白白白', 35, False, False, ''),
        ('27', '東南雙龍', '東東東東 南南南南 DDDA DDDB', 30, False, False, '兩種不同的龍'),
        ('28', '一條龍', '123456789A DDDB 花花', 35, False, False, '龍是另一種花色的龍；單張不能用百搭'),
    ]),
    ('五同（一定要用百搭）', '每種牌只有 4 張，第 5 張要靠百搭', [
        ('29', '連號五同', '11111A 22222A 3333A', 45, False, True, ''),
        ('30', '三色五同', '11111A 2222B 33333C', 45, False, True, ''),
        ('31', '同數雙五同', '花花花花 11111A 11111B', 45, False, True, ''),
    ]),
    ('單張・對子（門清）', '只有單張和對子，不能用百搭', [
        ('32', '七連對', '11A 22A 33A 44A 55A 66A 77A', 50, True, True, ''),
        ('33', '字牌七對', '東東 南南 西西 北北 中中 發發 白白', 50, True, False, ''),
        ('34', '十四不靠', '東南西北 中發白 1A 9A 1B 9B 1C 9C 花', 50, True, False, '每張都不一樣'),
    ]),
]


def parse_pattern(pat):
    tokens = []
    for tok in pat.split():
        suit, body = '', tok
        if tok[-1] in 'ABC':
            suit, body = tok[-1], tok[:-1]
        runs = []
        for ch in body:
            if runs and runs[-1][0] == ch:
                runs[-1][1] += 1
            else:
                runs.append([ch, 1])
        for ch, _ in runs:
            needs_suit = ch.isdigit() or ch == 'D'
            if needs_suit != bool(suit) or not (needs_suit or ch in SYMBOL_KIND):
                raise ValueError('bad card token %r' % tok)
        tokens.append({'suit': suit, 'runs': [tuple(r) for r in runs]})
    return tokens


class Inst:
    """One concrete way to read a card hand: suits and numbers filled in."""
    __slots__ = ('hand', 'tokens', 'groups', 'where')

    def __init__(self, hand, tokens):
        self.hand = hand
        self.tokens = tokens                               # [[(kind, count), ...], ...] in card order
        self.groups = [g for tg in tokens for g in tg]
        self.where = {k: i for i, (k, _) in enumerate(self.groups)}


class Hand:
    def __init__(self, sec, hid, name, pattern, value, concealed, shift, note):
        self.section, self.id, self.name, self.pattern = sec, hid, name, pattern
        self.value, self.concealed, self.shift, self.note = value, concealed, shift, note
        self.tokens = parse_pattern(pattern)
        self.insts = self._instantiate()

    def _instantiate(self):
        letters = sorted({t['suit'] for t in self.tokens if t['suit']})
        digits = [int(ch) for t in self.tokens for ch, _ in t['runs'] if ch.isdigit()]
        shifts = range(0, 10 - max(digits)) if (self.shift and digits) else [0]
        seen, out = set(), []
        for perm in itertools.permutations(SUITS, len(letters)):
            sm = dict(zip(letters, perm))
            for s in shifts:
                tokens = []
                for t in self.tokens:
                    tg = []
                    for ch, cnt in t['runs']:
                        if ch.isdigit():
                            k = SUITS.index(sm[t['suit']]) * 9 + int(ch) + s - 1
                        elif ch == 'D':
                            k = DRAGON_OF_SUIT[sm[t['suit']]]
                        else:
                            k = SYMBOL_KIND[ch]
                        tg.append((k, cnt))
                    tokens.append(tg)
                key = tuple(sorted(g for tg in tokens for g in tg))
                if key in seen:
                    continue
                seen.add(key)
                inst = Inst(self, tokens)
                if sum(c for _, c in inst.groups) != 14 or len(inst.where) != len(inst.groups):
                    raise ValueError('card hand %s is not 14 distinct groups' % self.id)
                out.append(inst)
        return out

    def public(self):
        return {'id': self.id, 'name': self.name, 'value': self.value, 'concealed': self.concealed,
                'shift': self.shift and len({ch for t in self.tokens for ch, _ in t['runs'] if ch.isdigit()}) > 1,
                'free': self.shift and len({ch for t in self.tokens for ch, _ in t['runs'] if ch.isdigit()}) == 1,
                'note': self.note,
                'tokens': [{'suit': t['suit'], 'runs': [list(r) for r in t['runs']]} for t in self.tokens]}


HANDS = []
SECTIONS = []
for _title, _sub, _hands in CARD:
    _sec = {'title': _title, 'sub': _sub, 'hands': []}
    for _h in _hands:
        hand = Hand(_title, *_h)
        HANDS.append(hand)
        _sec['hands'].append(hand)
    SECTIONS.append(_sec)
ALL_INSTS = [i for h in HANDS for i in h.insts]


def card_public():
    return {'sections': [{'title': s['title'], 'sub': s['sub'], 'hands': [h.public() for h in s['hands']]}
                         for s in SECTIONS]}


# ---------------------------------------------------------------------- tiles
def akind(t):
    if t[1] == 'j':
        return JOKER
    if t[1] == 'f':
        return FLOWER
    return tkind(t)


def acode(k):
    if k == JOKER:
        return JOKER_CODE
    if k == FLOWER:
        return FLOWER_CODE
    return tcode(k)


def aname(t):
    if t[1] == 'j':
        return '百搭'
    if t[1] == 'f':
        return '花'
    return ttile_name(t)


def asort(tiles):
    return sorted(tiles, key=akind)


def build_wall(rng):
    wall = [tcode(k) for k in range(34) for _ in range(4)] + [FLOWER_CODE] * 8 + [JOKER_CODE] * 8
    rng.shuffle(wall)
    return wall


def counts_of(tiles):
    c = [0] * 36
    for t in tiles:
        c[akind(t)] += 1
    return c


def distance(inst, counts, jokers, exposures):
    """Tiles still missing for this reading of a hand, or None if the exposures do not fit it.

    counts: concealed natural tiles by kind; jokers: concealed jokers;
    exposures: [(kind, size)] already on the table.  Jokers only fill groups of 3 or more."""
    used = set()
    for k, size in exposures:
        i = inst.where.get(k)
        if i is None or i in used or inst.groups[i][1] != size:
            return None
        used.add(i)
    need_nat = need_j = 0
    for i, (k, c) in enumerate(inst.groups):
        if i in used:
            continue
        short = c - min(counts[k], c)
        if c >= 3:
            need_j += short
        else:
            need_nat += short
    return need_nat + max(0, need_j - jokers)


# ---------------------------------------------------------------------- game
class Player:
    def __init__(self, seat, name):
        self.seat = seat
        self.name = name
        self.score = 0
        self.ready = False
        self.reset_hand()

    def reset_hand(self):
        self.hand = []
        self.melds = []           # {'size', 'k', 'own': [tiles from hand], 'called': tile, 'from': seat}
        self.discards = []
        self.flowers = []
        self.kita = []
        self.riichi = False
        self.received = []        # tiles just received in the Charleston (highlighted)
        self.ch_sel = None
        self.ch_blind = 0         # tiles passed on blind (unseen) in this Charleston step
        self.ch_vote = None
        self.courtesy = None

    def exposures(self):
        return [(m['k'], m['size']) for m in self.melds]

    def meld_tiles(self):
        return [t for m in self.melds for t in m['own'] + [m['called']]]


PASS_OFFSET = {'R': 1, 'A': 2, 'L': 3}
PASS_NAME = {'R': '右家', 'A': '對家', 'L': '左家'}


class AmericanGame:
    family = 'am'

    def __init__(self, variant, names, options=None, seed=None):
        self.variant = variant
        self.n = len(names)
        if self.n != 4:
            raise GameError('人數不符')
        self.opts = dict(options or {})
        if self.opts.get('length') not in LENGTHS:
            self.opts['length'] = 'east'
        if self.opts.get('charleston') not in CHARLESTON:
            self.opts['charleston'] = 'full'
        self.rng = random.Random(seed)
        self.players = [Player(i, nm) for i, nm in enumerate(names)]
        self.seq = 0
        self.events = []
        self.logs = []
        self.result = None
        self.final = None
        self.deadline = None
        self.dealer = 0
        self.round_wind = 0
        self.dealer_moves = 0
        self.hands_played = 0
        self.honba = self.sticks = self.renchan = 0
        self._hint_cache = {}
        self.start_hand()

    # ------------------------------------------------------------------ utils
    @property
    def rounds_total(self):
        return LENGTHS[self.opts['length']][1]

    def seat_wind(self, seat):
        return (seat - self.dealer) % self.n

    def log(self, text):
        self.logs.append(text)
        del self.logs[:-80]

    def add_event(self, typ, seat, tile=None):
        self.seq += 1
        self.events.append({'seq': self.seq, 'type': typ, 'seat': seat, 'tile': tile})
        del self.events[:-30]

    def name(self, seat):
        return self.players[seat].name

    def round_label(self):
        total = self.rounds_total * self.n
        return '第 %d 局' % (self.dealer_moves + 1) + ('／%d' % total if total else '')

    def remaining(self):
        return len(self.wall)

    def _timer(self):
        t = int(self.opts.get('timer') or 0)
        return time.time() + t if t > 0 else None

    def eligible(self, p, exposing=False):
        exposed = exposing or bool(p.melds)
        return [i for i in ALL_INSTS if not (exposed and i.hand.concealed)]

    # ------------------------------------------------------------- hand setup
    def start_hand(self):
        for p in self.players:
            p.reset_hand()
            p.ready = False
        self.phase = 'playing'
        self.result = None
        self.wall = build_wall(self.rng)
        self.pending = {}
        self.responses = {}
        self.call_tile = None
        self.call_from = None
        self.last_discard = None
        self.drawn = None
        self.win_from = None
        self.turn = self.dealer
        order = [(self.dealer + i) % self.n for i in range(self.n)]
        for _ in range(13):
            for s in order:
                self.players[s].hand.append(self.wall.pop(0))
        self.players[self.dealer].hand.append(self.wall.pop(0))
        self.log('—— %s 開始，莊家：%s ——' % (self.round_label(), self.name(self.dealer)))
        self.add_event('start', self.dealer)
        mode = self.opts['charleston']
        if mode == 'none':
            self.ch_steps = []
        elif mode == 'one':
            self.ch_steps = ['R', 'A', 'L']
        else:
            self.ch_steps = ['R', 'A', 'L', 'vote', 'cvote', 'cpass']
        self.ch_i = 0
        if self.ch_steps:
            self.stage = 'charleston'
            self.begin_step()
        else:
            self.begin_play()

    # ------------------------------------------------------------- Charleston
    @property
    def ch_step(self):
        return self.ch_steps[self.ch_i] if self.stage == 'charleston' else None

    def ch_round(self):
        step = self.ch_step
        if step in ('cvote', 'cpass'):
            return 'courtesy'
        if step == 'vote':
            return 'vote'
        return 2 if 'vote' in self.ch_steps[:self.ch_i] else 1

    def blind_ok(self):
        """Blind passing is allowed on the last pass of each Charleston:
        the first left and the second (last) right."""
        step = self.ch_step
        return (step == 'L' and self.ch_round() == 1) or (step == 'R' and self.ch_round() == 2)

    def ch_label(self):
        step = self.ch_step
        if step in PASS_OFFSET:
            return '換牌第%s輪：選 3 張傳給%s%s' % ('一' if self.ch_round() == 1 else '二', PASS_NAME[step],
                                            '（可以盲傳）' if self.blind_ok() else '')
        if step == 'vote':
            return '要不要再換第二輪？（只要有一個人不要就不換）'
        if step == 'cvote':
            return '禮貌換牌：要跟對家換幾張？（0～3，兩人取比較少的）'
        if step == 'cpass':
            return '禮貌換牌：選要給對家的牌'
        return ''

    def ch_need(self, seat):
        step = self.ch_step
        if step in PASS_OFFSET:
            return 3
        if step == 'cpass':
            a = self.players[seat].courtesy or 0
            b = self.players[(seat + 2) % self.n].courtesy or 0
            return min(a, b)
        return None

    def ch_done(self, seat):
        p = self.players[seat]
        step = self.ch_step
        if step in PASS_OFFSET or step == 'cpass':
            return p.ch_sel is not None
        if step == 'vote':
            return p.ch_vote is not None
        if step == 'cvote':
            return p.courtesy is not None
        return True

    def begin_step(self):
        step = self.ch_step
        for p in self.players:
            p.ch_sel = None
            p.ch_blind = 0
            if step == 'vote':
                p.ch_vote = None
            if step == 'cvote':
                p.courtesy = None
        if step == 'cpass':
            for p in self.players:
                if self.ch_need(p.seat) == 0:
                    p.ch_sel = []
            if all(p.ch_sel == [] for p in self.players):
                self.log('沒有人要禮貌換牌')
                return self.next_step()
        self.deadline = self._timer()

    def next_step(self):
        self.ch_i += 1
        if self.ch_i >= len(self.ch_steps):
            return self.begin_play()
        self.begin_step()

    def act_charleston(self, seat, a):
        p = self.players[seat]
        step = self.ch_step
        t = a.get('type')
        if self.ch_done(seat):
            raise GameError('你已經決定了，等其他人')
        if step in PASS_OFFSET or step == 'cpass':
            if t != 'pass_tiles':
                raise GameError('現在要選牌傳出')
            tiles = [str(x) for x in (a.get('tiles') or [])]
            try:
                blind = int(a.get('blind') or 0)
            except (TypeError, ValueError):
                raise GameError('盲傳張數錯誤')
            if blind and not self.blind_ok():
                raise GameError('這一次不能盲傳')
            if not 0 <= blind <= 3:
                raise GameError('盲傳張數錯誤')
            need = self.ch_need(seat) - blind
            if len(tiles) != need:
                raise GameError('要選 %d 張' % need)
            if any(x == JOKER_CODE for x in tiles):
                raise GameError('百搭不能傳出')
            have = Counter(p.hand)
            for x, c in Counter(tiles).items():
                if have[x] < c:
                    raise GameError('手上沒有這張牌')
            p.ch_sel = tiles
            p.ch_blind = blind
        elif step == 'vote':
            if t != 'vote':
                raise GameError('請先投票')
            p.ch_vote = bool(a.get('yes'))
        elif step == 'cvote':
            if t != 'courtesy':
                raise GameError('請選要換幾張')
            try:
                n = int(a.get('n'))
            except (TypeError, ValueError):
                raise GameError('張數錯誤')
            if not 0 <= n <= 3:
                raise GameError('張數錯誤')
            p.courtesy = min(n, sum(1 for x in p.hand if x != JOKER_CODE))
        if all(self.ch_done(s) for s in range(self.n)):
            self.finish_step()

    def finish_step(self):
        step = self.ch_step
        if step in PASS_OFFSET or step == 'cpass':
            off = PASS_OFFSET.get(step, 2)
            got = self.resolve_passes(off)
            for p in self.players:
                for x in p.ch_sel:
                    p.hand.remove(x)
            for p in self.players:
                p.received = got[p.seat]
                p.hand.extend(got[p.seat])
            if step == 'cpass':
                self.log('禮貌換牌完成')
            else:
                blinds = ['%s 盲傳 %d 張' % (p.name, p.ch_blind) for p in self.players if p.ch_blind]
                self.log('換牌：大家傳 3 張給%s%s' % (PASS_NAME[step],
                                                 '（%s）' % '、'.join(blinds) if blinds else ''))
            self.add_event('pass3', self.dealer)
        elif step == 'vote':
            if all(p.ch_vote for p in self.players):
                self.ch_steps[self.ch_i + 1:self.ch_i + 1] = ['L', 'A', 'R']
                self.log('大家都同意，換第二輪')
            else:
                no = [p.name for p in self.players if not p.ch_vote]
                self.log('%s 不換第二輪' % '、'.join(no))
        elif step == 'cvote':
            for a in range(2):
                b = a + 2
                k = min(self.players[a].courtesy, self.players[b].courtesy)
                if k:
                    self.log('%s 和 %s 禮貌換 %d 張' % (self.name(a), self.name(b), k))
        self.next_step()

    def resolve_passes(self, off):
        """Tiles each seat receives in one Charleston pass, by seat.

        A seat passes its chosen tiles (p.ch_sel) plus p.ch_blind tiles taken, unseen,
        from the ones being passed to it in this same pass (a blind pass). Which of the
        incoming tiles go on blind is random; the seat keeps and sees the rest.
        """
        n = self.n
        src = lambda s: (s - off) % n          # the seat that passes to s
        size = [len(p.ch_sel) + p.ch_blind for p in self.players]
        any_blind = any(p.ch_blind for p in self.players)
        perm = {}
        for p in self.players:
            order = list(range(size[src(p.seat)]))
            if any_blind:
                self.rng.shuffle(order)
            perm[p.seat] = order               # incoming slot j of p = outgoing slot order[j] of src(p)

        def tile_at(s, k):
            # The real tile in outgoing slot k of seat s: its own picks first, then the
            # incoming slots it forwards blind. Every kept slot ends at someone's own pick.
            for _ in range(4 * n):
                own = self.players[s].ch_sel
                if k < len(own):
                    return own[k]
                k, s = perm[s][k - len(own)], src(s)
            return None

        got = {}
        for p in self.players:
            r = src(p.seat)
            got[p.seat] = [t for t in (tile_at(r, perm[p.seat][j]) for j in range(p.ch_blind, size[r]))
                           if t is not None]
        return got

    def auto_charleston(self, seat):
        p = self.players[seat]
        step = self.ch_step
        if step in PASS_OFFSET or step == 'cpass':
            tiles = self.worst_tiles(p, self.ch_need(seat))
            self.act_charleston(seat, {'type': 'pass_tiles', 'tiles': tiles})
        elif step == 'vote':
            self.act_charleston(seat, {'type': 'vote', 'yes': False})
        elif step == 'cvote':
            self.act_charleston(seat, {'type': 'courtesy', 'n': 0})

    # ------------------------------------------------------------- play
    def begin_play(self):
        self.stage = 'turn'
        self.turn = self.dealer
        self.drawn = None
        self.win_from = None
        self.deadline = self._timer()
        self.log('換牌結束，%s 先打' % self.name(self.dealer) if self.ch_steps else '%s 先打' % self.name(self.dealer))

    def draw_for(self, seat):
        if not self.wall:
            return self.wall_game()
        p = self.players[seat]
        t = self.wall.pop(0)
        p.hand.append(t)
        self.drawn = t
        self.turn = seat
        self.stage = 'turn'
        self.win_from = None
        self.pending = {}
        self.responses = {}
        self.deadline = self._timer()

    def best_win(self, p, tiles):
        """Best scoring card hand for these concealed tiles plus p's exposures, or None."""
        if len(tiles) + len(p.meld_tiles()) != 14:
            return None
        counts = counts_of(tiles)
        jokers = counts[JOKER]
        exps = p.exposures()
        no_joker = jokers == 0 and JOKER_CODE not in p.meld_tiles()
        best = None
        for inst in self.eligible(p):
            if distance(inst, counts, jokers, exps) != 0:
                continue
            h = inst.hand
            double = no_joker and any(c >= 3 for _, c in inst.groups)
            value = h.value * (2 if double else 1)
            if best is None or value > best['value']:
                best = {'inst': inst, 'value': value, 'double': double}
        return best

    def swap_options(self, seat):
        p = self.players[seat]
        mine = {akind(t) for t in p.hand}
        out = []
        for q in self.players:
            for i, m in enumerate(q.melds):
                if JOKER_CODE in m['own'] and m['k'] in mine:
                    out.append({'seat': q.seat, 'meld': i, 'tile': acode(m['k'])})
        return out

    def turn_options(self, seat):
        p = self.players[seat]
        return {'kind': 'turn', 'allowed': sorted(set(p.hand)),
                'mahjong': self.best_win(p, p.hand) is not None,
                'swaps': self.swap_options(seat)}

    def can_expose(self, p, k, size):
        exps = p.exposures() + [(k, size)]
        counts = [0] * 36
        return any(distance(i, counts, 0, exps) is not None for i in self.eligible(p, exposing=True))

    def call_options(self, seat, frm, tile):
        p = self.players[seat]
        k = akind(tile)
        o = {}
        if self.best_win(p, p.hand + [tile]):
            o['mahjong'] = True
        have = sum(1 for t in p.hand if akind(t) == k) + sum(1 for t in p.hand if t == JOKER_CODE)
        sizes = [s for s in (3, 4, 5) if have >= s - 1 and self.can_expose(p, k, s)]
        if sizes:
            o['expose'] = sizes
        if o:
            o.update(kind='call', tile=tile, **{'from': frm})
        return o or None

    def options_for(self, seat):
        if self.phase != 'playing':
            return None
        if self.stage == 'charleston':
            if self.ch_done(seat):
                return None
            o = {'kind': 'charleston', 'step': self.ch_step}
            if self.ch_step == 'cvote':
                o['max'] = min(3, sum(1 for x in self.players[seat].hand if x != JOKER_CODE))
            else:
                o['need'] = self.ch_need(seat)
                if self.blind_ok():
                    o['blind'] = True
            return o
        if self.stage == 'turn':
            return self.turn_options(seat) if seat == self.turn else None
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
        if self.stage == 'charleston':
            return self.act_charleston(seat, a)
        if self.stage == 'turn':
            if seat != self.turn:
                raise GameError('還沒輪到你')
            if t == 'discard':
                return self.act_discard(seat, a.get('tile'))
            if t in ('mahjong', 'tsumo'):
                return self.act_mahjong(seat)
            if t == 'swap':
                return self.act_swap(seat, a.get('seat'), a.get('meld'))
            raise GameError('現在只能打牌')
        if seat not in self.pending or seat in self.responses:
            raise GameError('現在沒有可以做的動作')
        o = self.pending[seat]
        if t == 'ron':
            t = 'mahjong'
        if t == 'pass':
            r = {'type': 'pass'}
        elif t == 'mahjong' and o.get('mahjong'):
            r = {'type': 'mahjong'}
        elif t == 'expose' and a.get('size') in o.get('expose', []):
            r = {'type': 'expose', 'size': a.get('size')}
        else:
            raise GameError('不能這樣做')
        self.responses[seat] = r
        if self._can_resolve():
            self.resolve_calls()

    def act_discard(self, seat, tile):
        p = self.players[seat]
        if tile not in p.hand:
            raise GameError('手上沒有這張牌')
        tg = tile == self.drawn
        p.hand.remove(tile)
        p.discards.append({'t': tile, 'tg': tg, 'r': False, 'c': False})
        p.received = []
        self.drawn = None
        self.win_from = None
        self.last_discard = (seat, len(p.discards) - 1)
        self.add_event('discard', seat, tile)
        self.open_calls(seat, tile)

    def open_calls(self, seat, tile):
        self.pending = {}
        self.responses = {}
        self.call_tile = tile
        self.call_from = seat
        if tile != JOKER_CODE:           # a discarded joker is dead
            for i in range(1, self.n):
                s = (seat + i) % self.n
                o = self.call_options(s, seat, tile)
                if o:
                    self.pending[s] = o
        if not self.pending:
            self.stage = 'call'
            return self.resolve_calls()
        self.stage = 'call'
        self.deadline = self._timer()

    def _can_resolve(self):
        waiting = [s for s in self.pending if s not in self.responses]
        if not waiting:
            return True
        if any(self.pending[s].get('mahjong') for s in waiting):
            return False
        if any(r['type'] == 'mahjong' for r in self.responses.values()):
            return True
        if any(self.pending[s].get('expose') for s in waiting):
            return False
        return any(r['type'] == 'expose' for r in self.responses.values())

    def resolve_calls(self):
        seat, tile = self.call_from, self.call_tile
        order = [(seat + i) % self.n for i in range(1, self.n)]
        responses = self.responses
        self.pending = {}
        self.responses = {}
        for s in order:
            if responses.get(s, {}).get('type') == 'mahjong':
                p = self.players[s]
                self._mark_called()
                return self.win(s, p.hand + [tile], tile, seat)
        for s in order:
            r = responses.get(s)
            if r and r['type'] == 'expose':
                return self.do_expose(s, r['size'])
        self.draw_for((seat + 1) % self.n)

    def _mark_called(self):
        seat, idx = self.last_discard
        self.players[seat].discards[idx]['c'] = True

    def do_expose(self, seat, size):
        p = self.players[seat]
        tile, frm = self.call_tile, self.call_from
        k = akind(tile)
        own = [t for t in p.hand if akind(t) == k][:size - 1]
        while len(own) < size - 1:
            own.append(JOKER_CODE)
        for t in own:
            p.hand.remove(t)
        p.melds.append({'size': size, 'k': k, 'own': own, 'called': tile, 'from': frm})
        self._mark_called()
        self.add_event(SIZE_EVENT[size], seat, tile)
        self.log('%s %s %s' % (p.name, SIZE_NAME[size], aname(tile)))
        self.turn = seat
        self.stage = 'turn'
        self.drawn = None
        self.win_from = frm
        self.deadline = self._timer()

    def act_swap(self, seat, owner, idx):
        try:
            q = self.players[int(owner)]
            m = q.melds[int(idx)]
        except (TypeError, ValueError, IndexError):
            raise GameError('找不到那組牌')
        p = self.players[seat]
        natural = next((t for t in p.hand if akind(t) == m['k']), None)
        if JOKER_CODE not in m['own'] or natural is None:
            raise GameError('不能換這張百搭')
        p.hand.remove(natural)
        m['own'][m['own'].index(JOKER_CODE)] = natural
        p.hand.append(JOKER_CODE)
        if self.drawn == natural and natural not in p.hand:
            self.drawn = None
        self.add_event('swap', seat, natural)
        self.log('%s 用 %s 換回 %s 的百搭' % (p.name, aname(natural), '自己' if q is p else q.name))

    def act_mahjong(self, seat):
        p = self.players[seat]
        if not self.best_win(p, p.hand):
            raise GameError('還不能胡')
        if self.win_from is not None:
            tile = self.call_tile
        else:
            tile = self.drawn if self.drawn in p.hand else p.hand[-1]
        self.win(seat, list(p.hand), tile, self.win_from)

    # ------------------------------------------------------------- settlement
    def arrange(self, p, inst, tiles):
        """The winning (or target) hand laid out in card order: [[tile, ...], ...]."""
        pool = list(tiles)
        meld_of = {}
        for m in p.melds:
            meld_of[m['k']] = m['own'] + [m['called']]
        out = []
        for tg in inst.tokens:
            grp = []
            for k, c in tg:
                if k in meld_of:
                    grp += asort(meld_of[k])
                    continue
                got = [t for t in pool if akind(t) == k][:c]
                for t in got:
                    pool.remove(t)
                while len(got) < c and JOKER_CODE in pool:
                    pool.remove(JOKER_CODE)
                    got.append(JOKER_CODE)
                grp += got
            out.append(grp)
        return out

    def win(self, seat, tiles, tile, frm):
        p = self.players[seat]
        res = self.best_win(p, tiles)
        if not res:
            raise GameError('還不能胡')
        tsumo = frm is None
        inst, value = res['inst'], res['value']
        deltas = [0] * self.n
        if tsumo:
            for o in range(self.n):
                if o != seat:
                    deltas[o] -= 2 * value
            pay = '三家各付 %d' % (2 * value)
        else:
            for o in range(self.n):
                if o != seat:
                    deltas[o] -= (2 if o == frm else 1) * value
            pay = '%s 付 %d，另外兩家各付 %d' % (self.name(frm), 2 * value, value)
        deltas[seat] = -sum(deltas)
        hand = list(tiles)
        if tile in hand:
            hand.remove(tile)
        h = inst.hand
        yaku = [{'name': '#%s %s%s' % (h.id, h.name, '（C 門清）' if h.concealed else ''), 'val': '%d 分' % h.value}]
        if res['double']:
            yaku.append({'name': '無百搭', 'val': '×2'})
        rec = {
            'seat': seat, 'name': p.name, 'tsumo': tsumo, 'from': frm,
            'hand': asort(hand), 'win_tile': tile,
            'melds': [self.meld_view(p, m) for m in p.melds], 'flowers': [], 'kita': 0,
            'yaku': yaku, 'riichi': False, 'points': deltas[seat],
            'arranged': self.arrange(p, inst, tiles),
            'summary': '%d 分　%s' % (value, pay),
        }
        self.add_event('tsumo' if tsumo else 'ron', seat, tile)
        self.log('%s %s！（#%s %s，%d 分）' % (p.name, '自摸' if tsumo else '胡', h.id, h.name, value))
        for i, q in enumerate(self.players):
            q.score += deltas[i]
        self.end_hand({'type': 'win', 'title': self.round_label(), 'wins': [rec], 'deltas': deltas})

    def wall_game(self):
        self.add_event('draw', self.dealer)
        self.log('牌摸完了，這局不算分')
        self.end_hand({'type': 'draw', 'title': self.round_label(), 'tenpai': [], 'hands': {},
                       'deltas': [0] * self.n})

    def end_hand(self, result):
        self.phase = 'result'
        self.stage = 'ended'
        self.pending = {}
        self.responses = {}
        self.hands_played += 1
        for p in self.players:
            p.ready = False
        nxt = {'dealer': (self.dealer + 1) % self.n, 'dealer_moves': self.dealer_moves + 1,
               'round_wind': self.round_wind}
        if nxt['dealer_moves'] % self.n == 0:
            nxt['round_wind'] += 1
        over = self.opts['length'] == 'one' or nxt['round_wind'] >= self.rounds_total
        self._next = nxt
        result['over'] = over
        result['scores'] = [p.score for p in self.players]
        result['names'] = [p.name for p in self.players]
        self.result = result
        t = int(self.opts.get('timer') or 0)
        self.deadline = time.time() + 30 if t > 0 else None

    def act_ready(self, seat):
        if self.phase != 'result':
            return
        self.players[seat].ready = True
        if all(p.ready for p in self.players):
            self.advance_match()

    def advance_match(self):
        if self.result and self.result.get('over'):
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

    # ------------------------------------------------------------- timers / autopilot
    def tile_scores(self, p):
        counts = counts_of(p.hand)
        jokers = counts[JOKER]
        exps = p.exposures()
        scored = []
        for inst in self.eligible(p):
            d = distance(inst, counts, jokers, exps)
            if d is not None:
                scored.append((d, -inst.hand.value, inst))
        scored.sort(key=lambda x: (x[0], x[1]))
        score = Counter()
        for d, _, inst in scored[:8]:
            w = 1.0 / (1 + d)
            for k, c in inst.groups:
                score[k] += w * min(1.0, c / max(1, counts[k]))
        return score

    def worst_tiles(self, p, n):
        sc = self.tile_scores(p)
        cand = [t for t in p.hand if t != JOKER_CODE]
        cand.sort(key=lambda t: (sc.get(akind(t), 0), akind(t)))
        return cand[:n]

    def auto_discard(self, seat):
        p = self.players[seat]
        worst = self.worst_tiles(p, 1)
        tile = worst[0] if worst else p.hand[-1]
        sc = self.tile_scores(p)
        if self.drawn in p.hand and self.drawn != JOKER_CODE and \
                sc.get(akind(self.drawn), 0) <= sc.get(akind(tile), 0):
            tile = self.drawn
        self.act_discard(seat, tile)

    def tick(self, now):
        if self.phase == 'playing':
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

    def on_timeout(self):
        if self.stage == 'charleston':
            for s in range(self.n):
                if self.stage == 'charleston' and not self.ch_done(s):
                    self.auto_charleston(s)
        elif self.stage == 'turn':
            self.log('%s 超時，自動打牌' % self.name(self.turn))
            self.auto_discard(self.turn)
        elif self.stage == 'call':
            for s in self.pending:
                if s not in self.responses:
                    self.responses[s] = {'type': 'pass'}
            self.resolve_calls()

    def auto_act(self, seat):
        if self.phase == 'result':
            if not self.players[seat].ready:
                self.act_ready(seat)
                return True
            return False
        if self.phase != 'playing':
            return False
        if self.stage == 'charleston':
            if not self.ch_done(seat):
                self.auto_charleston(seat)
                return True
            return False
        if self.stage == 'turn' and self.turn == seat:
            self.auto_discard(seat)
            return True
        if self.stage == 'call' and seat in self.pending and seat not in self.responses:
            self.act(seat, {'type': 'pass'})
            return True
        return False

    # ------------------------------------------------------------- views
    def meld_view(self, owner, m):
        own = asort(m['own'])
        rel = (m['from'] - owner.seat) % self.n
        if rel == self.n - 1:
            side = 0
        elif rel == 1:
            side = len(own)
        else:
            side = 1
        return {'type': SIZE_EVENT[m['size']], 'tiles': own[:side] + [m['called']] + own[side:], 'side': side,
                'jokers': m['own'].count(JOKER_CODE)}

    def hints_for(self, seat):
        if self.phase != 'playing':
            return None
        p = self.players[seat]
        key = (tuple(sorted(p.hand)), tuple(p.exposures()), tuple(tuple(m['own']) for m in p.melds))
        cached = self._hint_cache.get(seat)
        if cached and cached[0] == key:
            return cached[1]
        counts = counts_of(p.hand)
        jokers = counts[JOKER]
        exps = p.exposures()
        best = {}
        for inst in self.eligible(p):
            d = distance(inst, counts, jokers, exps)
            if d is None:
                continue
            h = inst.hand
            if h.id not in best or d < best[h.id][0]:
                best[h.id] = (d, inst)
        ranked = sorted(best.values(), key=lambda x: (x[0], -x[1].hand.value))[:3]
        cands = []
        for d, inst in ranked:
            h = inst.hand
            cands.append({'id': h.id, 'name': h.name, 'value': h.value, 'concealed': h.concealed,
                          'need': d, 'groups': self.target_slots(p, inst)})
        used = set()
        if ranked:
            used = {k for k, _ in ranked[0][1].groups}
        spare = sorted({t for t in p.hand if t != JOKER_CODE and akind(t) not in used}, key=akind)
        out = {'cands': cands, 'spare': spare}
        self._hint_cache[seat] = (key, out)
        return out

    def target_slots(self, p, inst):
        """Target hand with what I hold: [[[tile, state], ...], ...]; state h=have j=joker n=need e=exposed."""
        counts = counts_of(p.hand)
        jokers = counts[JOKER]
        meld_of = {m['k']: m for m in p.melds}
        out = []
        for tg in inst.tokens:
            grp = []
            for k, c in tg:
                if k in meld_of:
                    m = meld_of[k]
                    grp += [[t, 'e'] for t in asort(m['own'] + [m['called']])]
                    continue
                have = min(counts[k], c)
                grp += [[acode(k), 'h']] * have
                short = c - have
                if c >= 3:
                    j = min(jokers, short)
                    jokers -= j
                    grp += [[JOKER_CODE, 'j']] * j
                    short -= j
                grp += [[acode(k), 'n']] * short
            out.append(grp)
        return out

    def view(self, seat):
        now = time.time()
        players = []
        for p in self.players:
            players.append({
                'seat': p.seat, 'name': p.name, 'score': p.score,
                'wind': self.seat_wind(p.seat), 'dealer': p.seat == self.dealer,
                'melds': [self.meld_view(p, m) for m in p.melds],
                'discards': p.discards, 'flowers': [], 'kita': 0,
                'riichi': False, 'count': len(p.hand), 'ready': p.ready,
                'ch_done': self.ch_done(p.seat) if self.stage == 'charleston' else None,
            })
        me = self.players[seat]
        hand = list(me.hand)
        drawn = None
        if self.phase == 'playing' and self.stage == 'turn' and self.turn == seat and self.drawn in hand:
            drawn = self.drawn
            hand.remove(drawn)
        waiting_on = []
        if self.stage == 'call':
            waiting_on = [s for s in self.pending if s not in self.responses]
        ch = None
        if self.phase == 'playing' and self.stage == 'charleston':
            ch = {'step': self.ch_step, 'label': self.ch_label(), 'round': self.ch_round(),
                  'waiting': sum(1 for s in range(self.n) if not self.ch_done(s)),
                  'need': self.ch_need(seat), 'done': self.ch_done(seat), 'blind': self.blind_ok(),
                  'courtesy': [p.courtesy for p in self.players] if self.ch_step == 'cpass' else None}
        return {
            'variant': self.variant, 'family': self.family, 'n': self.n, 'me': seat,
            'phase': self.phase, 'stage': self.stage, 'turn': self.turn,
            'dealer': self.dealer, 'round_label': self.round_label(),
            'round_wind': self.round_wind, 'honba': 0, 'sticks': 0, 'renchan': 0,
            'remaining': self.remaining(), 'dora': [],
            'players': players,
            'hand': asort(hand), 'drawn': drawn, 'received': list(me.received),
            'options': self.options_for(seat),
            'hints': self.hints_for(seat),
            'charleston': ch,
            'call': {'tile': self.call_tile, 'from': self.call_from} if self.stage == 'call' else None,
            'waiting_on': len(waiting_on),
            'deadline': max(0.0, self.deadline - now) if self.deadline else None,
            'last': list(self.last_discard) if self.last_discard else None,
            'events': self.events[-12:],
            'log': self.logs[-40:],
            'result': self.result if self.phase in ('result', 'over') else None,
            'final': self.final,
            'opts': self.opts,
        }
