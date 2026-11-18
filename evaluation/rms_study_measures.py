"""Displacement measures for the RMS visibility study (from its saved data; no judging).

Units: each positioned x,y pair (a text placement or a cm block). Neighbours: units on
the same baseline (|dy| < BASELINE pt) less than GAP pt apart horizontally, consecutive
in x: parts of one line that the shifts move independently. For each file and level the
displacements are the study's own seeded draws (rms_study.draw, normalized on the page).

Measures per file and level:
- R: the RMS of the displacement (the study's level);
- J: sqrt(sum over neighbour pairs of |d_j - d_i|^2 / characters on the page) - the RMS
  change of the spacing between consecutive characters, a line placed as one unit
  counting as rigid (0); pages with no extractable characters use the units instead;
- K: the same per unit (sum / units).
Each answer gives six judgements (a level is accepted iff it is <= the answer); for each
measure the single threshold that classifies the most judgements is reported.

    uv run python evaluation/rms_study_measures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import perceptual  # noqa: E402
import rms_study as rs  # noqa: E402

BASELINE = 1.0  # pt
GAP = 20.0  # pt


def units(values) -> list[tuple[int, int]]:
    """(x index, y index) of each positioned pair, in walk order."""
    out = []
    for i in range(len(values) - 1):
        a, b = values[i], values[i + 1]
        if (a.operator == b.operator and perceptual._is_x(a) and not perceptual._is_x(b)
                and b.position == a.position + 1):  # fmt: skip
            out.append((i, i + 1))
    return out


def neighbour_pairs(values, us, on_page) -> list[tuple[int, int]]:
    pts = [(values[x].point, values[y].point, k) for k, (x, y) in enumerate(us)
           if on_page[x] and on_page[y]]  # fmt: skip
    pts.sort(key=lambda p: (round(p[1] / BASELINE), p[0]))
    pairs = []
    for (x0, y0, k0), (x1, y1, k1) in zip(pts, pts[1:]):
        if abs(y1 - y0) < BASELINE and 0 <= x1 - x0 < GAP:
            pairs.append((k0, k1))
    return pairs


def main() -> None:
    from ldw import signal

    s = json.loads((rs.OUT / "study.json").read_text())
    answers = json.loads((rs.OUT / "rms-answers.json").read_text())
    extra = json.loads((rs.OUT / "features-extra.json").read_text())["features_extra"]
    levels = s["levels"]
    rows = []
    for d in s["documents"]:
        pdf = rs.load(d["name"], d["source"] == "wild")
        values = signal.signal_values(pdf)
        pages = perceptual.page_of(pdf)
        on = np.array([p == d["page"] for p in pages])
        z = rs.draw(len(values), d["seed"])
        z /= np.sqrt(np.mean(z[on] ** 2))
        us = units(values)
        pairs = neighbour_pairs(values, us, on)
        dz = [(z[us[b][0]] - z[us[a][0]]) ** 2 + (z[us[b][1]] - z[us[a][1]]) ** 2
              for a, b in pairs]  # fmt: skip
        n_units = sum(1 for x, y in us if on[x] and on[y])
        chars = extra[d["id"]]["chars"] or n_units
        row = {"id": d["id"], "name": d["family"] or d["name"], "answer": answers.get(d["id"]),
               "units": n_units, "pairs": len(pairs), "chars": chars,
               "J1": float(np.sqrt(sum(dz) / chars)),  # J at 1 pt RMS
               "K1": float(np.sqrt(sum(dz) / max(n_units, 1)))}  # fmt: skip
        rows.append(row)
    (rs.OUT / "measures.json").write_text(json.dumps(rows, indent=1))
    judged = [r for r in rows if r["answer"]]
    print(
        f"{'id':4} {'file':18} {'ans':>5} {'units':>6} {'pairs':>6} {'J at 1':>7} {'K at 1':>7}"
    )
    for r in sorted(judged, key=lambda r: r["J1"]):
        print(f"{r['id']:4} {r['name']:18} {levels[r['answer']]:5.2f} {r['units']:6} "
              f"{r['pairs']:6} {r['J1']:7.3f} {r['K1']:7.3f}")  # fmt: skip
    for m in ("R", "J1", "K1"):
        judg = []  # (measure value, accepted)
        for r in judged:
            for letter, lv in levels.items():
                val = lv if m == "R" else lv * r[m]
                judg.append((val, lv <= levels[r["answer"]]))
        vals = sorted({v for v, _ in judg})
        best = max(((sum((v <= t) == acc for v, acc in judg), t) for t in vals))
        print(f"{m[0]}: best threshold {best[1]:.4f} pt classifies {best[0]}/{len(judg)} "
              f"judgements ({100 * best[0] / len(judg):.0f}%)")  # fmt: skip


if __name__ == "__main__":
    main()
