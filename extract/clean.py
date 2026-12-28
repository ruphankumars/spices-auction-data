"""Clean the read lots before any figure is made (Ruphan, 11 Dec 2026: "lot of
noise in the data ... correct that").

    rows, aucs, dq = clean(rows, aucs, code)

Fixes what can be fixed, drops only what can't, and counts every change in dq
(shown in the terminal's Data quality panel):

* an auction read twice (same house, date and auction number under two report
  ids): the copy with more lots is kept;
* a lot whose rate is misread (outside Rs 200-10,000/kg, or far from its own
  auction's typical rate): the rate is taken from value / quantity when that is
  believable, otherwise the lot is dropped;
* a misread quantity (0, or over 5,000 kg in one lot): quantity = value / rate
  when believable, otherwise dropped;
* a value that is not quantity x rate: recomputed;
* the auction's totals (kilos, value, average, high, low) are always re-added
  from its lots, never taken from the report's summary line, which is often
  misread (it bent the daily index to Rs 80,000/kg).
"""
import collections as C

RMIN, RMAX, QMAX = 200.0, 10000.0, 5000.0


def _f(x):
    try:
        return float(str(x).replace(',', ''))
    except (TypeError, ValueError):
        return None


def clean(rows, aucs, code):
    dq = C.Counter()
    # 1. the same auction read twice
    by_id = C.defaultdict(list)
    for r in rows:
        by_id[r['auction_id']].append(r)
    keep = {}
    for a in aucs:
        k = (code(a['auctioneer']), a.get('date', ''), str(a.get('auction_no', '')).strip().lstrip('0'))
        if not k[1] or not k[2]:
            keep[a['auction_id']] = a
            continue
        old = keep.get(k)
        # the copy whose kilos add up to the printed total is the right one; else the one with more lots
        best = lambda x: (99.95 <= (_f(x.get('coverage_pct')) or 0) <= 100.05, len(by_id[x['auction_id']]))
        if old is None or best(a) > best(old):
            if old is not None:
                dq['auction read twice (copy left out)'] += 1
            keep[k] = a
        else:
            dq['auction read twice (copy left out)'] += 1
    aucs = list(keep.values())
    ids = {a['auction_id'] for a in aucs}
    rows = [r for r in rows if r['auction_id'] in ids]
    by_id = C.defaultdict(list)
    for r in rows:
        by_id[r['auction_id']].append(r)

    out = []
    for a in aucs:
        L = by_id.get(a['auction_id'], [])
        ok_rates = sorted(r for r in (_f(x['rate_rs']) for x in L) if r and RMIN <= r <= RMAX)
        med = ok_rates[len(ok_rates) // 2] if ok_rates else None
        lo, hi = (med * .45, med * 2.2) if med else (RMIN, RMAX)
        good = lambda r: r is not None and RMIN <= r <= RMAX and lo <= r <= hi
        for x in L:
            q, r, v = _f(x['qty_kg']), _f(x['rate_rs']), _f(x['value_rs'])
            if not good(r):
                r2 = v / q if v and q else None
                if good(r2):
                    r = round(r2 * 2) / 2
                    dq['rate fixed from value / qty'] += 1
                else:
                    dq['rate unreadable (lot left out)'] += 1
                    continue
            if not q or q <= 0 or q > QMAX:
                q2 = v / r if v and r else None
                if q2 and 0 < q2 <= QMAX:
                    q = round(q2, 1)
                    dq['quantity fixed from value / rate'] += 1
                else:
                    dq['quantity unreadable (lot left out)'] += 1
                    continue
            if not v or abs(v - q * r) > max(100, .02 * v):
                if v:
                    dq['value recomputed as qty x rate'] += 1
                v = q * r
            x['qty_kg'], x['rate_rs'], x['value_rs'] = q, r, v
            out.append(x)
    # 2. the auctions' totals from their lots
    tot = C.defaultdict(lambda: [0.0, 0.0, 0.0, 1e9, 0])
    for x in out:
        t = tot[x['auction_id']]
        t[0] += x['qty_kg']; t[1] += x['value_rs']; t[2] = max(t[2], x['rate_rs']); t[3] = min(t[3], x['rate_rs']); t[4] += 1
    final = []
    for a in aucs:
        t = tot.get(a['auction_id'])
        if not t:
            dq['auction with no readable lots (left out)'] += 1
            continue
        sold = _f(a.get('sold_kg')) or 0
        if not sold or abs(sold - t[0]) / t[0] > .05:
            dq['auction total re-added from its lots'] += 1
        a['sold_kg'], a['value_rs'], a['max_rs'], a['min_rs'] = t[0], t[1], t[2], t[3]
        a['avg_rs'] = t[1] / t[0]
        final.append(a)
    dq['lots kept'] = len(out)
    return out, final, dict(dq)
