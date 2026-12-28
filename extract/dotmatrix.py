"""SSP's dot-matrix prints a slashed zero that every reader takes for an 8: "137.980 137.980 938.08 129358.28" is
137.900 x 938.00 = 129350.20. A row is put right only when one choice of zeros makes kilos x price = value."""
import re
from itertools import product

NUM = re.compile(r"(?<![\d.,])\d{1,7}[.,]\d{2,3}(?!\d)")
fold = lambda t: re.sub(r"\D", "", t).replace("8", "0")


def _ways(tok, end):
    """The numbers a token can stand for: each 8 is an 8 or a 0; the last digits are known."""
    d = tok.replace(",", ".")
    a, b = d.split(".")
    if fold(b) != fold(end):
        return []
    return sorted({"".join(p) for p in product(*[("8", "0") if c == "8" else (c,) for c in a])}, key=lambda x: x != a)


def fix_row(ln):
    ms = list(NUM.finditer(ln))
    if len(ms) < 3:
        return ln
    T = [m.group().replace(",", ".") for m in ms]
    kilos = [i for i, t in enumerate(T[:3]) if len(t.split(".")[1]) == 3]
    if not kilos:
        return ln
    j = kilos[-1] + 1
    if j + 1 >= len(T) or any(len(t.split(".")[1]) != 2 for t in T[j:j + 2]):
        return ln
    qs = None
    for i in kilos:  # 137.980: whole kilos, then one digit and two zeros
        a, b = T[i].split(".")
        if fold(b[1:]) != "00":
            return ln
        s = {w + "." + x for w in _ways(a + ".00", "00") for x in (("8", "0") if b[0] == "8" else (b[0],))}
        qs = s if qs is None else qs & s or qs
    sols = set()
    for q in qs:
        for r in _ways(T[j], "00"):
            v = float(q) * float(r)
            if v > 0 and fold("%.2f" % v) == fold(T[j + 1]) and len("%.2f" % v) == len(T[j + 1]):
                sols.add((q, r))
    if len(sols) > 1 and j + 2 < len(T):  # the price with its 35% stands beside: it tells which
        sols = {(q, r) for q, r in sols if fold("%.2f" % (float(r) * 1.35))[:-1] == fold(T[j + 2])[:-1]} or sols
    if len(sols) != 1:
        return ln
    q, r = sols.pop()
    new = {**{i: q + "00" for i in kilos}, j: r + ".00", j + 1: "%.2f" % (float(q) * float(r))}
    for i in sorted(new, reverse=True):
        ln = ln[:ms[i].start()] + new[i] + ln[ms[i].end():]
    return ln


def fix_text(txt):
    ends = [m.group()[-2:] for m in NUM.finditer(txt)]
    if len(ends) < 30 or sum(e in ("08", "88", "80") for e in ends) < 0.12 * len(ends):
        return txt
    return "\n".join(fix_row(l) for l in txt.split("\n"))
