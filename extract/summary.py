"""Read an auction's printed totals from OCR text, self-checked.

The summary page has its own checksum: average price = total value / quantity sold, and
arrivals = sold + withdrawn. Candidates for each figure are collected from every OCR pass by the
words on the line; the combination that satisfies the checksum (with most votes) is taken.
A report can hold several auctions (branches): each 'Advance Auction Report' page starts a new one.
"""
import glob, os, re
import unicodedata  # circled or fancy digits (①01) to plain ones, 13 Dec 2026
from collections import Counter
from itertools import product
from rows import num_tokens, variants

STRIP = "(){}[]:;*\"“”'_-—~=»«|₹/"
KEYS = {
    "sold": re.compile(r"sold", re.I),
    "value": re.compile(r"value|cost of cardamom", re.I),
    "avg": re.compile(r"aver", re.I),
    "max": re.compile(r"maxim", re.I),
    "min": re.compile(r"minim", re.I),
    "arrivals": re.compile(r"arrival|put\s+for\s+auct", re.I),
    "withdrawn": re.compile(r"withdrawn|with drawn", re.I),
    "auction_no": re.compile(r"auction\s*(no|number)", re.I),
}
FORM_D = re.compile(r"advance\s+auction\s+report|form\s*-?\s*d\b|^\W*auction\s+report\W*$", re.I | re.M)
DATE = re.compile(r"(\d{1,2})\s*[-/.]\s*(\d{1,2}|[A-Za-z]{3})\s*[-/.]\s*(20\d\d)")
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def nums(line):
    out = []
    for _, _, t in num_tokens(re.sub(r"[€£¢¥©®«»~]", " ", line)):
        v = variants(t.strip(STRIP))
        if v and re.search(r"\d[.,]\d", t):
            out.append(v[0])
    return out


def page_texts(d):
    """{page: [text per OCR pass]}"""
    pages = {}
    for dd in d.split(","):
        for f in glob.glob(f"{dd}/p-*.txt"):
            pg = int(re.findall(r"\d+", os.path.basename(f))[0])
            pages.setdefault(pg, []).append(unicodedata.normalize("NFKC", open(f, errors="ignore").read()))
    return pages


def summary_pages(pages):
    """Pages that start an auction summary (most passes see the 'Advance Auction Report' heading)."""
    starts = []
    for pg in sorted(pages):
        hits = sum(1 for t in pages[pg] if FORM_D.search(t[:600]) and re.search(r"arrival", t, re.I))
        if hits >= max(1, len(pages[pg]) // 3):
            starts.append(pg)
    return starts or [min(pages)]


def _collect(texts, cand, dates=None):
    for t in texts:
        lines = t.split("\n")
        for i, ln in enumerate(lines):
            # Form C ends with GRAND TOTAL <put for auction> <sold> <value>: a second source for all three
            if re.search(r"grand\s*total", ln, re.I):
                for variant in {ln, re.sub(r"(?<=\d)-(?=\d)", "7", ln)}:   # a '7' read as '-'
                    ns = nums(variant)
                    if len(ns) >= 3:
                        cand["arrivals"][round(ns[0], 2)] += 1; cand["sold"][round(ns[1], 2)] += 1
                        v = round(ns[-1], 2); cand["value"][v] += 1
                        sv = f"{v:.2f}"
                        if sv[0] in "72" and len(sv.split(".")[0]) >= 8:
                            cand["value"][round(float(sv[1:]), 2)] += 0.5
            for k, rx in KEYS.items():
                if not rx.search(ln):
                    continue
                ns = nums(ln) or (nums(lines[i + 1]) if i + 1 < len(lines) and k in ("max", "min") else [])
                if k == "auction_no":
                    m = re.search(r"(?:no|number)\W*(\d{1,3})\b", ln, re.I)
                    if m:
                        cand[k][int(m.group(1))] += 1
                    continue
                for x in ns:
                    cand[k][round(x, 2)] += 1
                    # a rupee sign read as a digit ("₹3,056.43" -> "73,056.43"): the figure without it is a
                    # candidate too; the average = value / sold checksum decides which is real
                    if k in ("value", "avg", "max", "min"):
                        sx = f"{x:.2f}"
                        if sx[0] in "72" and len(sx.split(".")[0]) >= 4:
                            cand[k][round(float(sx[1:]), 2)] += 0.5
                if len(ns) == 2 and k in ("sold", "value", "arrivals", "withdrawn"):  # two state columns
                    cand[k][round(ns[0] + ns[1], 2)] += 1
            m = DATE.search(ln)
            if dates is not None and m and re.search(r"date", ln, re.I):
                mo = MON.get(m.group(2).lower()[:3]) if not m.group(2).isdigit() else int(m.group(2))
                if mo and 1 <= mo <= 12 and 1 <= int(m.group(1)) <= 31:
                    dates[f"{m.group(3)}-{mo:02d}-{int(m.group(1)):02d}"] += 1


def read_summary(texts, body=()):
    """texts: OCR passes of the summary page(s); body: the other pages (they repeat the average price).
    Returns dict with 'check': 'exact' | 'truncated' | 'unchecked', or None."""
    cand = {k: Counter() for k in KEYS}
    dates = Counter()
    _collect(texts, cand, dates)
    extra = {k: Counter() for k in KEYS}
    _collect(body, extra)
    grid = lambda x: abs(x * 10 - round(x * 10)) < 1e-6
    # the closing GRAND TOTAL sits on the last page of the body: its sold / value / arrivals count too
    for k in ("sold", "value", "arrivals"):
        for x, c in extra[k].items():
            if x not in cand[k]:
                cand[k][x] += c * 0.5
    S = [x for x in cand["sold"] if x >= 50 and grid(x)]
    # sold line unread: arrivals - withdrawn is a candidate (the average checks it)
    SF = []
    for ar in cand["arrivals"]:
        for w in list(cand["withdrawn"]) + [0.0]:
            x = round(ar - w, 2)
            if x >= 50 and grid(x) and x not in S:
                SF.append(x)
    V = [x for x in cand["value"] if x >= 1e5]
    avg_votes = cand["avg"] + extra["avg"]
    A = [x for x in avg_votes if 300 <= x <= 10000]
    def tiers_for(SS):
        tiers = {"exact": [], "truncated": []}
        for s, v, a in product(SS, V, A):
            d = v / s - a
            sc = cand["sold"][s] + cand["value"][v] + avg_votes[a]
            if abs(d) <= 0.011:
                tiers["exact"].append((s, sc, v, a))
            elif 0 < d < 1.0 and abs(a - round(a)) < 0.011:
                tiers["truncated"].append((s, sc, v, a))
        return tiers
    if not any(300 <= v / x <= 10000 for x in S for v in V):
        # the value lost its first digit or its point ("\u0432,11,23,576.30", "7511609205"): kilos x average brings it back
        for t in texts:
            for ln in t.split("\n"):
                if re.search(r"value", ln, re.I):
                    d = re.sub(r"\D", "", re.split(r"value", ln, flags=re.I)[-1])
                    for x, a in product(S, [a for a in A if a in cand["avg"]]):
                        e = "%.2f" % (x * a)
                        full = e[: len(e) - 1 - len(d)] + d if len(d) >= len(e) - 2 else ""
                        if len(full) == len(e) - 1 and abs(int(full) / 100 - x * a) <= 0.011 * x:
                            V.append(int(full) / 100); cand["value"][V[-1]] += 1
    tiers = tiers_for(S)
    if not tiers["exact"] and SF:  # sold line unread: arrivals - withdrawn, still checked by the average
        tf = tiers_for(SF)
        if tf["exact"]:
            tiers = tf
    check = next((k for k in ("exact", "truncated") if tiers[k]), None)
    if check:
        s, _, v, a = max(tiers[check])       # two state columns: the sum is also valid and is the larger one
    elif S and V and cand["avg"]:
        check = "unchecked"                  # e.g. an average printed over all lots including withdrawn ones
        s = max(S, key=lambda x: cand["sold"][x]); v = max(V, key=lambda x: cand["value"][x])
        a = cand["avg"].most_common(1)[0][0]
        if not 500 <= v / s <= 10000:       # an unchecked pairing that is not even a price is no summary
            return None
    else:
        return None
    out = dict(sold=s, value=v, avg=a, check=check, date=dates.most_common(1)[0][0] if dates else None,
               auction_no=cand["auction_no"].most_common(1)[0][0] if cand["auction_no"] else None)
    real = v / s
    mx = [x for x, _ in (cand["max"] + extra["max"]).most_common() if real <= x <= 3 * real and abs(x - round(x)) < 0.011]
    mn = [x for x, _ in (cand["min"] + extra["min"]).most_common() if real / 3 <= x <= real and abs(x - round(x)) < 0.011]
    out["max"] = mx[0] if mx else None
    out["min"] = mn[0] if mn else None
    pair = None
    for ar, cnt in cand["arrivals"].most_common():
        if ar < s - 0.05 or not grid(ar):
            continue
        w = round(ar - s, 2)
        sc = cnt + cand["withdrawn"].get(w, 0) * 2 + (1 if w == 0 else 0)
        if pair is None or sc > pair[0]:
            pair = (sc, ar, w)
    out["arrivals"], out["withdrawn"] = (pair[1], pair[2]) if pair else (None, None)
    return out


CFORM = re.compile(r"c\s*-?\s*form\s+register|register\s+for\s+the\s+auction", re.I)


def read_cform(pages):
    """Older reports (2016-2022 'C-FORM REGISTER'): no Form D summary page. The first page prints
    MAX / MIN / AVG in its corner and the last row is an unlabelled total: arrivals, sold, value.
    That total is found by the checksum value / sold = the printed average (27 Nov 2026)."""
    allp = sorted(pages)
    first = pages[allp[0]]
    if not any(CFORM.search(t) for p in allp[:2] for t in pages[p]):
        return None
    head = {k: Counter() for k in ("max", "min", "avg")}
    rx = {"max": re.compile(r"\bmax\b", re.I), "min": re.compile(r"\bmin\b", re.I), "avg": re.compile(r"\bavg\b|aver", re.I)}
    dates, auc = Counter(), Counter()
    for t in first:
        for ln in t.split("\n")[:40]:
            for k, r in rx.items():
                if r.search(ln):
                    for x in nums(ln):
                        if 300 <= x <= 10000:
                            head[k][round(x, 2)] += 1
            m = re.search(r"auction\s*(?:no\.?\s*)?(\d{1,3})\s+held\s+on\s+(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(20\d\d)", ln, re.I)
            if m:
                auc[int(m.group(1))] += 1
                dates[f"{m.group(4)}-{int(m.group(3)):02d}-{int(m.group(2)):02d}"] += 1
    if not head["avg"]:
        return None
    tot = Counter()
    for p in allp[-2:]:
        for t in pages[p]:
            for ln in t.split("\n"):
                ns = nums(ln)
                if len(ns) < 3:
                    continue
                ar, so, va = ns[0], ns[1], ns[2]
                if so < 50 or ar < so - 0.05 or va < 1e5:
                    continue
                for a in head["avg"]:
                    if abs(va / so - a) <= 0.011 or (0 < va / so - a < 1.0 and abs(a - round(a)) < 0.011):
                        tot[(round(ar, 3), round(so, 3), round(va, 2), a)] += 1
    if not tot:
        return None
    (ar, so, va, a), _ = max(tot.items(), key=lambda kv: (kv[1], head["avg"][kv[0][3]]))
    real = va / so
    mx = [x for x, _ in head["max"].most_common() if real <= x <= 3 * real]
    mn = [x for x, _ in head["min"].most_common() if real / 3 <= x <= real]
    return dict(sold=so, value=va, avg=a, check="exact" if abs(real - a) <= 0.011 else "truncated",
                date=dates.most_common(1)[0][0] if dates else None, auction_no=auc.most_common(1)[0][0] if auc else None,
                max=mx[0] if mx else None, min=mn[0] if mn else None, arrivals=ar, withdrawn=round(ar - so, 3),
                first_page=allp[0], last_page=allp[-1], branch="")


def read_total_row(pages):
    """MAS (Dec 2017 to 2019) sent some reports without the front page: 'Auction No:37 Dated:16-Dec-2017 ... Maximum:1502.00
    Minimum Price:743.00' heads the Form C and its last page ends in TOTAL kilos [sold] value commission."""
    allp = sorted(pages)
    head = "\n".join(t[:900] for t in pages[allp[0]])
    m = re.search(r"Auction No\W*(\d{1,3})\W+Dated\W*(\d{1,2})\W([A-Za-z]{3})[a-z]*\W(20\d\d)", head)
    if not m or m.group(3).lower() not in MON:
        return None
    tot = Counter()
    for t in pages[allp[-1]]:
        for ln in t.split("\n"):
            if re.match(r"\W*(CUMULATIVE PAGE )?TOTAL\b", ln):
                ns = nums(ln)
                for i in range(1, len(ns) - 1):
                    if ns[i] >= 1e5 and abs(ns[i] * 0.01 - ns[i + 1]) < 400 and 300 <= ns[i] / ns[i - 1] <= 10000:
                        tot[(round(ns[0], 2), round(ns[i - 1], 2), round(ns[i], 2))] += 1
    if not tot:
        return None
    (ar, so, va), c = tot.most_common(1)[0]
    if c < 2:
        return None
    lim = lambda w: next((float(x) for x in re.findall(w + r"[^\d\n]{0,9}(\d{3,4}\.\d\d)", head)), None)
    return dict(sold=so, value=va, avg=round(va / so, 2), check="exact", date=f"{m.group(4)}-{MON[m.group(3).lower()]:02d}-{int(m.group(2)):02d}",
                auction_no=int(m.group(1)), max=lim("Maximum"), min=lim("Minimum(?: Price)?"), arrivals=ar, withdrawn=round(ar - so, 3),
                first_page=allp[0], last_page=allp[-1], branch="")


def read_report(d):
    pages = page_texts(d)
    if not pages:
        return []
    starts = summary_pages(pages)
    allp = sorted(pages)
    res = []
    for i, pg in enumerate(starts):
        end = starts[i + 1] - 1 if i + 1 < len(starts) else allp[-1]
        nxt = pages.get(pg + 1, []) if pg + 1 <= end else []
        body = [t for p in allp if pg < p <= end for t in pages[p]]
        s = read_summary(pages[pg] + nxt, body)
        if s:
            br = Counter(m.group(1).upper() for t in pages[pg] for m in re.finditer(r"Branch\s*:\s*([A-Za-z]{4,})", t))
            s.update(first_page=pg, last_page=end, branch=br.most_common(1)[0][0] if br and len(starts) > 1 else "")
            res.append(s)
    # the summary page printed twice is one auction
    seen = set()
    res = [x for x in res if (k := (x["branch"], x["auction_no"], x["sold"], x["value"])) not in seen and not seen.add(k)]
    if len(res) == 1 and starts and len(seen) == 1:
        res[0]["first_page"], res[0]["last_page"] = allp[0], allp[-1]
    # the two branches' pages can alternate (summaries together, then each Form C): go by the branch printed on each page
    if len(res) > 1 and len({x["branch"] for x in res}) == len(res):
        own, last = {x["branch"]: set() for x in res}, res[0]["branch"]
        for p in allp:
            br = Counter(m.group(1).upper() for t in pages[p] for m in re.finditer(r"Branch\s*:\s*([A-Za-z]{4,})", t) if m.group(1).upper() in own)
            last = br.most_common(1)[0][0] if br else last
            own[last].add(p)
        for x in res:
            x["pages"] = own[x["branch"]]
    if not res:
        c = read_total_row(pages) or read_cform(pages)
        if c:
            res.append(c)
    return res


if __name__ == "__main__":
    import json, sys
    truth = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "truth_batch1.json")))
    dirs = sys.argv[1].split(",")
    ok = bad = 0
    for rid in sorted(k for k in truth if not k.startswith("_")):
        got = read_report(",".join(os.path.join(o, rid) for o in dirs))
        for i, t in enumerate(truth[rid]):
            g = got[i] if i < len(got) else {}
            diff = [k for k in ("sold", "value", "avg", "max", "min", "arrivals", "withdrawn", "date", "auction_no")
                    if g.get(k) != t.get(k) and not (isinstance(t.get(k), float) and g.get(k) is not None and abs(g[k] - t[k]) < 0.011)]
            ok += not diff; bad += bool(diff)
            print(f"{rid[:24]:24s} {'OK ' if not diff else 'DIFF'} {[(k, g.get(k), t.get(k)) for k in diff]}")
    print(ok, "match,", bad, "differ")
