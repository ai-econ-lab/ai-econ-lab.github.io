#!/usr/bin/env python3
"""WATCHERS: has any Monitor source published something newer than the site shows?

Run by the monitor-refresh GitHub Action (Mondays); fine to run locally too:

    python3 scripts/check_sources.py      # prints flags, updates watch_state.json

These are the sources a machine cannot safely auto-apply, so the job here is
detection, not application: a hit opens a GitHub issue (when GH_TOKEN is set,
i.e. in the Action; title-deduplicated against open issues) so the update is a
tracked task instead of a silent gap. State lives in scripts/watch_state.json
(committed), so each event flags once, not every week.

Watched sources and why they need a human:
  ai_index      Stanford AI Index (annual, April) — View C. The figure lives in
                a ~40 MB report PDF; extraction is assisted, not automated:
                curl the PDF, pdftotext -layout, read the "AI job postings
                (% of all job postings)" figure, update
                data/cross_country_demand.yaml, rebuild.
  daioe_dataset New commits to github.com/ai-econ-lab/daioe_dataset — the public
                DAIOE release feeding the site's exposure chart, occupation
                search and View A. When DAIOE becomes an annually auto-updated
                index, promote this to the auto-apply tier (rerun the export in
                the Action) and sync with the index's release cycle.
  eu_lfs        Eurostat lfsa_egai2d (View A employment weights). Weights are
                deliberately held at the DAIOE vintage year, so a new LFS year
                is actionable only together with a new DAIOE release.
  scb_amu       SCB Arbetsmiljöundersökningen (working-conditions module) —
                refresh_working_conditions.py needs a local DAIOE×SSYK
                crosswalk, so it cannot run on the Action runner.
  fred_rps      RPS genAI adoption (US benchmark), read from the authors' own
                tracker since FRED began refusing scripts (21 Dec 2026). Detection
                only, because the series carry caveats a machine should not
                paper over. Running since 27 Jul 2026 and left out of this list
                until 17 Aug 2026.
  eurostat_     Eurostat isoc_eb_ain2, the barrier question. The one watcher
  barriers      here whose subject is auto-refreshed: refresh_barriers.py runs
                every Monday, but pinned to one wave, so it can only ever
                re-pull the year it already publishes. The pin is deliberate
                (the question's routing changed between waves), and this is
                what stops the pin from also being a blindfold.

  scb_ai_firms  SCB NV0116M, AI in enterprises (added 17 Nov 2026). SCB put the 2026
                wave in NEW tables (SNI 2025) on 5 Nov 2026 while the refresh asked the
                old table for a pinned 2025, so the site fell a year behind with every
                run green. The size cut now discovers its table and year; this watcher
                flags (a) any new table in the node and (b) the sector cut still sitting
                on an older wave, which needs a human to map the SNI 2025 industry groups.

Akavia has no watcher: the data arrive from the partner by hand. That round is
a documented manual workflow (process the new wave, reconcile against Akavia's
own published figures, update data/akavia.yaml, rebuild).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = Path(__file__).resolve().parent / "watch_state.json"
BARRIERS_GENERATOR = Path(__file__).resolve().parent / "refresh_barriers.py"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
UA = {"User-Agent": "AIEL-monitor-watch (python-urllib; research use)"}


def get(url, timeout=60, gh_auth=False):
    """Fetch a URL, always identifying ourselves in the User-Agent.

    gh_auth=True attaches GH_TOKEN to an api.github.com call. Unauthenticated, that
    API allows 60 requests/hour PER IP, and Action runners share a pool of IPs, so
    the budget is spent by other people's jobs and we get an intermittent 403 (which
    is what took the Monday run down on 31 Aug and 7 Sep 2026). The token is already
    in the step's environment for issue creation and lifts the limit to 1,000/hour
    for this repository. Absent (running locally without a token), we fall back to
    the unauthenticated call rather than failing.
    """
    headers = dict(UA)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if gh_auth and token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()


def watch_ai_index(state):
    nxt = state["ai_index_seen"] + 1
    page = get("https://hai.stanford.edu/ai-index").decode("utf-8", "replace").lower()
    if f"ai index report {nxt}" in page or f"ai index {nxt}" in page:
        state["ai_index_seen"] = nxt
        return (f"Stanford AI Index {nxt} is out — update Monitor View C (demand)",
                "New edition detected on hai.stanford.edu/ai-index (annual, April). "
                "Update recipe: curl the report PDF (too big for WebFetch), pdftotext -layout, "
                "read the 'AI job postings (% of all job postings) by select geographic areas' "
                "figure, update data/cross_country_demand.yaml (incl. the Next: line to "
                f"{nxt + 1}), python3 build.py, commit.")
    return None


def watch_daioe_dataset(state):
    c = json.loads(get("https://api.github.com/repos/ai-econ-lab/daioe_dataset/commits?per_page=1",
                       gh_auth=True))
    sha, date = c[0]["sha"], c[0]["commit"]["committer"]["date"]
    if sha != state["daioe_dataset_seen_sha"]:
        state["daioe_dataset_seen_sha"] = sha
        return (f"DAIOE dataset repo updated ({date[:10]}) — check for a new vintage",
                f"New commit {sha[:12]} on ai-econ-lab/daioe_dataset. If this is a new released "
                "vintage (e.g. v2026): point scripts/build_daioe_occupations.py at the new "
                "bundle and run it (rebuilds the occupation search, beeswarm and most/least "
                "lists), bump the ?v= on its JSON in assets/app.js, refresh View A weights to "
                "the matching EU-LFS year, and bump the 'Next: with the DAIOE v2026 release' "
                "figure lines.")
    return None


def watch_eu_lfs(state):
    d = json.loads(get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
                       "lfsa_egai2d?format=JSON&lang=EN&geo=SE&sex=T&age=Y15-64"))
    latest = max(int(t) for t in d["dimension"]["time"]["category"]["index"])
    if latest > state["lfs_seen"]:
        state["lfs_seen"] = latest
        return (f"EU-LFS {latest} available (lfsa_egai2d) — View A weights refreshable",
                "New LFS year for the View A employment weights. Actionable only together with a "
                "matching DAIOE vintage (weights are held at the DAIOE year on purpose); regen via "
                "projects/daioe/cross-country-heterogeneity scripts.")
    return None


def watch_scb_amu(state):
    d = json.loads(get("https://api.scb.se/OV0104/v1/doris/sv/ssd/START/AM/AM0501/AM0501A/ArbmiljoSSYK"))
    tid = next(v for v in d["variables"] if v["code"] == "Tid")
    latest = max(int(y) for y in tid["values"])
    if latest > state["amu_seen"]:
        state["amu_seen"] = latest
        return (f"SCB Arbetsmiljöundersökningen {latest} is out — refresh working-conditions module",
                "Run locally (needs the DAIOE×SSYK crosswalk file): "
                "python3 scripts/refresh_working_conditions.py, then build.py, commit.")
    return None


def watch_fred_rps(state):
    """New wave of the US genAI adoption benchmark (Real-Time Population Survey).

    The survey (Bick, Blandin and Deming, Management Science 2026) is the best-documented
    US counterpart to our Swedish adoption measures. Detection only: a new wave is a prompt
    to decide where, if anywhere, the number belongs, because the series carry real caveats
    (quota-sampled Qualtrics panel, self-reported time savings, an awareness gate). Full
    review in lab-infrastructure/ai-monitor/notes/fred-rps-genai_2026-07-27.md.

    We read the authors' own tracker, not FRED's mirror of it. On 21 Dec 2026 FRED answered
    403 to scripts, from the Action runner and from a laptop alike. The tracker's robots.txt
    allows crawling, and it is the origin of the series. The function and state names are
    kept: data/us_adoption_rps.yaml points here by name.
    """
    page = get("https://www.genaiadoptiontracker.com/", timeout=30).decode("utf-8", "replace")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", page))
    # The first headline card: "GenAI usage 61.0% of the U.S. population ... November 2026".
    m = re.search(r"GenAI usage (\d+(?:\.\d+)?)% of the U\.S\. population aged 18-64 uses genAI "
                  r"([A-Z][a-z]+) (20\d\d)", text)
    if not m or m[2] not in MONTHS:
        # A redesigned page must turn the run red, never read as "nothing new".
        raise ValueError("headline adoption card not found on genaiadoptiontracker.com; "
                         "the page has changed, update the pattern")
    pct, wave = float(m[1]), f"{m[3]}-{MONTHS.index(m[2]) + 1:02d}-01"
    if wave > state.get("fred_rps_seen", ""):
        state["fred_rps_seen"] = wave
        return (f"RPS genAI adoption: new wave {m[2]} {m[3]} — US benchmark refreshed",
                f"The authors' tracker (https://www.genaiadoptiontracker.com/) now reports {pct:.1f}% "
                f"of US adults 18-64 using genAI, {m[2]} {m[3]}. The same series is on FRED as "
                "RPSGENAIUSAGESHAREALL (https://fred.stlouisfed.org/categories/8), which has to be "
                "opened in a browser: FRED refuses scripts since December 2026.\n\n"
                "Before using any of it, re-read the caveats in "
                "lab-infrastructure/ai-monitor/notes/fred-rps-genai_2026-07-27.md: denominators "
                "differ across families (all 18-64s vs employed), time savings is a "
                "self-reported counterfactual and not measured productivity, the industry and "
                "occupation cuts are small-cell noisy quarter-on-quarter, and respondents who "
                "have never heard of genAI are routed past the module and counted as non-users.")
    return None


def pinned_barrier_year():
    """The barrier wave scripts/refresh_barriers.py is pinned to, read out of the generator.

    Derived, never repeated. That integer already exists in two places, the generator and
    meta.year in data/barriers.yaml, and a third copy here would be the one nobody remembers
    to move: the watcher would then report "no new wave" against a year the site left behind,
    which is worse than having no watcher, because it reads as an all-clear.

    Parsed rather than imported, for two reasons. refresh_barriers.py imports PyYAML, and the
    workflow describes that dependency as scoped to the refresh chain, so importing it here
    would quietly make the watchers depend on it too. And what is being checked is the literal
    a person edits, not what the module computes, so reading the literal is the more direct
    test. Raises if the constant has been renamed or is no longer a plain four-digit literal;
    main() turns that into a red run, which is right, because the alternative is a watcher
    comparing against a year it guessed.
    """
    m = re.search(r"^YEAR\s*=\s*(\d{4})\b",
                  BARRIERS_GENERATOR.read_text(encoding="utf-8"), re.MULTILINE)
    if not m:
        raise RuntimeError("no `YEAR = <four digits>` line in scripts/refresh_barriers.py; the "
                           "barrier watcher reads the pinned wave from there and will not guess")
    return int(m.group(1))


def watch_eurostat_barriers(state):
    """Has Eurostat published a barrier wave later than the one the site is pinned to?

    This one guards a gap the rest of the machinery cannot see. refresh_barriers.py is on the
    Monday auto-apply list, but it asks Eurostat for one fixed year, so it can only ever
    re-pull the wave it already publishes. The inverted year gate in weekly_refresh.py fires
    when a HUMAN moves that constant; nothing anywhere looks at what Eurostat has. Without
    this the site could sit on a superseded wave indefinitely and every run would stay green.

    Asked of one of the module's own eight indicators and of every country: one indicator
    because the eight are a single question and publish together, which keeps the response at
    ~5 KB instead of the ~79 KB the unfiltered cube returns, and no geo filter because a wave
    that reaches some countries before Sweden is still news, and whether it is actionable is
    the reading this issue asks for. The time dimension's category index is the published list
    of periods, so no scraping is involved.

    The reference point is max(pinned, last flagged): pinned so that the watcher goes quiet by
    itself once the generator catches up, last-flagged so that an undecided wave is raised once
    rather than every Monday. barriers_seen is deliberately absent from watch_state.json until
    something is flagged, since seeding it with the current wave would put back the third copy
    of the constant this function exists to avoid.
    """
    pinned = pinned_barrier_year()
    d = json.loads(get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
                       "isoc_eb_ain2?format=JSON&lang=EN&unit=PC_ENT&size_emp=GE10"
                       "&nace_r2=C10-S951_X_K&indic_is=E_AI_BLE"))
    if not d.get("value"):
        raise RuntimeError("isoc_eb_ain2 returned no observations, so its time index says "
                           "nothing about which waves exist")
    latest = max(int(t) for t in d["dimension"]["time"]["category"]["index"])
    if latest <= max(pinned, int(state.get("barriers_seen", 0))):
        return None
    state["barriers_seen"] = latest
    return (f"Eurostat barrier wave {latest} is out (isoc_eb_ain2) — read the routing before "
            "the site moves",
            f"Eurostat now publishes isoc_eb_ain2 for {latest}. scripts/refresh_barriers.py is "
            f"pinned to YEAR = {pinned} and will go on re-pulling {pinned} until a person moves "
            "it, which is why this is an issue and not a refresh.\n\n"
            "THE PIN IS ABOUT ROUTING, NOT ABOUT CAUTION. The barrier question has not always "
            "been asked of the same firms. In the Swedish source register 2021 asked it of all "
            "non-adopters and 3,425 firms answered; 2023 gated it on E_AI_EC == 1, considered "
            "AI but did not adopt, and 482 firms answered. Eurostat carries that through rather "
            "than washing it out: every Swedish 2023 cell in isoc_eb_ain2 is flagged `b`, break "
            "in time series, and Sweden was the only one of the 27 reporting countries flagged "
            f"that year. A {pinned}-to-{latest} movement can therefore be routing rather than "
            "anything firms said, and a new wave need not describe the same universe at all.\n\n"
            "So the next step is a reading:\n\n"
            f"1. Pull the {latest} wave for Sweden and read the `status` block, not the values: "
            "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/isoc_eb_ain2"
            "?format=JSON&lang=EN&unit=PC_ENT&size_emp=GE10&nace_r2=C10-S951_X_K&geo=SE"
            f"&time={latest}. Check whether the eight E_AI_B* cells carry `b`, and whether any "
            "other country does.\n"
            f"2. Decide whether {latest} and {pinned} describe the same universe, and write the "
            "answer into the PERMITTED/FORBIDDEN table in the refresh_barriers.py docstring "
            "either way. That table is the record of this judgement; leaving it unextended is "
            "how the next reader loses the reason.\n"
            f"3. If it is publishable: set YEAR = {latest} in scripts/refresh_barriers.py, run "
            "`python3 scripts/refresh_barriers.py && python3 build.py`, and commit the "
            "regenerated data/barriers.yaml in the same change. check_barriers in "
            "weekly_refresh.py compares the regenerated year against the year in the COMMITTED "
            "barriers.yaml, so bumping the constant on its own just fails the next Monday run "
            "and restores the old file.\n"
            f"4. If it is not publishable: leave the pin at {pinned} and close this. The wave is "
            "recorded in watch_state.json, so it will not be raised again; the watcher fires "
            "next on whatever comes after it.")


def watch_scb_ai_firms(state):
    """New table in SCB's AI-in-enterprises node, or the site's firm cuts behind its newest year.

    Two checks. (a) The set of table ids in NV0116M: a reclassification (SNI 2007 -> 2025 in
    Nov 2026) shows up as new ids, which re-querying an old id can never see. The set is
    seeded on the first run, so only additions after that are flagged. (b) The newest year in
    any AiTeknikerTyp* table against the years in the committed swe_adoption.yaml and
    swe_adoption_sector.yaml: the size cut auto-follows, so (b) normally fires for the sector
    cut, whose industry groups must be remapped by hand when SCB changes the industry codes.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import scb_nv0116m as scb
    import yaml
    ids = sorted(t["id"] for t in scb.tables())
    seen = state.get("scb_nv0116m_tables")
    new_ids = [] if seen is None else [i for i in ids if i not in seen]
    state["scb_nv0116m_tables"] = ids
    table, latest = scb.latest("AiTeknikerTyp")
    behind = []
    for f in ("swe_adoption.yaml", "swe_adoption_sector.yaml"):
        y = int(yaml.safe_load((ROOT / "data" / f).read_text(encoding="utf-8"))["meta"]["year"])
        if y < latest:
            behind.append(f"{f} is on {y}")
    key = f"{latest}:{','.join(behind)}:{','.join(new_ids)}"
    if not (new_ids or behind) or state.get("scb_ai_firms_flagged") == key:
        return None
    state["scb_ai_firms_flagged"] = key
    return (f"SCB AI-in-enterprises: newest wave {latest} ({table}); site cuts behind or new tables",
            f"Newest year across SCB NV0116M AiTeknikerTyp* tables: {latest}, in {table}.\n\n"
            + ("Behind: " + "; ".join(behind) + ".\n\n" if behind else "")
            + ("New tables in the node: " + ", ".join(new_ids) + ".\n\n" if new_ids else "")
            + "The size cut follows automatically (scripts/refresh_swe_adoption.py). The sector cut "
              "(scripts/refresh_swe_adoption_sector.py) is pinned because its industry groups must be "
              "mapped to the table's industry codes; when SCB changes the codes (SNI 2007 -> SNI 2025 "
              "in 2026), define the new groups, regenerate, rebuild, and mark the series break.")


def open_issue(title, body):
    """Create a GitHub issue unless an open one already has this title."""
    gh = shutil.which("gh")
    if not gh or not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        return
    existing = subprocess.run([gh, "issue", "list", "--state", "open", "--json", "title"],
                              cwd=ROOT, capture_output=True, text=True)
    titles = [i["title"] for i in json.loads(existing.stdout or "[]")]
    if title not in titles:
        subprocess.run([gh, "issue", "create", "--title", title, "--body", body],
                       cwd=ROOT, check=True, capture_output=True, text=True)


def main():
    state = json.loads(STATE_FILE.read_text())
    errors, flags = [], []
    for w in (watch_ai_index, watch_daioe_dataset, watch_eu_lfs, watch_scb_amu,
              watch_fred_rps, watch_eurostat_barriers, watch_scb_ai_firms):
        try:
            hit = w(state)
            if hit:
                flags.append(hit)
        except Exception as e:                 # noqa: BLE001 — a dead watcher must turn the run red
            errors.append(f"{w.__name__}: {e}")
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n")

    for title, body in flags:
        print(f"FLAG {title}")
        open_issue(title, body)
    if not flags:
        print("no new source releases")
    if errors:
        sys.exit("watcher errors (source may be unmonitored!): " + "; ".join(errors))


if __name__ == "__main__":
    main()
