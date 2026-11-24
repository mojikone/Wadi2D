"""Remake the maps of record of a W106 run with this engine; the run's worker-folder paths rewritten in memory only."""
import sys
from pathlib import Path
import wadi2d, wadi2d.products.runner as RN
B = chr(92)
_orig = RN.RunConfig.model_validate_json
def _fixed(text, *a, **k):
    for sep in (B * 2, "/"):
        text = text.replace(".claude" + sep + "worktrees" + sep + "agent-a357ccab85f712ea9" + sep, "")
    return _orig(text, *a, **k)
RN.RunConfig.model_validate_json = _fixed
print("engine", wadi2d.__file__, flush=True)
sys.exit(RN.remake(Path(sys.argv[1]), None, echo=False))
