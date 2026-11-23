"""W109: a job with no lines of its own keeps its hash and its grid cache key. Run with the repo root (or the base
commit's extracted tree) first on sys.path: python hash_check.py <tree> <out.json> <job.json>...
A job whose input files are gone is listed with the reason and skipped."""

import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])

from wadi2d.run import job_hash, load_job  # noqa: E402

out = {}
for path in sys.argv[3:]:
    try:
        cfg = load_job(path)
        row = {"hash": job_hash(cfg)}
    except (OSError, ValueError) as error:
        out[path] = {"skipped": type(error).__name__}
        continue
    try:
        from wadi2d.run import _strips_key  # the new tree only

        row["strips_key"] = json.dumps(_strips_key(cfg), sort_keys=True, default=str)
    except ImportError:
        row["strips_key"] = json.dumps(cfg.strips.model_dump(), sort_keys=True, default=str)
    row["strips_enabled"] = cfg.strips.enabled
    out[path] = row
Path(sys.argv[2]).write_text(json.dumps(out, indent=1), encoding="utf-8")
print(len(out), "jobs,", sum("hash" in r for r in out.values()), "hashed")
