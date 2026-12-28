"""The Mac's reports go to the app without waiting for Render, which publishes only between its own long chunks."""
import os, sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "scripts")); os.chdir(R)
for l in open(os.path.expanduser("~/.emperor-private/pipeline.env")):
    if "=" in l:
        k, v = l.strip().split("=", 1); os.environ.setdefault(k, v)
import worker as W
W.ROOT = R
real = W.run
# the tables are Render's work; a failed build publishes nothing
W.run = lambda cmd, **kw: None if "load_supabase" in cmd[1] else real(cmd, **{**kw, "check": True})
W.refresh(); W.merge_extras(); W.publish()
