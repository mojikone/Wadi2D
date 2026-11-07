"""Jobs without a breakline build the tables `main` built before W36, to the last bit.

Every existing terrain kind on one valley, and a shaped crest on a mesh: each table array is hashed and held to the hash
`main` at 94ba97e gave on this PC (`W36 breakline faces/old_jobs_base.json`, where the whole runs are fingerprinted too,
750 items of 750 identical). A hash, not a tolerance: a change of the last bit is a change. Another CPU may round the
builder's cube roots differently; then this test says so, and the fingerprint script decides.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pytest

from tests.engine.conftest import X0, Y0, job, write_dem
from tests.engine.test_run import valley
from wadi2d.run import prepare_grid

MAIN = {
    "every_kind": {
        "zmin": "fc903821ba6c9007", "zbar": "0bc5029fdd6aa491", "hc": "5e9817d5ff91d748", "dtab": "ea6deb4c49debc88",
        "flx": "18fecff38528f67c", "frx": "e908a8598166fd93", "glx": "6d54595588ff89ec", "grx": "65028693f7b0ac80",
        "efx": "db2e9bc05ed57d36", "cwx": "863c3e3a2620ec69", "ftabx": "d7cffb43e5ad599a", "fly": "9a1c04fc702387be",
        "fry": "85631864b739f34b", "gly": "dbd61bfac2984a03", "gry": "8c8ee4f54486fa32", "efy": "db2e9bc05ed57d36",
        "cwy": "283551165156fa4b", "ftaby": "a2372b60f356e964",
    },
    "mesh_embankment": {
        "zmin": "ce8fc4040690b599", "zbar": "cccc6ba455437e43", "hc": "e533ee326b37206c", "dtab": "526f7cad4c2170a9",
        "flx": "0ffc4f25497e163d", "frx": "9ef95e0814d6749a", "glx": "a5ba965b49245121", "grx": "e37e41d1d57fdb7a",
        "efx": "17b41cb606aba679", "cwx": "e0245b709a77cad7", "ftabx": "d859735122679d79", "fly": "c792a09deaf08b05",
        "fry": "7837df38c2135be1", "gly": "e8695ca69535632d", "gry": "22453aebb46d3e6f", "efy": "80cfee8d81e71b33",
        "cwy": "7dbc53fb2096c651", "ftaby": "e8c0311b15dac005",
    },
}  # fmt: skip


def hashes(tables) -> dict[str, str]:
    return {
        name: hashlib.sha256(np.ascontiguousarray(getattr(tables, name)).tobytes()).hexdigest()[:16]
        for name in MAIN["every_kind"]
    }


def every_kind(dem):
    """Every terrain kind but the breakline on the valley of test_run, falling east 2 %, banks 5 %."""
    mid = Y0 - 192.0
    objects = [
        {"kind": "crest_line", "name": "Dam", "coordinates": [(X0 + 300.0, Y0 - 60.0), (X0 + 300.0, Y0 - 324.0)],
         "z_constant": 196.0},
        {"kind": "spillway", "coordinates": [(X0 + 300.0, mid + 12.0), (X0 + 300.0, mid - 12.0)], "z_constant": 195.0,
         "coefficient": 2.1},
        {"kind": "wall", "coordinates": [(X0 + 100.0, Y0 - 40.0), (X0 + 160.0, Y0 - 120.0)]},
        {"kind": "burn_line", "coordinates": [(X0 + 20.0, mid), (X0 + 250.0, mid)], "depth": 0.5},
        {"kind": "embankment", "coordinates": [(X0 + 380.0, Y0 - 100.0), (X0 + 460.0, Y0 - 160.0)],
         "z": [195.5, 193.0], "section": {"width": 4.0}},
        {"kind": "channel", "coordinates": [(X0 + 330.0, mid), (X0 + 500.0, mid)], "z": [192.4, 189.0],
         "section": {"width": 6.0}},
        {"kind": "channel_dyke", "coordinates": [(X0 + 40.0, Y0 - 300.0), (X0 + 240.0, Y0 - 300.0)],
         "z": [204.1, 200.1], "section": {"width": 6.0, "water_depth": 1.0, "freeboard": 0.5}},
    ]  # fmt: skip
    return job(dem, 64, 48, 8.0, terrain={"manning": 0.04, "objects": objects})


def test_every_existing_kind_builds_the_tables_of_main(tmp_path):
    dem = write_dem(tmp_path / "valley.tif", valley(256, 192, 2.0), 2.0)
    tables = prepare_grid(every_kind(dem), tmp_path / "cache")[0]
    assert hashes(tables) == MAIN["every_kind"]


def test_a_shaped_crest_on_a_mesh_builds_the_tables_of_main(tmp_path):
    pytest.importorskip("whitebox")
    from tests.engine.test_mesh_earthworks import _dem, _embankment, _weir_job

    tables = prepare_grid(
        _weir_job(_dem(tmp_path), 101.0, True, [_embankment()], "cpu", 300.0), tmp_path / "c"
    )[0]
    assert hashes(tables) == MAIN["mesh_embankment"]
