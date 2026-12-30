"""The recount of Level odds' "first" (gexsys/quant/odds.py first_hit) for tools/verify_quant.py: its own arithmetic, a walk on a grid."""
import math

TOL_FIRST = 5e-4               # of a chance: the grid's own error, fixed 29 Dec 2026 before the first run


def my_first(S, L, U, s, least=1500):
    """(lower first, upper first, neither) by a walk on a grid from one level to the other, no series: each step stays or goes one
    node up or down with the mean and the variance of the price's log, and the weight that arrives at either end stops there."""
    w = math.log(U / L)
    n = max(60, math.ceil(math.sqrt(least / 3) * w / s))
    n = min(n, 4000)
    # the start next to a node: both levels are nodes, and it is the one price that has to be rounded to one
    n = min(range(n, n + 200), key=lambda k: abs(math.log(S / L) / w * k - round(math.log(S / L) / w * k)))
    dx, at = w / n, round(math.log(S / L) / w * n)
    steps = math.ceil(3 * (s / dx) ** 2)
    var, mean = (s / dx) ** 2 / steps, -s * s / 2 / dx / steps
    go_up, go_dn = (var + mean * mean + mean) / 2, (var + mean * mean - mean) / 2
    stay, low, high = 1 - go_up - go_dn, 0.0, 0.0
    now = [0.0] * (n + 1)
    now[at] = 1.0
    a = b = at                                                   # the nodes that hold any weight
    for _ in range(steps):
        a, b, new = max(a - 1, 0), min(b + 1, n), [0.0] * (n + 1)
        for i in range(a, b + 1):
            new[i] = stay * now[i] + (go_up * now[i - 1] if i else 0.0) + (go_dn * now[i + 1] if i < n else 0.0)
        low, high = low + new[0], high + new[n]
        new[0] = new[n] = 0.0
        now = new
    return low, high, sum(now)


def recount(check, label, card, ref, prices, s) -> None:
    """The card's three chances against the walk's, each within TOL_FIRST (1 added: check's tolerance is a share of the number)."""
    for name, mine in zip(("lower", "upper", "neither"), my_first(ref, prices[card["lower"]], prices[card["upper"]], s)):
        check(f"{label} {name} first", 1 + mine, 1 + card["p_" + name], TOL_FIRST)
