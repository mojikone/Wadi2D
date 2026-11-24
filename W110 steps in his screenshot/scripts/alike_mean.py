"""W110 test: the 'alike' join test on mean depths, squares and aligned cells; frames and peaks as the record draws them."""
import inspect, sys, textwrap
from pathlib import Path
import wadi2d.products.runner as RN
from wadi2d.products import pixels as P, strip_pixels as SP, surface as SU

B = chr(92)
_orig = RN.RunConfig.model_validate_json
def _fixed(text, *a, **k):
    for sep in (B * 2, "/"):
        text = text.replace(".claude" + sep + "worktrees" + sep + "agent-a357ccab85f712ea9" + sep, "")
    return _orig(text, *a, **k)
RN.RunConfig.model_validate_json = _fixed

# aligned cells: the test on h
owner = next(c for c in vars(SP).values() if isinstance(c, type) and "_add_continuous" in vars(c))
src = textwrap.dedent(inspect.getsource(owner._add_continuous))
old = "alike = xp.minimum(d[L], d[Rs]) >= rule.link_ratio * xp.maximum(d[L], d[Rs])"
assert old in src
src = src.replace(old, "alike = xp.minimum(h[L], h[Rs]) >= rule.link_ratio * xp.maximum(h[L], h[Rs])")
ns = dict(vars(SP)); exec(src, ns); owner._add_continuous = ns["_add_continuous"]

# squares: face_joins given the mean depth
sq = next(c for c in vars(P).values() if isinstance(c, type) and "_joins" in vars(c) and "_add_continuous" in vars(c))
orig_add = sq._add_continuous
def add(self, d, h, s, moment, level, given):
    self._w110_h = h
    return orig_add(self, d, h, s, moment, level, given)
sq._add_continuous = add
src = textwrap.dedent(inspect.getsource(sq._joins)).replace("face_joins(near, level, d, wet", "face_joins(near, level, self.xp.asarray(self._w110_h), wet")
assert src.count("self._w110_h") == 2
ns = dict(vars(P)); exec(src, ns); sq._joins = ns["_joins"]

out = Path(sys.argv[1])
run = Path("W106 Block 2 from the dock, gaps fixed/runs/2D")
sys.exit(RN.export_window(run, (432280.0, 2715270.0, 432960.0, 2716040.0), 2.0, out, None, echo=False))
