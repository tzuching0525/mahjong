"""Hand shape algorithms: completeness, decomposition and waits.

All functions work on a 34-length count array (see tiles.kind).
"""
from .tiles import YAOCHU


def _melds_ok(c, i=0):
    while i < 34 and c[i] == 0:
        i += 1
    if i == 34:
        return True
    if c[i] >= 3:
        c[i] -= 3
        ok = _melds_ok(c, i)
        c[i] += 3
        if ok:
            return True
    if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
        c[i] -= 1
        c[i + 1] -= 1
        c[i + 2] -= 1
        ok = _melds_ok(c, i)
        c[i] += 1
        c[i + 1] += 1
        c[i + 2] += 1
        if ok:
            return True
    return False


def is_standard(c):
    """n sets + 1 pair."""
    if sum(c) % 3 != 2:
        return False
    for p in range(34):
        if c[p] >= 2:
            c[p] -= 2
            ok = _melds_ok(c)
            c[p] += 2
            if ok:
                return True
    return False


def is_chiitoi(c):
    return sum(c) == 14 and sum(1 for x in c if x == 2) == 7


def is_kokushi(c):
    if sum(c) != 14:
        return False
    return all(c[k] >= 1 for k in YAOCHU) and sum(c[k] for k in YAOCHU) == 14


def is_complete(c, special=True):
    """special=True also accepts 七對子 / 國士無雙 (Japanese)."""
    if is_standard(c):
        return True
    return special and (is_chiitoi(c) or is_kokushi(c))


def _decomp(c, i):
    while i < 34 and c[i] == 0:
        i += 1
    if i == 34:
        yield []
        return
    if c[i] >= 3:
        c[i] -= 3
        for rest in _decomp(c, i):
            yield [('t', i)] + rest
        c[i] += 3
    if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
        c[i] -= 1
        c[i + 1] -= 1
        c[i + 2] -= 1
        for rest in _decomp(c, i):
            yield [('s', i)] + rest
        c[i] += 1
        c[i + 1] += 1
        c[i + 2] += 1


def decompose(c):
    """All (pair_kind, [('s'|'t', kind), ...]) decompositions of a standard hand."""
    out = []
    if sum(c) % 3 != 2:
        return out
    for p in range(34):
        if c[p] >= 2:
            c[p] -= 2
            for groups in _decomp(c, 0):
                out.append((p, groups))
            c[p] += 2
    return out


def waits(c, special=True, exclude_full=True):
    """Kinds that would complete a hand of 3n+1 tiles."""
    res = []
    for k in range(34):
        if exclude_full and c[k] >= 4:
            continue
        c[k] += 1
        if is_complete(c, special):
            res.append(k)
        c[k] -= 1
    return res
