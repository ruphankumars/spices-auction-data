"""Buyers' GSTINs from the "Buyers Statement" page of each auction report (19 Dec 2026).

Most reports carry a Buyers Statement: invoice, trader name, address, kilos,
amount, GST No and SBL No (the Spices Board licence, CS/<trade code>/...). The
lot pages also print GSTINs, but those are the SELLERS', so only statement pages
are read. Each GSTIN must pass its check digit; OCR confusions (O/0, S/5, I/1,
B/8, Z/2 ...) are tried by position before giving up.

    python extract/buyer_gst.py <ocr dir> <batch dir>   -> <batch dir>/buyer_gst.json
        <ocr dir>: one folder per report with p-N.txt pages (outs/base)
    votes(paths) -> {trade code: (gstin, reports seen)}
"""
import glob, itertools, json, os, re, sys, collections

CH = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
STATES = {'01','02','03','04','05','06','07','08','09','10','11','12','13','14','15','16','17','18','19','20','21','22','23','24','26','27','29','30','32','33','34','35','36','37','38'}
KIND = 'ddLLLLLddddLXZX'
CONF = {'0': '0ODQ', 'O': '0ODQ', 'D': '0DO', 'Q': '0QO', 'U': '0U', 'C': 'C0G', '1': '1IL7J', 'I': '1IL', 'L': '1LI', 'J': 'J1',
        '|': '1I', ']': '1J', ')': '1J', '[': '1I', '!': '1I', '(': 'C', '2': '2Z', 'Z': '2Z', '5': '5S', 'S': '5S', '$': '5S',
        '8': '8B3', 'B': '8B', '3': '3B8', '6': '6GC', 'G': '6GC', '7': '7T1', 'T': '7T', '4': '4A', 'A': '4AR', 'R': 'RA',
        '9': '9G', 'E': 'E8F', 'F': 'FE', 'M': 'MN', 'N': 'NM', 'H': 'HM', 'V': 'VY', 'Y': 'YV', 'X': 'XK', 'W': 'WM', '€': 'E', '£': 'E'}


def check(g):
    s = 0
    for i, c in enumerate(g[:14]):
        p = CH.index(c) * (1 if i % 2 == 0 else 2)
        s += p // 36 + p % 36
    return CH[(36 - s % 36) % 36]


def _cands(tok):
    opts = []
    for k, c in zip(KIND, tok.upper()):
        o = CONF.get(c, c)
        if k == 'd': o = ''.join(x for x in o if x.isdigit())
        elif k == 'L': o = ''.join(x for x in o if x.isalpha())
        elif k == 'Z': o = 'Z' if c in 'Z2' else ''
        else: o = ''.join(x for x in o if x in CH)
        if not o:
            return []
        opts.append((c, o))
    out = []
    for combo in itertools.product(*[o for _, o in opts]):
        g = ''.join(combo)
        if g[:2] in STATES and check(g) == g[14]:
            out.append((sum(a != b for (a, _), b in zip(opts, g)), g))
            if len(out) > 40:
                break
    return sorted(out)


def gstin(line):
    """The buyer's GSTIN on a statement line (the token just before the SBL number), or None."""
    m = re.search(r'C[S$5s]\s*[/\\|]', line)
    seg = line[:m.start()] if m else line
    t = re.sub(r"[\s,.;:'\"`~_\-|}{]", '', seg)[-19:]
    best = None
    for i in range(len(t) - 15, -1, -1):
        c = _cands(t[i:i + 15])
        if c and (best is None or c[0][0] < best[0]):
            best = c[0]
    return best[1] if best and best[0] <= 3 else None


def sbl(line):
    """Trade code from the SBL number CS/<code>/<n>/<year>, as the Board's dealer list writes it."""
    m = re.search(r'C[S$5s]\s*[/\\|]\s*([A-Za-z]{0,2}\s*-?\s*[0-9OoIl]{2,5})\s*[/\\|lI1!]', line)
    if not m:
        return None
    c = m.group(1).replace(' ', '').upper()
    p, num = re.match(r'^([A-Z]*)-?(.*)$', c).groups()
    num = num.translate(str.maketrans('OIL', '011'))
    return 'DL-' + num if p in ('DL', 'D') else p + num


def statement_rows(text):
    head = text[:600].upper()
    if not ('STATEM' in head or ('STATE' in head and 'TRADER' in head) or 'SBL' in head):
        return []
    out = []
    for line in text.splitlines():
        c = sbl(line)
        if c:
            g = gstin(line)
            if g:
                out.append((c, g))
    return out


def read_dir(ocr_dir):
    """{report stem: [[code, gstin], ...]} from every report folder's statement pages."""
    res = {}
    for d in sorted(glob.glob(os.path.join(ocr_dir, '*/'))):
        rows = []
        for p in sorted(glob.glob(os.path.join(d, 'p-*.txt')), key=lambda f: int(re.findall(r'\d+', os.path.basename(f))[0])):
            try:
                rows += statement_rows(open(p, errors='replace').read())
            except Exception:
                pass
        if rows:
            res[os.path.basename(os.path.normpath(d))] = sorted(set(rows))
    return res


def votes(paths):
    """Trade code -> (GSTIN read most often, in how many reports). A GSTIN whose PAN part
    differs from the winner's is a misread; ties go to the one seen first."""
    v = collections.defaultdict(collections.Counter)
    for p in paths:
        try:
            for rows in json.load(open(p)).values():
                for code, g in rows:
                    v[code][g] += 1
        except Exception:
            pass
    return {c: cnt.most_common(1)[0] for c, cnt in v.items()}


if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    r = read_dir(src)
    if r:
        json.dump(r, open(os.path.join(dst, 'buyer_gst.json'), 'w'), separators=(',', ':'))
    print('buyer_gst:', sum(len(x) for x in r.values()), 'rows from', len(r), 'reports')
