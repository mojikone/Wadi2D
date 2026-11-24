"""His window drawn by the branch's engine, unpatched but for the run's worker-folder paths (read in memory)."""
import sys
from pathlib import Path
import wadi2d, wadi2d.products.runner as RN
assert "w110-join" in wadi2d.__file__, wadi2d.__file__
B = chr(92)
_orig = RN.RunConfig.model_validate_json
def _fixed(text, *a, **k):
    for sep in (B * 2, "/"):
        text = text.replace(".claude" + sep + "worktrees" + sep + "agent-a357ccab85f712ea9" + sep, "")
    return _orig(text, *a, **k)
RN.RunConfig.model_validate_json = _fixed
run = Path("D:/Mojtaba/Renardet/Wadi2D/W106 Block 2 from the dock, gaps fixed/runs/2D")
sys.exit(RN.export_window(run, (432280.0, 2715270.0, 432960.0, 2716040.0), 2.0, Path(sys.argv[1]), None, echo=False))
