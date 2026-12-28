"""The backlog on Ruphan's Mac (28 Dec 2026): 1,218 reports left, Render at 10 to 25 a day.

    venv/bin/python mac/run.py [how many]      (in a folder with scripts/ extract/ mac/ data/)

Each report: fetched (one at a time, with the usual pause), read by the Mac's own text recognition (mac/readpdf), built and
checked against its printed totals by the same extract/build_db.py. Only when the books do not close are more readings
added: two more renderings, then Tesseract and RapidOCR. A finished report goes up at once as pipeline/extra/<id>.tar.gz,
as the HELPER in scripts/worker.py does; Render merges those before it plans, so nothing is read twice.
"""
import collections, concurrent.futures as cf, glob, json, os, queue, shutil, subprocess, sys, threading, time
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "scripts"))
for l in open(os.path.expanduser("~/.emperor-private/pipeline.env")):
    if "=" in l:
        k, v = l.strip().split("=", 1); os.environ.setdefault(k, v)
import worker as W
from fetch_batch import get
W.ROOT = R
PY, TMP, LOG = sys.executable, Path("/tmp/audrun"), R / "done.jsonl"
WORKERS = int(os.environ.get("JOBS", "2"))
MAXN = int(sys.argv[1]) if len(sys.argv) > 1 else 10 ** 6
AGAIN = bool(os.environ.get("AGAIN"))
QUICK = os.environ.get("QUICK") == "1"   # first round: the Mac's reader alone; what stays open waits in open/ for the second
ORDER = os.environ.get("ORDER", "oldest")
lock = threading.Lock()


def pending():
    idx = json.loads((R / "data/index.json").read_text())
    done = set()
    for m in glob.glob(str(R / "data/batches/*/manifest.json")):
        b = Path(m).parent; ents = json.load(open(m))
        if (b / "reader_v2").exists():
            done |= {e["href"] for e in ents}; continue
        a = (b / "auctions.csv").read_text(errors="ignore") if (b / "auctions.csv").exists() else ""
        done |= {e["href"] for e in ents if Path(e.get("file", "")).stem and Path(e["file"]).stem in a}
    for f in glob.glob(str(R / "data/batches/*/failed.json")) + glob.glob(str(R / "data/batches/*/unfetched.json")):
        done |= {e["href"] for e in json.load(open(f))}
    held = {int(x.name) for x in (R / "open").glob("[0-9]*")} if QUICK else set()
    t = [e for e in idx if e["href"] not in done and e["n"] not in held]
    return t[::-1] if ORDER == "oldest" else t


def sh(cmd, cwd, t=900):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=t).stdout
    except subprocess.TimeoutExpired:
        return ""


def build(d, passes):
    """Returns (score, closed): how much of the sold kilos is found, whether every auction's books close."""
    db = d / "c.db"; db.unlink(missing_ok=True)
    sh([PY, "extract/build_db.py", ",".join(str(d / "v" / p) for p in passes), "work/manifest.json", "AUTO", "c.db"], d)
    rec = sh([PY, "extract/recon.py", "c.db"], d) if db.exists() else ""
    ls = [x for x in rec.splitlines() if "lots=" in x]
    return rec, bool(ls) and all(" closed" in x for x in ls)


def others(d, pdf):
    """Tesseract and RapidOCR on the upright pages: independent mistakes for the decoder."""
    sh([str(R / "mac/readpdf"), str(pdf), str(d / "v"), "png"], d)
    pngs = sorted((d / "v/png" / pdf.stem).glob("*.png"))
    if not pngs:
        return []
    out = d / "v/t" / pdf.stem; out.mkdir(parents=True, exist_ok=True)

    def tess(p):
        c = d / f"{p.stem}.clean.png"
        sh([PY, "scripts/preprocess.py", str(p), str(c)], d)
        subprocess.run(["tesseract", str(c), str(out / p.stem), "--psm", "6", "-c", "preserve_interword_spaces=1"], capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, timeout=300)
        c.unlink(missing_ok=True)
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(tess, pngs))
    sh([PY, "scripts/rapid_ocr.py", str(d / "v/r")] + [str(p) for p in pngs], d, 1800)
    shutil.rmtree(d / "v/png", ignore_errors=True)
    return ["t", "r"]


def one(e, d, pdf):
    t0 = time.time()
    got = [x.name for x in sorted((d / "v").iterdir())] if (d / "v").exists() else []  # AGAIN: already read
    rec, ok = build(d, got) if got else ("", False)
    for more in () if got else ("abc", "de"):
        sh([str(R / "mac/readpdf"), str(pdf), str(d / "v")] + list(more), d)
        got += list(more)
        rec, ok = build(d, got)
        if ok:
            break
    if not ok and not QUICK and "t" not in got:
        got += others(d, pdf)
        rec, ok = build(d, got)
    bid = f"n{e['n']}-{e['n']}m"; out = R / "data/batches" / bid
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    shutil.copy(d / "work/manifest.json", out / "manifest.json")
    sh([PY, "extract/export.py", "c.db", str(out)], d)
    if (out / "lots.csv").exists():
        (out / "recon.txt").write_text(rec)
        sh([PY, "extract/buyer_gst.py", str(d / "v/a"), str(out)], d)
        (out / "reader_v2").touch()
    else:
        (out / "failed.json").write_text(json.dumps([{"href": e["href"], "why": "build failed"}]))
    if not ok and QUICK:
        shutil.rmtree(out, ignore_errors=True)
    for t in range(4 if ok or not QUICK else 0):
        try:
            W.put_extra(bid); break
        except Exception as ex:
            print("upload:", ex); time.sleep(20 * (t + 1))
    ls = [x for x in rec.splitlines() if "lots=" in x]
    with lock:
        with open(LOG, "a") as f:
            f.write(json.dumps({"n": e["n"], "date": e["date"], "house": e["auctioneer"][:30], "closed": ok, "passes": "".join(got), "sec": round(time.time() - t0), "at": time.strftime("%d %H:%M:%S"), "recon": [" ".join(x.split()[1:]) for x in ls]}) + "\n")
    # the text of one whose books stay open is kept, to try better rules on it without fetching again
    if not ok:
        k = R / "open" / str(e["n"]); shutil.rmtree(k, ignore_errors=True); k.mkdir(parents=True)
        shutil.copytree(d / "v", k / "v"); shutil.copy(d / "work/manifest.json", k / "manifest.json"); shutil.copy(pdf, k / pdf.name)
    else:
        shutil.rmtree(R / "open" / str(e["n"]), ignore_errors=True)
    shutil.rmtree(d, ignore_errors=True)


def again(q):
    """AGAIN=1: the open ones once more, from their kept text, with today's rules (and the other readers without QUICK)."""
    for k in sorted((R / "open").iterdir(), key=lambda k: int(k.name)):
        d = TMP / k.name; shutil.rmtree(d, ignore_errors=True); (d / "work/pdf").mkdir(parents=True)
        for x in ("scripts", "extract", "data"):
            (d / x).symlink_to(R / x)
        shutil.copytree(k / "v", d / "v"); shutil.copy(k / "manifest.json", d / "work/manifest.json")
        e = json.loads((k / "manifest.json").read_text())[0]; pdf = d / "work/pdf" / e["file"]
        pdf.write_bytes((k / e["file"]).read_bytes() if (k / e["file"]).exists() else get(e["url"]).content)
        q.put((e, d, pdf))
    for _ in range(WORKERS):
        q.put(None)


def fetch(todo, q):
    import hashlib, re
    for e in todo:
        d = TMP / str(e["n"]); shutil.rmtree(d, ignore_errors=True); (d / "work/pdf").mkdir(parents=True)
        for x in ("scripts", "extract", "data"):
            (d / x).symlink_to(R / x)
        code = re.sub(r"[^A-Za-z0-9]+", "_", e["href"].rsplit("/", 1)[1].rsplit(".", 1)[0]).strip("_")
        pdf = d / "work/pdf" / f"n{e['n']}_{code}.pdf"
        try:
            b = get(e["url"]).content
            if b[:1024].find(b"%PDF") < 0:
                raise RuntimeError("not a PDF")
        except Exception as ex:
            print("fetch failed", e["n"], ex, flush=True)
            with lock:
                open(R / "unfetched.txt", "a").write(f"{e['n']} {ex}\n")
            shutil.rmtree(d, ignore_errors=True); continue
        pdf.write_bytes(b)
        (d / "work/manifest.json").write_text(json.dumps([dict(e, rank=e["n"], file=pdf.name, bytes=len(b), sha256=hashlib.sha256(b).hexdigest())]))
        q.put((e, d, pdf)); time.sleep(2)
    for _ in range(WORKERS):
        q.put(None)


def main():
    try:
        W.refresh(); W.merge_extras()
    except Exception as ex:
        print("state:", ex)
    todo = [] if AGAIN else pending(); print("pending", len(todo), flush=True)
    todo = todo[:MAXN]
    last = time.time()
    q = queue.Queue(maxsize=6)

    def work():
        while True:
            x = q.get()
            if x is None:
                return
            try:
                one(*x)
            except Exception as ex:
                print("report", x[0]["n"], repr(ex), flush=True)
    ts = [threading.Thread(target=work) for _ in range(WORKERS)]
    [t.start() for t in ts]
    again(q) if AGAIN else fetch(todo, q)
    [t.join() for t in ts]
    print("finished", flush=True)


if __name__ == "__main__":
    main()
