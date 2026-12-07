#!/usr/bin/env python3
"""Build the Sweden-Norway panel (demand module): the same AI-skill measure in two countries.

    python3 scripts/refresh_nordic_panel.py            # -> data/nordic_panel.yaml once released,
                                                       #    else a private preview (see RELEASE)
    python3 scripts/refresh_nordic_panel.py --preview  # always the private preview

WHAT (ML, 4 Dec 2026: "Sweden and Norway, same measure"; release January 2027). The Swedish
live window (JobStream, rolling 60 days, v1.7 scoring) against Norwegian job ads from NAV's
arbeidsplassen feed over EXACTLY the same publication dates, scored by the same frozen matcher
through a Norwegian translation layer (ai-monitor scripts/nav_ai_measure.py). Plus Norway's
monthly series from September 2026, the first full month harvested.

INPUTS, both in the private ai-monitor repo:
  data/jobstream/livewindow.json  Sweden: window dates, N, strict and whole-text shares with
                                  95% intervals, IT share of the strict hits
  data/nav/nav_daily.csv          Norway: date x IT flag -> ads, strict, whole (aggregates only)
Like for like: one row per ad id on both sides (Platsbanken id, NAV uuid), date of publication.

RELEASE GATE. The website repository is public, so the Norwegian numbers must not reach it
before ML releases the panel. Until data/monitor.yaml carries `nordic_panel: {release: true}`
this script writes ONLY the preview, to ai-monitor data/nav/nordic_panel_preview.yaml (private
and gitignored), and exits 0 even when the Norwegian input is stale, so the daily site refresh
does not fail on a panel nobody can see. After release a stale or short input is an error.

Plan and milestones: ai-monitor notes/nordic-in-depth-plan_2026-12-05.md. DO NOT hand-edit the
yaml; rerun this, then build.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import yaml

from monitor_root import MONITOR_ROOT

ROOT = Path(__file__).resolve().parent.parent
SE_SRC = MONITOR_ROOT / "data" / "jobstream" / "livewindow.json"
NO_SRC = MONITOR_ROOT / "data" / "nav" / "nav_daily.csv"
COV_SRC = MONITOR_ROOT / "data" / "nav" / "nav_coverage.json"   # scripts/nav_coverage_check.py (gate R1)
OUT = ROOT / "data" / "nordic_panel.yaml"
PREVIEW = MONITOR_ROOT / "data" / "nav" / "nordic_panel_preview.yaml"
FIRST_MONTH = "2026-09"          # first full month of the NAV harvest (began 31 Aug 2026)
MAX_LAG_DAYS = 2                 # Norwegian input must reach within two days of the window's end
MIN_NO_ADS = 15000               # a 60-day Norwegian window has held 22-24k ads; far less = broken


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """95% Wilson interval for a share, in per cent (same as ai-monitor wilson.py)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(100 * (c - hw), 3), round(100 * (c + hw), 3))


def released() -> bool:
    m = yaml.safe_load((ROOT / "data" / "monitor.yaml").read_text(encoding="utf-8")) or {}
    return bool((m.get("nordic_panel") or {}).get("release"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="write the private preview only")
    a = ap.parse_args()
    live = released() and not a.preview

    def fail(msg: str) -> int:
        if live:
            raise SystemExit(f"refresh_nordic_panel: {msg}")
        print(f"refresh_nordic_panel (not released, skipped): {msg}")
        return 0

    if not SE_SRC.exists() or not NO_SRC.exists():
        return fail(f"input missing ({SE_SRC.name} or {NO_SRC.name}).")
    se = json.loads(SE_SRC.read_text(encoding="utf-8"))
    for k in ("window_start", "window_end", "floor_n", "floor_it_n"):
        if k not in se:
            return fail(f"livewindow.json lacks '{k}'; re-emit it with the current jobstream_ingest.py.")
    if se.get("mixed_definitions"):
        return fail("the Swedish window spans two definitions; refresh_livewindow refuses it too.")
    w0, w1 = se["window_start"], se["window_end"]

    rows = list(csv.DictReader(NO_SRC.open(encoding="utf-8")))
    last = max(r["date"] for r in rows)
    if date.fromisoformat(last) < date.fromisoformat(w1) - timedelta(days=MAX_LAG_DAYS):
        return fail(f"Norwegian input ends {last}, the Swedish window {w1}: run nav_ai_measure.py.")
    win = [r for r in rows if w0 <= r["date"] <= w1]
    n = sum(int(r["ads"]) for r in win)
    fl = sum(int(r["floor"]) for r in win)
    wh = sum(int(r["whole"]) for r in win)
    fl_it = sum(int(r["floor"]) for r in win if r["it"] == "1")
    if n < MIN_NO_ADS:
        return fail(f"only {n:,} Norwegian ads in the window; expected over {MIN_NO_ADS:,}.")

    # Norway by month: complete months only, from the first full month harvested.
    cur = w1[:7]
    by = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        m = r["date"][:7]
        if FIRST_MONTH <= m < cur:
            b = by[m]; b[0] += int(r["ads"]); b[1] += int(r["floor"]); b[2] += int(r["whole"])
    monthly = [{"month": m, "ads": b[0], "floor_n": b[1], "floor_pct": round(100 * b[1] / b[0], 3),
                "whole_pct": round(100 * b[2] / b[0], 3)} for m, b in sorted(by.items())]

    out = {
        "window": {"start": w0, "end": w1, "days": se["window_days"], "asof": se["asof"]},
        "definition": se.get("definition"),
        "sweden": {"n": se["n_v2"], "floor_pct": se["floor_pct"], "floor_ci": se["floor_ci"],
                   "whole_pct": se["names_pct"], "whole_ci": se["names_ci"],
                   "floor_n": se["floor_n"],
                   "it_share_pct": round(100 * se["floor_it_n"] / se["floor_n"], 1)},
        "norway": {"n": n, "floor_pct": round(100 * fl / n, 3), "floor_ci": list(wilson(fl, n)),
                   "whole_pct": round(100 * wh / n, 3), "whole_ci": list(wilson(wh, n)),
                   "floor_n": fl, "it_share_pct": round(100 * fl_it / fl, 1) if fl else None},
        "norway_monthly": monthly,
        "precision": {"sweden_pct": "88–89", "norway_pct": 89.6, "norway_read": 77},
    }
    if not COV_SRC.exists():
        return fail(f"{COV_SRC.name} missing: run ai-monitor scripts/nav_coverage_check.py (gate R1).")
    cov = json.loads(COV_SRC.read_text(encoding="utf-8"))
    out["coverage"] = {k: cov[k] for k in ("months", "strict_raw_pct", "strict_reweighted_pct")}
    # Where Norway's data come from (ML, 7 Dec 2026: release unadjusted, state the selection with
    # exact figures). From ai-monitor scripts/nav_selection_check.py.
    if "selection" not in cov:
        return fail(f"{COV_SRC.name} lacks 'selection': run ai-monitor scripts/nav_selection_check.py (gate R1b).")
    out["selection"] = cov["selection"]
    head = ["# Sweden-Norway panel (demand module). Generated by scripts/refresh_nordic_panel.py",
            "# from ai-monitor data/jobstream/livewindow.json and data/nav/nav_daily.csv. Do not hand-edit."]
    text = "\n".join(head) + "\n" + yaml.safe_dump(out, sort_keys=False, allow_unicode=True)
    dest = OUT if live else PREVIEW
    dest.write_text(text, encoding="utf-8")
    s, o = out["sweden"], out["norway"]
    print(f"{'nordic_panel.yaml' if live else 'PREVIEW ' + str(PREVIEW)} <- {w0}..{w1}: "
          f"SE {s['floor_pct']:.2f}% (N={s['n']:,}, IT {s['it_share_pct']}%), "
          f"NO {o['floor_pct']:.2f}% (N={o['n']:,}, IT {o['it_share_pct']}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
