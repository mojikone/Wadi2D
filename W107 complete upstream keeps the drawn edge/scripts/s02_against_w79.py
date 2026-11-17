"""W107: the domains ``s01`` made from his outline against W79's hand-made Block 2 domain (``domain_no_rim``, 1,398.9 km2)
and against his outline itself: areas, what each holds of the other, the symmetric difference. Writes
``against_w79.json`` here.

    python s02_against_w79.py
"""

from __future__ import annotations

import json
from pathlib import Path

import shapely
from shapely.geometry import shape

HERE = Path(__file__).resolve().parents[1]
W79 = HERE.parent / "W79 Block 2 four ways" / "inputs" / "domain_no_rim.geojson"


def polygon(path: Path) -> shapely.Geometry:
    found = json.loads(path.read_text(encoding="utf-8"))["features"]
    return shapely.make_valid(shapely.union_all([shape(f["geometry"]) for f in found]))


def main() -> None:
    w79, his = polygon(W79), polygon(HERE / "his_test" / "outline.geojson")
    out = {"w79_km2": round(w79.area / 1e6, 2), "his_outline_km2": round(his.area / 1e6, 2),
           "his_outline_inside_w79_km2": round(his.intersection(w79).area / 1e6, 2)}  # fmt: skip
    for mode in ("complete", "trim"):
        path = HERE / "runs" / mode / "domain.geojson"
        if not path.is_file():
            continue
        d = polygon(path)
        out[mode] = {
            "domain_km2": round(d.area / 1e6, 2),
            "w79_inside_km2": round(d.intersection(w79).area / 1e6, 2),
            "w79_left_out_km2": round(w79.difference(d).area / 1e6, 2),
            "beyond_w79_km2": round(d.difference(w79).area / 1e6, 2),
            "symmetric_difference_km2": round(d.symmetric_difference(w79).area / 1e6, 2),
        }
    (HERE / "against_w79.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
