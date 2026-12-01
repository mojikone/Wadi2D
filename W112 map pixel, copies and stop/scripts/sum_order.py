"""Whether a block's float sum depends on the shape of the array it is cut from (a window against a strip)."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wadi2d.products.overviews import wet_blocks  # noqa: E402

rng = np.random.default_rng(0)
for shape, win in (((640, 1160), 512), ((4608, 5120), 2048), ((2048, 97640), 2048)):
    a = rng.gamma(1.2, 0.5, shape).astype(np.float32)
    a[rng.random(shape) < 0.4] = -9999.0
    wet = a != -9999.0
    for f in (2, 4, 8):
        k1, m1 = wet_blocks(a, wet, f, 0.1, 0.25)
        bad = 0
        for r0 in range(0, shape[0], win):
            for c0 in range(0, shape[1], win):
                t = a[r0 : r0 + win, c0 : c0 + win]
                k2, m2 = wet_blocks(t, t != -9999.0, f, 0.1, 0.25)
                ref = m1[r0 // f : r0 // f + k2.shape[0], c0 // f : c0 // f + k2.shape[1]]
                bad += int((ref != m2).sum())
        print(shape, win, f, "float64 means that differ:", bad)
