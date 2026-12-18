"""Build the Auction Terminal snapshot the Emperor Cardamom app reads.

    python3 terminal.py <dir1,dir2,...> <out.json> [reports_listed]

Each dir holds lots.csv and auctions.csv from export.py. Every lot is tagged:
house code, price band (bottom / middle / top third by rate inside its own
auction), slot (opening / middle / closing third of lots in sale order), and
premium (rate minus its auction's kg-weighted average).
"""
import csv, os, re, sys, json, datetime as D, collections as C

HOUSES = [('CPMCS', r'cardamom\s*planters.?\s*marketing|cpmcs'), ('CNS', r'climate\s*natural'), ('SSP', r'sugandhagiri'),
          ('SICOAP', r'south\s*indian\s*cardamom\s*online|sicoa'), ('KCPMC', r'kerala\s*cardamom'), ('GHCM', r'green\s*house'),
          ('SIGCL', r'south\s*indian\s*green|sigc'), ('CPA', r'cardamom\s*planters.?\s*assoc'), ('RNS', r'\brns\b'),
          ('IMCPC', r'idukki\s*mahila|imcp'), ('SIFEX', r'speciali?ty\s*indian'), ('CG', r'cardamom\s*growers'),
          ('ITCPC', r'traditional|itcpc'), ('HEADER', r'header'), ('MAS', r'\bmas\b'), ('SMTC', r'spice\s*more')]
GENERIC = {'', 'PRIVATE LIMITED', 'LIMITED', 'CARDAMOM', 'TRADERS', 'SPICES', 'Not in Spices Board list'}  # the last: a buyer not in the Board's lists counts as unread


def _mean(a):
    return round(sum(a) / len(a)) if a else 0


def lots_json(rows, aucs, by, path, listed=None, cap=40000):
    """Every lot with its tags, for the cross-filter terminal page (newest auctions first, up to `cap` lots)."""
    keep, n = [], 0
    for a in sorted(aucs, key=lambda a: a['date'], reverse=True):
        k = len(by.get(a['auction_id'], []))
        if k and n + k <= cap:
            keep.append(a); n += k
    H, B, S, bi, si = [], ['(name not read)'], ['(name not read)'], {}, {}
    DT = sorted({a['date'] for a in keep})
    A, L = [], []
    for a in keep:
        if a['code'] not in H:
            H.append(a['code'])
        ai = len(A); A.append([H.index(a['code']), DT.index(a['date']), a['auction_id'], a['branch']])
        for x in by[a['auction_id']]:
            b, s_ = x['buyer'], x['seller']
            if b in GENERIC: bx = 0
            else: bx = bi.setdefault(b, len(B)); B.append(b) if bx == len(B) else None
            if s_ in GENERIC: sx = 0
            else: sx = si.setdefault(s_, len(S)); S.append(s_) if sx == len(S) else None
            L.append([ai, bx, sx, round(x['q'], 1), round(x['r']), round(x['prem']), 'LMH'.index(x['band']), 'OMC'.index(x['pos']), x['dec'], x['ln']])
    json.dump(dict(H=H, B=B, S=S, DT=DT, A=A, L=L, status=_status(len(aucs), listed, aucs)), open(path, 'w'), separators=(',', ':'))


GST = '2017-07-01'
OFFICIAL = {}   # official buyer name -> (trade code, state), filled in main()


def lots_years(rows, aucs, by, d, listed, dq):
    """Every cleaned lot for the one Auction Terminal (11 Dec 2026), a file a year:

    lots/meta.json  H houses, B buyers, S sellers, DT dates, Y {year: lots}, dq, status
    lots/<year>.json  A [[house, date, lots]...] in date order, then per lot, in each
                      auction's sale order, five columns: b buyer, s seller,
                      q kg x 10, r rate, n lot number.
    The page works out the rest (weekday, premium, band, slot, size).
    """
    os.makedirs(d, exist_ok=True)
    H, B, S, bi, si, hi = [], ['(name not read / not in Spices Board list)'], ['(name not read)'], {}, {}, {}
    def ix(name, lst, idx):
        if name in GENERIC:
            return 0
        if name not in idx:
            idx[name] = len(lst); lst.append(name)
        return idx[name]
    DT = sorted({a['date'] for a in aucs})
    di = {x: i for i, x in enumerate(DT)}
    years = C.defaultdict(lambda: dict(A=[], b=[], s=[], q=[], r=[], n=[]))
    for a in sorted(aucs, key=lambda a: (a['date'], a['auction_id'])):
        L = by.get(a['auction_id'], [])
        if not L:
            continue
        if a['code'] not in hi:
            hi[a['code']] = len(H); H.append(a['code'])
        y = years[a['date'][:4]]
        y['A'].append([hi[a['code']], di[a['date']], len(L)])
        for x in L:
            y['b'].append(ix(x['buyer'], B, bi)); y['s'].append(ix(x['seller'], S, si))
            y['q'].append(round(x['q'] * 10)); y['r'].append(round(x['r'])); y['n'].append(x['ln'])
    for k, y in years.items():
        json.dump(y, open(os.path.join(d, f'{k}.json'), 'w'), separators=(',', ':'))
    BC = [OFFICIAL.get(b, ('', ''))[0] for b in B]
    gst = buyer_gstins()
    meta = dict(H=H, B=B, BC=BC, BS=[OFFICIAL.get(b, ('', ''))[1] for b in B], BG=[gst.get(str(c).upper(), '') for c in BC], S=S, DT=DT, Y={k: len(y['q']) for k, y in sorted(years.items())}, dq=dq,
                status=_status(len(aucs), listed, aucs), built=D.datetime.now(D.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    json.dump(meta, open(os.path.join(d, 'meta.json'), 'w'), separators=(',', ':'))


def buyer_gstins():
    """Trade code -> GSTIN: read off the reports' Buyers Statement pages (data/batches/*/buyer_gst.json,
    most-read wins), else the list read once from the reports already done (extract/buyer_gstin.json)."""
    import glob
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from buyer_gst import votes
        seed = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'buyer_gstin.json')))
    except Exception:
        votes, seed = None, {}
    out = {k.upper(): v for k, v in seed.items()}
    if votes:
        for c, (g, n) in votes(glob.glob('data/batches/*/buyer_gst.json')).items():
            if n >= 2 or c.upper() not in out:
                out[c.upper()] = g
    return out


def _status(n_aucs, listed, aucs):
    import glob, os
    done = failed = 0
    for m in glob.glob('data/batches/*/manifest.json'):
        k = len(json.load(open(m)))
        if os.path.exists(os.path.join(os.path.dirname(m), 'failed.json')):
            failed += k
        else:
            done += k
    if os.path.exists('data/index.json'):
        listed = len(json.load(open('data/index.json')))
    elif os.path.exists('data/index_partial.json'):
        listed = max(int(listed or 0), len(json.load(open('data/index_partial.json'))['rows']))
    exact = sum(1 for a in aucs if float(a.get('coverage_pct') or 0) >= 99.95)
    return dict(done=done or n_aucs, failed=failed, listed=int(listed) if listed else None, auctions=n_aucs, exact=exact)


def code(n):
    for c, r in HOUSES:
        if re.search(r, n, re.I):
            return c
    return re.sub(r'[^A-Z]', '', n.upper())[:6] or 'OTHER'


def mix(L, key, names):
    q = sum(x['q'] for x in L) or 1
    return [round(100 * sum(x['q'] for x in L if x[key] == n) / q) for n in names]


def real(d):
    try:
        D.date.fromisoformat(d)
        return True
    except ValueError:
        return False


def main(dirs, out, listed=None):
    rows, aucs = [], []
    if dirs == 'ALL':
        import glob, os
        dirs = ','.join(sorted(os.path.dirname(f) for f in glob.glob('data/batches/*/lots.csv')))
    for d in dirs.split(','):
        rows += list(csv.DictReader(open(f'{d}/lots.csv')))
        aucs += list(csv.DictReader(open(f'{d}/auctions.csv')))
    fixdate = {}
    for a in aucs:
        if a.get('date') and not (real(a['date']) and '2016-01-01' <= a['date'] <= D.date.today().isoformat()):
            a['date'] = ''      # a misread year (2028) or day (2017-01-47): the file name's date instead
        if not a.get('date'):  # summary date unread: take it from the report's file name (..._DD_MM_YYYY_...)
            m = re.search(r'_(\d{2})_(\d{2})_(\d{4})_', a['auction_id'] + '_')
            if m and real(f"{m[3]}-{m[2]}-{m[1]}"): a['date'] = f"{m[3]}-{m[2]}-{m[1]}"
        fixdate[a['auction_id']] = a.get('date', '')
    # After GST only (Ruphan, 16 Dec 2026: "remove before GST data completely"): auctions
    # before 1 July 2017 are left out of every file.
    aucs = [a for a in aucs if a.get('date') and a['date'] >= GST]
    for a in aucs:
        a['code'] = code(a['auctioneer'])
    rows = [r for r in rows if fixdate.get(r['auction_id'], '') >= GST]
    from clean import clean
    rows, aucs, dq = clean(rows, aucs, code)
    # one firm, many printed spellings (OCR noise, cut-off and wrapped cells): one name each
    from cluster import cluster
    for col in ('buyer', 'seller'):
        names = sorted({r[col].strip() for r in rows} - {''})
        nm = [''] + names; ix = {n: i for i, n in enumerate(nm)}
        q = C.Counter()
        for r in rows: q[ix.get(r[col].strip(), 0)] += float(r['qty_kg'])
        root = cluster(nm, q)
        if col == 'buyer':   # buyers: only names from the Spices Board's trader lists
            from official import official
            on, oc, os_ = official(nm, root)
            for i in range(1, len(nm)):
                if on[i] not in OFFICIAL: OFFICIAL[on[i]] = (oc[i], os_[i])
            root = {i: i for i in range(len(nm))}; nm = on
        for r in rows:
            i = ix.get(r[col].strip(), 0)
            if i: r[col] = nm[root[i]]
    for r in rows:
        r['date'] = fixdate[r['auction_id']]
        r['q'], r['r'], r['v'] = float(r['qty_kg']), float(r['rate_rs']), float(r['value_rs'])
        r['code'] = code(r['auctioneer'])
        r['ln'] = int(re.sub(r'\D', '', r['lot_no']) or 0)
        r['buyer'] = r['buyer'].strip()
        r['seller'] = r['seller'].strip()
    by = C.defaultdict(list)
    for r in rows:
        by[r['auction_id']].append(r)
    for L in by.values():
        L.sort(key=lambda r: r['ln'])
        n = len(L)
        rs = sorted(x['r'] for x in L)
        t1, t2 = rs[n // 3], rs[2 * n // 3]
        avg = sum(x['v'] for x in L) / sum(x['q'] for x in L)
        for i, x in enumerate(L):
            x['pos'] = ('O', 'M', 'C')[min(2, i * 3 // n)]
            x['band'] = 'L' if x['r'] < t1 else ('H' if x['r'] >= t2 else 'M')
            x['prem'] = x['r'] - avg
            x['dec'] = min(9, i * 10 // n)
    lots_json(rows, aucs, by, os.path.join(os.path.dirname(out) or '.', 'lots.json'), listed)
    lots_years(rows, aucs, by, os.path.join(os.path.dirname(out) or '.', 'lots'), listed, dq)
    summary(rows, aucs, by, listed, dq, out)
    # The overview's Before GST / After GST tabs (Ruphan, 11 Dec 2026): the same
    # summary for each side of 1 July 2017.
    for tag, keep in (('pre', lambda d: d < '2017-07-01'), ('post', lambda d: d >= '2017-07-01')):
        A = [a for a in aucs if keep(a['date'])]
        if not A:
            continue
        ids = {a['auction_id'] for a in A}
        summary([r for r in rows if r['auction_id'] in ids], A, {k: v for k, v in by.items() if k in ids}, listed, dq,
                out.replace('.json', f'_{tag}.json'))


def summary(rows, aucs, by, listed, dq, out):
    tq = sum(r['q'] for r in rows)
    tv = sum(r['v'] for r in rows)
    mavg = tv / tq

    daily = C.defaultdict(lambda: [0.0, 0.0, 0.0, 1e9])
    # A misread auction (an average of Rs 80,000/kg, or 38,000 t in a day) bent
    # the whole chart (11 Dec 2026): only auctions with a believable total and
    # average count, and only believable day highs and lows.
    ok = lambda r: 300 <= r <= 10000
    for a in aucs:
        kg, val = float(a['sold_kg'] or 0), float(a['value_rs'] or 0)
        if not (0 < kg <= 500000 and ok(val / kg)):
            continue
        s = daily[a['date']]
        s[0] += kg; s[1] += val
        hi, lo = float(a['max_rs'] or 0), float(a['min_rs'] or 0)
        if ok(hi): s[2] = max(s[2], hi)
        if ok(lo): s[3] = min(s[3], lo)

    hs = C.defaultdict(lambda: dict(kg=0, v=0, arr=0, wd=0, n=0, buy=C.Counter()))
    for a in aucs:
        h = hs[a['code']]
        h['arr'] += float(a['arrivals_kg'] or 0); h['wd'] += float(a['withdrawn_kg'] or 0); h['n'] += 1
    for r in rows:
        h = hs[r['code']]
        h['kg'] += r['q']; h['v'] += r['v']; h['buy'][r['buyer']] += r['q']
    houses = sorted([dict(code=c, kg=round(h['kg']), share=round(100 * h['kg'] / tq, 1), avg=round(h['v'] / h['kg']),
                          vs=round(h['v'] / h['kg'] - mavg), wd=round(100 * h['wd'] / h['arr'], 1) if h['arr'] else 0,
                          buyers=len(h['buy']), top3=round(100 * sum(x for _, x in h['buy'].most_common(3)) / h['kg']),
                          auctions=h['n']) for c, h in hs.items() if h['kg']], key=lambda x: -x['kg'])
    codes = [h['code'] for h in houses]

    bs = C.defaultdict(list)
    for r in rows:
        if r['buyer'] not in GENERIC:
            bs[r['buyer']].append(r)

    def buyer(name, L):
        q = sum(x['q'] for x in L); v = sum(x['v'] for x in L)
        wd = C.Counter()
        for x in L:
            wd[D.date.fromisoformat(x['date']).weekday()] += x['q']
        per = []
        for c in sorted({x['code'] for x in L}, key=lambda c: -sum(x['q'] for x in L if x['code'] == c)):
            M = [x for x in L if x['code'] == c]
            mq = sum(x['q'] for x in M)
            per.append(dict(code=c, kg=round(mq), avg=round(sum(x['v'] for x in M) / mq), band=mix(M, 'band', 'LMH'), pos=mix(M, 'pos', 'OMC')))
        return dict(name=name, kg=round(q), value=round(v), avg=round(v / q), prem=round(sum(x['prem'] * x['q'] for x in L) / q),
                    lots=len(L), share=round(100 * q / tq, 2), band=mix(L, 'band', 'LMH'), pos=mix(L, 'pos', 'OMC'),
                    wd=[round(wd.get(i, 0)) for i in range(7)], houses=per)

    top = sorted(bs, key=lambda b: -sum(x['q'] for x in bs[b]))
    buyers = [buyer(b, bs[b]) for b in top[:200]]  # every panel scrolls to its last name (11 Dec 2026)
    matrix = [[b] + [round(sum(x['q'] for x in bs[b] if x['code'] == c)) for c in codes] for b in top[:40]]

    ladder = C.Counter()
    for r in rows:
        ladder[int(r['r'] // 100) * 100] += r['q']
    curve = {c: [_mean([x["prem"] for x in rows if x["code"] == c and x["dec"] == d]) for d in range(10)] for c in codes[:6]}

    ss = C.defaultdict(list)
    for r in rows:
        if r['seller'] not in GENERIC:
            ss[r['seller']].append(r)
    sellers = []
    for s in sorted(ss, key=lambda s: -sum(x['q'] for x in ss[s]))[:100]:
        L = ss[s]; q = sum(x['q'] for x in L)
        sellers.append(dict(name=s, kg=round(q), lots=len(L), prem=round(sum(x['prem'] * x['q'] for x in L) / q),
                            high=mix(L, 'band', 'H')[0], buyers=len({x['buyer'] for x in L}), houses=len({x['code'] for x in L}),
                            top=C.Counter(x['buyer'] for x in L).most_common(1)[0][0]))
    both = sorted([dict(name=n, bought=round(sum(x['q'] for x in bs[n])), sold=round(sum(x['q'] for x in ss[n]))) for n in set(bs) & set(ss)],
                  key=lambda x: -(x['bought'] + x['sold']))[:50]
    bq = sorted((sum(x['q'] for x in L) for L in bs.values()), reverse=True)
    lead = C.Counter()
    for L in by.values():
        m = max(L, key=lambda x: x['r'])
        if m['buyer'] not in GENERIC:
            lead[m['buyer']] += 1
    odd = sorted([x for x in rows if x['prem'] > 700 or x['prem'] < -900], key=lambda x: -abs(x['prem']))
    big = max(by, key=lambda k: len(by[k])); R = by[big]

    snap = dict(
        built=D.datetime.now(D.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        status=_status(len(aucs), listed, aucs),
        dq=dq,
        kpi=dict(reports=len(aucs), lots=len(rows), kg=round(tq), value=round(tv), avg=round(mavg, 1),
                 buyers=len(bs), sellers=len(ss), houses=len(codes), first=min(a['date'] for a in aucs), last=max(a['date'] for a in aucs)),
        daily=[dict(date=k, kg=round(v[0]), avg=round(v[1] / v[0], 1), hi=v[2], lo=v[3] if v[3] < 1e9 else 0) for k, v in sorted(daily.items()) if v[0]],
        houses=houses, buyers=buyers, matrix=dict(houses=codes, rows=matrix),
        ladder=[[k, round(v)] for k, v in sorted(ladder.items())], curve=curve, sellers=sellers, both=both,
        conc=dict(top5=round(100 * sum(bq[:5]) / tq, 1), top10=round(100 * sum(bq[:10]) / tq, 1), top20=round(100 * sum(bq[:20]) / tq, 1)),
        leaders=lead.most_common(50),
        odd=dict(n=len(odd), ex=[dict(code=x['code'], date=x['date'], lot=x['lot_no'], buyer=x['buyer'], rate=round(x['r']), prem=round(x['prem'])) for x in odd[:50]]),
        replay=dict(code=R[0]['code'], date=R[0]['date'], avg=round(sum(x['v'] for x in R) / sum(x['q'] for x in R)), rates=[round(x['r']) for x in R]),
    )
    json.dump(snap, open(out, 'w'), separators=(',', ':'))
    print(out, len(json.dumps(snap)), 'bytes', len(aucs), 'reports', len(rows), 'lots')


if __name__ == '__main__':
    main(*sys.argv[1:4])
