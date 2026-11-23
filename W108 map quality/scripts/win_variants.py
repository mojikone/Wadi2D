import sys, time
from pathlib import Path
from wadi2d.config.schema import RunConfig
from wadi2d.run import prepare_grid
from wadi2d.products.runner import make_products, Progress, Watch, STAGES_RECORD
RUN = Path(r"W106 Block 2 from the dock, gaps fixed\runs\2D")
OUT = Path(r"C:\Users\mojtaba\AppData\Local\Temp\claude\0411bb1eda7ca588\563cf3f8-070b-42eb-82ea-489205b14695\scratchpad\win")
BOX = (430400.0, 2735600.0, 431200.0, 2736400.0)
VARIANTS = {
    "base": {},
    "corners": {"surface": "corners"},
    "slack_big": {"volume_slack": 100.0, "volume_slack_m": 10.0},
    "floor_001": {"depth_floor": 0.01, "hazard_depth_floor": 0.01},
    "cell_fill": {"surface": "cell_fill"},
}
names = sys.argv[1:] or list(VARIANTS)
txt = (RUN / "config.resolved.json").read_text(encoding="utf-8")
BS = chr(92)
for old in (BS*2 + ".claude" + BS*2 + "worktrees" + BS*2 + "agent-a357ccab85f712ea9", BS + ".claude" + BS + "worktrees" + BS + "agent-a357ccab85f712ea9", "/.claude/worktrees/agent-a357ccab85f712ea9"):
    txt = txt.replace(old, "")
print("left", txt.count("agent-a357"))
base = RunConfig.model_validate_json(txt)
for name in names:
    t0 = time.time()
    target = OUT / name; target.mkdir(parents=True, exist_ok=True)
    upd = {"enabled": True, "pixel_m": 2.0, "overviews": False, **VARIANTS[name]}
    px = type(base.outputs.pixels).model_validate(base.outputs.pixels.model_copy(update=upd).model_dump())
    cfg = base.model_copy(update={"outputs": base.outputs.model_copy(update={"pixels": px})})
    cache = Path(cfg.grid.cache_dir) if cfg.grid.cache_dir else RUN / "cache"
    with Progress(target / "log.jsonl", echo=False) as progress:
        if 'tables' not in globals():
            tables, crs = prepare_grid(cfg, cache, progress)
            print('grid', round(time.time() - t0, 1), flush=True)
        make_products(cfg, tables, crs, RUN, Watch(progress.emit, lambda: False, STAGES_RECORD), "auto", None, BOX, target)
    print(name, round(time.time() - t0, 1), "s", flush=True)
