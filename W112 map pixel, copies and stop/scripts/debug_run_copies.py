"""Debug: where the copies of the fine run part from the remake (run with pytest from the worktree root)."""

import numpy as np
import rasterio

from tests.products.test_record_copies_run import _products, ran  # noqa: F401
from wadi2d.products import overviews, step


def test_debug(ran, monkeypatch):  # noqa: F811
    seen = {}
    original = overviews.RecordCopies._work

    def work(self, row, col, tiles):
        seen[(row, col)] = {name: tile.copy() for name, tile in tiles.items()}
        return original(self, row, col, tiles)

    monkeypatch.setattr(overviews.RecordCopies, "_work", work)
    folder = _products(ran, "dbg", monkeypatch)
    with rasterio.open(folder / step.DEPTH_FILE) as src:
        held = src.read(1)
        prof = src.profile
    print("profile", {k: v for k, v in prof.items() if k not in ("crs", "transform")})
    for (row, col), tiles in sorted(seen.items()):
        raw = tiles[step.DEPTH_FILE]
        file = held[row : row + raw.shape[0], col : col + raw.shape[1]]
        mem = overviews.held_values(raw, step.float_record(step.raster_profile(held.shape, 0.5, 0, 0, None), 0.001))
        print((row, col), raw.shape, "raw==file", np.array_equal(raw, file), "mem==file", np.array_equal(mem, file),
              "max |mem-file|", float(np.abs(mem.astype(float) - file).max()))
