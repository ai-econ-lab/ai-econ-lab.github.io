"""Where the ai-monitor working tree is. Import this; never hardcode the path again.

Nine refresh scripts each opened their source file at

    Path.home() / "Documents/Workspace/lab-infrastructure/ai-monitor" / ...

which is one particular laptop. The consequence was structural rather than cosmetic: those
nine modules are every job-ads figure the Monitor publishes -- the monthly series, occupations
and their tiers, wages, vocabulary, job quality, working conditions, the entry-level squeeze,
governance -- and none of them could run on a GitHub runner, where `$HOME` holds no Workspace.
So the weekly Action refreshed the three sources that happened to be pure API pulls (Eurostat,
SCB, Epoch) and silently could not touch the other nine, and the site's Swedish half moved
only when Magnus ran a script by hand. Between 13 and 17 August 2026 it did not move at all,
while the daily poll ingested advertisements every one of those days.

$AI_MONITOR_ROOT overrides; the old path stays the default, so a laptop run needs no
environment and behaves exactly as before.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_ROOT = Path.home() / "Documents/Workspace/lab-infrastructure/ai-monitor"


def monitor_root() -> Path:
    """The ai-monitor checkout, from $AI_MONITOR_ROOT or the usual local path.

    Fails with the fix in the message rather than a bare FileNotFoundError three frames
    later on a path the reader has to reverse-engineer.
    """
    raw = os.environ.get("AI_MONITOR_ROOT")
    root = Path(raw).expanduser() if raw else DEFAULT_ROOT
    if not root.is_dir():
        raise SystemExit(
            f"ai-monitor checkout not found at {root}\n"
            + (f"  ($AI_MONITOR_ROOT is set to {raw!r})\n" if raw else
               "  (no $AI_MONITOR_ROOT set, so the default local path was used)\n")
            + "Set AI_MONITOR_ROOT to the ai-econ-lab/labour-market-monitor checkout.")
    return root


def __getattr__(name):
    """Resolve MONITOR_ROOT on first use, not at import.

    The definition constants below live in this module too, and build.py imports ONLY those:
    it never opens the ai-monitor tree. Resolving the checkout at import time therefore made
    build.py refuse to run wherever that tree is absent, which is every GitHub runner --
    the "site data refresh" job died on 19 Aug 2026 at `python3 build.py`, one day after the
    constants moved here. A module must not demand what its importer does not use.
    """
    if name == "MONITOR_ROOT":
        return monitor_root()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ── the frozen definition, in ONE place ──────────────────────────────────────────────
# build.py already carried DEF_VERSION/DEF_FP with a comment explaining that five figure
# footers and two CSV exports had each held their own "frozen v1.2" literal, so a re-freeze
# meant finding all seven and the Monitor served a mix until someone did. The fix was made in
# build.py only, and four literals survived outside it: two figure footers reached v1.4 while
# occupations.yaml, the one-pager's source line and refresh_occupations.py still said v1.3.
# So the same defect recurred at the next freeze, one layer out. It lives here now, where both
# build.py and the refresh scripts can import it.
#
# CHANGING THESE TWO LINES IS NOT THE WHOLE FREEZE. They set what the site CLAIMS. What it
# SHOWS comes from the modules built off the bulk series, and those do not rebuild themselves:
#
#     python3 scripts/refresh_trend.py          # data/trend.yaml
#     python3 scripts/refresh_occupations.py    # data/occupations.yaml
#     python3 scripts/refresh_governance.py     # data/governance.yaml, pinned to v1.2 by design
#     python3 scripts/refresh_trend.py --check  # tiles and series agree
#     python3 scripts/check_vintages.py         # no module claims a definition it lacks
#
# Bumping the version without running them is exactly what happened on 19 August 2026: the
# label moved to v1.5 and the trend series did not, so the site served v1.4 numbers under a
# v1.5 stamp for six days, with a 38x tile above a 32x chart. refresh_trend.py --check now
# fails on that state; it did not exist then.
DEF_VERSION = "v1.7"
DEF_FP = "3b8c171efd1aec68"
DEF_LABEL = f"frozen {DEF_VERSION} term list"

# Later freezes certified to score every published measure identically to DEF_VERSION, so a
# live window stamped with one of them IS the published definition's window. Only a freeze
# record can put a stamp here, and the record must say "identical", not "close".
#   834d746b92d55fb0 (v1.8, 27 Nov 2026): versions/v1_8_freeze_2026-11-27.json in ai-monitor,
#   validation.archive: 0 changed measures in 13.3 million advertisements, and "v1.7 outputs
#   stand as the v1.8 series". The live store was reseeded on v1.8 the same day, and without
#   this line refresh_livewindow.py refused every window from 27 Nov to 1 Dec 2026.
CERTIFIED_IDENTICAL = {"834d746b92d55fb0": "v1.8"}


def bulk_dir() -> str:
    """The derived-series directory matching DEF_VERSION, e.g. 'bulk_v14'.

    Derived rather than typed for the same reason: a refresh script pointed at the previous
    freeze's directory reads a series the site no longer claims to publish, and nothing in the
    output says so.
    """
    return "bulk_v" + DEF_VERSION.lstrip("v").replace(".", "")
