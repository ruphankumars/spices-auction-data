"""Buyer names from the Spices Board's own trader lists (Ruphan, 16 Dec 2026: "the trader
name alone only come from the database of official excel of spices board").

    names, codes, states = official(printed_names, root)

official_traders.json holds every small-cardamom dealer and green-cardamom (whole, powder,
seed) exporter the Board lists: trade code, trade name (and any older name of that code)
and state. Each printed buyer name is matched to one of them:

* the same name once spacing, punctuation, M/S, PVT/LTD/CO/COMPANY/THE/AND are set aside;
* otherwise a near spelling (ratio >= 0.86) whose own firm word (the name without words
  like SPICES, TRADERS, EXPORTS) is near too, or a cut-off name (8+ letters) that starts it;
* otherwise, through the clustered firm the spelling belongs to (root), that firm's match.

Names shorter than 6 letters must match exactly. What matches nothing is "Not in Spices
Board list" (code ""), so every buyer shown is a name from the Board's lists.
"""
import collections as C, difflib, json, os, re

NOT_LISTED = 'Not in Spices Board list'
DROP = {'PRIVATE', 'PVT', 'LIMITED', 'LTD', 'CO', 'COMPANY', 'COMPNAY', 'THE', 'AND', 'LLP', 'OPC', 'INDIA'}
GENW = {'SPICES', 'SPICE', 'TRADERS', 'TRADER', 'TRADING', 'EXPORTS', 'EXPORT', 'EXPORTERS', 'EXPORTERSS', 'AGENCIES',
        'AGENCY', 'ENTERPRISES', 'ENTERPRISE', 'INTERNATIONAL', 'CARDAMOM', 'CARDAMOMS', 'IMPEX', 'EXIM', 'SRI', 'SREE',
        'SHREE', 'SHRI', 'STORES', 'STORE', 'MARKETING', 'GLOBAL', 'FOODS', 'FOOD', 'PRODUCTS', 'GROUP', 'GROUPS', 'HOUSE',
        'POINT', 'WORLD', 'INDUSTRIES', 'CORPORATION', 'ASSOCIATES', 'SONS', 'BROTHERS', 'OVERSEAS', 'IMPORTS', 'HILL',
        'PRODUCE', 'DEALER', 'PROCESSING', 'PLANTATIONS', 'TRADE', 'TRADES', 'VENTURES'}
SKIP = {'TESTING', 'SOLE', 'SOLE PQMS', 'THE EDUCATIONIST'}   # test entries in the Board's list


def _words(n):
    n = re.sub(r'^\s*M\s*/\s*S\.?\s+', '', n.upper()).replace('&', ' AND ')
    n = re.sub(r'-\s*KL\b.*$', '', n)
    n = re.sub(r'\(.*?\)', ' ', n)
    return [w for w in re.sub(r'[^A-Z0-9 ]', ' ', n).split() if w not in DROP]


def key(n):
    return ''.join(_words(n))


def core(n):
    return ''.join(w for w in _words(n) if w not in GENW)


def load(path=None):
    path = path or os.path.join(os.path.dirname(__file__), 'official_traders.json')
    return [o for o in json.load(open(path)) if o['name'].upper() not in SKIP]


class Matcher:
    def __init__(self, traders):
        self.ok, self.okcore = {}, {}
        for o in traders:
            for nm in o.get('names') or [o['name']]:
                k = key(nm)
                if o not in self.ok.setdefault(k, []):
                    self.ok[k].append(o)
                self.okcore[k] = core(nm)
        self.idx = C.defaultdict(set)
        for k in self.ok:
            for i in range(max(1, len(k) - 2)):
                self.idx[k[i:i + 3]].add(k)
        self.memo = {}

    def _coreok(self, n, k):
        a, b = core(n), self.okcore[k]
        if not a or not b:
            return False
        if min(len(a), len(b)) <= 3:
            return a == b
        if len(a) >= 6 and b.startswith(a):
            return True
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75

    def best(self, n):
        x = key(n)
        if x in self.memo:
            return self.memo[x]
        res = (None, 0.0)
        if x in self.ok:
            res = (x, 1.0)
        elif len(x) >= 6:
            cnt = C.Counter()
            for i in range(max(1, len(x) - 2)):
                for k in self.idx.get(x[i:i + 3], ()):
                    cnt[k] += 1
            for k, _ in cnt.most_common(80):
                if not self._coreok(n, k):
                    continue
                r = difflib.SequenceMatcher(None, x, k).ratio()
                if len(x) >= 8 and k.startswith(x):
                    r = max(r, 0.9)
                if r > res[1]:
                    res = (k, r)
        self.memo[x] = res
        return res

    def pick(self, k):
        L = self.ok[k]   # one name, several codes: the dealer first, then Kerala / Tamil Nadu
        return sorted(L, key=lambda o: ('Dealer' not in o.get('kinds', ''), o['state'] not in ('Kerala', 'Tamil Nadu')))[0]


def official(names, root=None, traders=None):
    """names: printed names (index 0 is the empty name); root: index -> cluster root index.
    Returns for each index the official name, its trade code and its state."""
    m = Matcher(traders or load())
    out_n, out_c, out_s = [], [], []
    for i, n in enumerate(names):
        if not i or not n:
            out_n.append(n); out_c.append(''); out_s.append(''); continue
        k, r = m.best(n)
        if r < 0.86 and root is not None and root.get(i, i) != i:
            fk, fr = m.best(names[root[i]])
            if fr >= 0.86 and (r < 0.6 or k == fk):
                k, r = fk, fr
        if k and r >= 0.86:
            o = m.pick(k)
            out_n.append(o['name']); out_c.append(o['code']); out_s.append(o['state'])
        else:
            out_n.append(NOT_LISTED); out_c.append(''); out_s.append('')
    return out_n, out_c, out_s
