"""Draw a window of the W106 2D run with only the saved frames, or only the run's own peaks (W110 isolation)."""
import sys
from pathlib import Path
from wadi2d.products import pixels as P, strip_pixels as SP
from wadi2d.products.runner import export_window

variant, out = sys.argv[1], Path(sys.argv[2])
keep_moment = {"frames": True, "peak": False}[variant]

orig_strip = SP.BlockStripMaxima.add
def strip_add(self, d, h, s, moment=True):
    import numpy as np
    if moment != keep_moment:
        d, h, s = (np.zeros_like(np.asarray(a)) for a in (d, h, s))
    orig_strip(self, d, h, s, moment)
SP.BlockStripMaxima.add = strip_add

owner = next(c for c in vars(P).values() if isinstance(c, type) and "add_listed" in vars(c))
orig_sq = owner.add_listed
def sq_add(self, depth, mean_depth, speed, moment=True, offsets=None):
    import numpy as np
    if moment != keep_moment:
        depth, mean_depth, speed = (np.zeros_like(np.asarray(a)) for a in (depth, mean_depth, speed))
    orig_sq(self, depth, mean_depth, speed, moment, offsets)
owner.add_listed = sq_add

import wadi2d.products.runner as RN
B = chr(92)
_orig = RN.RunConfig.model_validate_json
def _fixed(text, *a, **k):
    for sep in (B * 2, "/"):
        text = text.replace(".claude" + sep + "worktrees" + sep + "agent-a357ccab85f712ea9" + sep, "")
    return _orig(text, *a, **k)
RN.RunConfig.model_validate_json = _fixed
run = Path("W106 Block 2 from the dock, gaps fixed/runs/2D")
sys.exit(export_window(run, (432280.0, 2715270.0, 432960.0, 2716040.0), 2.0, out, None, echo=False))
