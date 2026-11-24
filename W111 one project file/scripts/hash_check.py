"""W111: an old job keeps its hash and writes the config.resolved.json it wrote. Run with a tree first on sys.path:
python hash_check.py <tree> <out.json> <job.json>...  A job whose input files are gone is listed and skipped."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])

from wadi2d.run import job_hash, load_job  # noqa: E402

try:
    from wadi2d.io.job_paths import resolved_text  # the branch
except ImportError:
    resolved_text = None

out = {}
for path in sys.argv[3:]:
    try:
        cfg = load_job(path)
        row = {"hash": job_hash(cfg)}
    except (OSError, ValueError) as error:
        out[path] = {"skipped": type(error).__name__}
        continue
    text = resolved_text(cfg, Path(path).parent) if resolved_text else cfg.model_dump_json(indent=2)
    row["resolved_sha"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    out[path] = row
Path(sys.argv[2]).write_text(json.dumps(out, indent=1), encoding="utf-8")
print(len(out), "jobs,", sum("hash" in r for r in out.values()), "hashed")
