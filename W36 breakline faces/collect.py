"""The rule's table from results.jsonl, with W26's crest-line rows beside it; writes rule_table.md and rule.json.

usage: python collect.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
W26 = HERE.parent / "W26 suggested breaklines" / "results.jsonl"
RULE = 0.03
LABELS = {
    "none": "no lines (reference)",
    "breakline": "bank lines as breaklines, DEM ground",
    "breakline_cap": "breaklines, natural cap kept (diagnostic)",
    "breakline_z": "breaklines, layer Z as the elevation (diagnostic)",
    "breakline_ridge": "breaklines lifting only on a ridge (diagnostic)",
    "w26_crest": "bank lines as crest lines (W26, as recorded)",
}


def rows(path: Path) -> list[dict]:
    return [json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines() if s.strip()]


def main() -> None:
    mine = {(r["case"], r["dx"], r["mode"]): r for r in rows(HERE / "results.jsonl")}
    for r in rows(W26):
        if r["lines"] and r.get("shift_m", 0.0) == 0.0 and r["dx"] in (10.0, 20.0):
            mine.setdefault((r["case"], r["dx"], "w26_crest"), r)
        if not r["lines"] and r["dx"] in (10.0, 20.0):
            mine.setdefault((r["case"], r["dx"], "w26_none"), r)
    out = [
        "| Case | Cell | Run | Lines | Steps | Peak at axis, m3/s | Against no lines | Second line | Wet, km2 |"
    ]
    out.append("|---|---|---|---|---|---|---|---|---|")
    verdicts = {}
    for case in ("bidah", "faydh"):
        for dx in (10.0, 20.0):
            ref = mine.get((case, dx, "none"))
            if ref is None:
                continue
            for mode in ("none", "breakline", "w26_crest", "breakline_cap", "breakline_z", "breakline_ridge"):
                r = mine.get((case, dx, mode))
                if r is None:
                    continue
                names = list(r["peaks"])
                axis = r["peaks"]["axis"][0]
                other = names[1] if len(names) > 1 else None
                share = axis / ref["peaks"]["axis"][0] - 1.0
                second = f"{other} {r['peaks'][other][0]:,.1f}" if other else ""
                against = "" if mode == "none" else f"{100 * share:+.1f} %"
                if mode == "breakline":
                    verdicts[f"{case} {dx:g} m"] = {"share": share, "pass": abs(share) <= RULE}
                    against = f"**{against}**"
                out.append(
                    f"| {case} | {dx:g} m | {LABELS[mode]} | {r['lines']} | {r['steps']:,} | {axis:,.1f} | {against} | "
                    f"{second} | {r['wet_km2']:.3f} |"
                )
            old = mine.get((case, dx, "w26_none"))
            if old is not None:
                out.append(
                    f"| {case} | {dx:g} m | no lines (W26, as recorded) | 0 | {old['steps']:,} | "
                    f"{old['peaks']['axis'][0]:,.1f} | | | {old['wet_km2']:.3f} |"
                )
    text = "\n".join(out)
    print(text)
    print(json.dumps(verdicts, indent=1))
    (HERE / "rule_table.md").write_text(text + "\n", encoding="utf-8")
    (HERE / "rule.json").write_text(json.dumps(verdicts, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
