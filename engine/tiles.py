"""Tile codes and helpers.

A physical tile is a 2-char string:
  1m..9m  萬子   (0m = red five)
  1p..9p  筒子   (0p = red five)
  1s..9s  條子   (0s = red five)
  1z..7z  東 南 西 北 白 發 中
  1f..8f  春 夏 秋 冬 梅 蘭 竹 菊   (Taiwanese flowers)

For hand logic tiles are reduced to a "kind" index:
  0-8 m, 9-17 p, 18-26 s, 27-33 honours, 34-41 flowers.
"""
import random

HONOR_NAMES = ['東', '南', '西', '北', '白', '發', '中']
FLOWER_NAMES = ['春', '夏', '秋', '冬', '梅', '蘭', '竹', '菊']
NUM_CN = '一二三四五六七八九'
SUIT_CN = {'m': '萬', 'p': '筒', 's': '條'}
WIND_CN = ['東', '南', '西', '北']

EAST, SOUTH, WEST, NORTH, HAKU, HATSU, CHUN = range(27, 34)
DRAGONS = (HAKU, HATSU, CHUN)
WINDS = (EAST, SOUTH, WEST, NORTH)
YAOCHU = (0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33)


def kind(t):
    n = ord(t[0]) - 48
    s = t[1]
    if s == 'z':
        return 26 + n
    if s == 'f':
        return 33 + n
    if n == 0:
        n = 5
    return 'mps'.index(s) * 9 + n - 1


def code(k):
    """Canonical tile code of a kind (never the red version)."""
    if k < 27:
        return '%d%s' % (k % 9 + 1, 'mps'[k // 9])
    if k < 34:
        return '%dz' % (k - 26)
    return '%df' % (k - 33)


def is_red(t):
    return t[0] == '0'


def is_flower(t):
    return t[1] == 'f'


def is_honor(k):
    return 27 <= k < 34


def is_terminal(k):
    return k < 27 and k % 9 in (0, 8)


def is_yaochu(k):
    return k >= 27 or k % 9 in (0, 8)


def tile_name(t):
    s = t[1]
    n = ord(t[0]) - 48
    if s == 'z':
        return HONOR_NAMES[n - 1]
    if s == 'f':
        return FLOWER_NAMES[n - 1]
    if n == 0:
        return '赤五' + SUIT_CN[s]
    return NUM_CN[n - 1] + SUIT_CN[s]


def sort_key(t):
    return (kind(t), 1 if is_red(t) else 0)


def sort_tiles(tiles):
    return sorted(tiles, key=sort_key)


def counts_of(tiles):
    c = [0] * 34
    for t in tiles:
        k = kind(t)
        if k < 34:
            c[k] += 1
    return c


def build_wall(variant, rng, red=True):
    """variant: 'jp4' | 'jp3' | 'tw4'."""
    wall = []
    for k in range(34):
        if variant == 'jp3' and 1 <= k <= 7:   # sanma: no 2m-8m
            continue
        wall += [code(k)] * 4
    if variant.startswith('jp') and red:
        suits = 'ps' if variant == 'jp3' else 'mps'
        for s in suits:
            wall.remove('5' + s)
            wall.append('0' + s)
    if variant == 'tw4':
        wall += ['%df' % i for i in range(1, 9)]
    rng.shuffle(wall)
    return wall


def dora_from_indicator(k, sanma=False):
    if k < 27:
        s, n = divmod(k, 9)
        if sanma and s == 0:
            return 8 if n == 0 else 0
        return s * 9 + (n + 1) % 9
    if k <= NORTH:
        return EAST + (k - EAST + 1) % 4
    return HAKU + (k - HAKU + 1) % 3


def new_rng(seed=None):
    return random.Random(seed)
