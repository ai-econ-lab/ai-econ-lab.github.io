#!/usr/bin/env python3
"""Build data/year_review.yaml: the numbers behind the December Brief, "The year in review".

    python3 scripts/refresh_year_review.py      # -> data/year_review.yaml, then build.py

WHY A FILE OF ITS OWN. The December issue looks back over three years on five lines that
already live elsewhere on the Monitor (population genAI use, use at work, firms using AI, our
own job-ad series) plus one new cut, AI demand by occupational group. Typing the figures into
build.py would be the defect this repo keeps paying for (a typed lede carried v1.1 numbers
through two freezes), so every number on the page is emitted here, with its source and the
comparability caveat that belongs to it.

SOURCES
1. SCB, ICT use among the population (LE0108T82, T83): public aggregates with published
   margins of error. Persons 16-74 and 16-24 who have used generative AI (T82); employed
   persons who used it for work (T83, from 2025 only: the 2024 wave was a national add-on on
   a different base, see refresh_population_ai.py).
2. SCB, ICT usage in enterprises (NV0116): firms with 10+ employees using at least one AI
   technology. 2024-2025 come from the SNI 2007 table, 2026 from the SNI 2025 table. SCB's
   headline population (all surveyed industries, 10+ employees) is the same in both, but the
   industry coding changed, so the step into 2026 is flagged `break: true` and the page says so.
3. Our job advertisements (JobTech / Platsbanken, CC0, frozen term list, DISTINCT
   advertisements), read from the ai-monitor derived series via monitor_root:
   - national strict share (`floor`): advertisements asking for a named AI skill in the role
     itself; and the generative-AI share of all advertisements naming an AI skill;
   - for one occupational group, office professions (series_ssyk4.csv), on the same strict
     measure. The broad count (a named AI skill anywhere in the advertisement) is kept in the
     yaml for reference but is not printed; never put the two in one sentence as one series
     (memory reference_monitor_two_measures). A schools-and-care cut was drafted and dropped
     by ML on 30 Nov 2026.

The 2026 job-ad point is a part year; its coverage (e.g. January-September) is read from the
quarters present in the derived series, not typed.

Stdlib + pandas + yaml. api.scb.se is on the lab allowlist. Light: one CSV read, five API calls.
"""
from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

import pandas as pd
import yaml

import scb_nv0116m as scb
from monitor_root import MONITOR_ROOT, DEF_LABEL, DEF_VERSION, bulk_dir

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "year_review.yaml"
DERIVED = MONITOR_ROOT / f"data/{bulk_dir()}/derived"
LE_BASE = "https://api.scb.se/OV0104/v1/doris/sv/ssd/LE/LE0108/LE0108Q"
YEARS = ["2024", "2025", "2026"]          # the review window: two years back from this one
HIST_FROM = 2020                          # the occupation groups are shown from here, so a
                                          # reader sees the flat years before the rise
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]
MONTHS_SV = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti",
             "september", "oktober", "november", "december"]

# Occupational groups (SSYK 2012, 4-digit). Chosen to answer one question: has AI demand
# left ICT and research? Codes listed explicitly so a group cannot change silently between
# builds; the labels the employment service uses are written into the yaml for checking.
GROUPS = {
    # Rule-based since 4 Dec 2026 (ML, option E): professional occupations in finance,
    # administration and law, by SCB's own groups. SSYK 24 (fördjupad högskolekompetens inom
    # ekonomi och förvaltning), 261 (jurister), 331 (banktjänstemän och redovisningsekonomer) and
    # 334 (chefs- och juristsekreterare). Out of 33 by the kind of work, decided before the results
    # were seen for each: 332 sales and purchasing, 333 brokers and agents, 335 inspectors and
    # tax/social-insurance officers, 336 police. Group 41 (assistants) out: medical secretaries
    # (4117) and school assistants (4116) are not office work in this sense. Earlier variants (the
    # hand-picked ten of 30 Nov, 24+261+331+334+41) are in ai-monitor
    # notes/brief-2026-12-draft_for-review.md.
    "office": {
        "name_en": "professional office occupations", "name_sv": "kvalificerade kontorsyrken",
        "chart_en": "Office jobs", "chart_sv": "Kontorsyrken",  # short: the heading above names them in full
        "gloss_en": "finance, administration and law",
        "gloss_sv": "ekonomi, förvaltning och juridik",
        "rule_en": "SSYK 24, 261, 331 and 334",
        "rule_sv": "SSYK 24, 261, 331 och 334",
        "codes": ["2411", "2412", "2413", "2414", "2415", "2419", "2421", "2422", "2423", "2431",
                  "2432", "2611", "2612", "2613", "2614", "2615", "2619", "3311", "3312", "3313",
                  "3314", "3341", "3342", "3343"]},
}


def le_post(table: str, query: list) -> dict:
    req = urllib.request.Request(
        f"{LE_BASE}/{table}",
        data=json.dumps({"query": query, "response": {"format": "json"}}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def population_lines() -> dict:
    """genAI use, 16-74 and 16-24 (T82), and use at work among the employed (T83)."""
    d = le_post("LE0108T82", [
        {"code": "AnvInternet", "selection": {"filter": "item", "values": ["1280"]}},
        {"code": "Kon", "selection": {"filter": "item", "values": ["1+2"]}},
        {"code": "Redovisningsgrupp", "selection": {"filter": "item", "values": ["tot16-74", "16-24"]}},
        {"code": "ContentsCode", "selection": {"filter": "item", "values": ["000007L5", "000007LA"]}},
    ])
    cell = {(e["key"][2], e["key"][3]): (num(e["values"][0]), num(e["values"][1])) for e in d["data"]}
    w = le_post("LE0108T83", [
        {"code": "SyftAnd", "selection": {"filter": "item", "values": ["ProfarbAnd"]}},
        {"code": "Kon", "selection": {"filter": "item", "values": ["1+2"]}},
        {"code": "Redovisningsgrupp", "selection": {"filter": "item", "values": ["ansfor"]}},
    ])
    # values order follows ContentsCode: count, count moe, share, share moe
    work = {e["key"][3]: (num(e["values"][2]), num(e["values"][3])) for e in w["data"]}

    def series(get, years):
        out = []
        for y in years:
            v, m = get(y)
            if v is None:
                raise SystemExit(f"SCB returned no value for {y}; check the table before publishing")
            out.append({"year": int(y), "pct": round(v), "moe": round(m)})
        return out

    return {
        "genai_all": {"label_en": "Have used generative AI, ages 16–74",
                      "label_sv": "Har använt generativ AI, 16–74 år",
                      "unit": "% of persons", "source": "SCB LE0108T82",
                      "series": series(lambda y: cell[("tot16-74", y)], YEARS)},
        "genai_young": {"label_en": "Have used generative AI, ages 16–24",
                        "label_sv": "Har använt generativ AI, 16–24 år",
                        "unit": "% of persons", "source": "SCB LE0108T82",
                        "series": series(lambda y: cell[("16-24", y)], YEARS)},
        # From 2025 only, by design: see the module docstring and refresh_population_ai.py.
        "genai_work": {"label_en": "Used generative AI at work, employed",
                       "label_sv": "Har använt generativ AI i arbetet, sysselsatta",
                       "unit": "% of employed persons", "source": "SCB LE0108T83",
                       "note": "2024 not comparable (different survey base)",
                       "series": series(lambda y: work[y], YEARS[1:])},
    }


def firm_line() -> dict:
    """Firms with 10+ employees using at least one AI technology, NV0116."""
    pts = []
    for t in scb.tables():
        if not t["id"].startswith("AiTeknikerTyp"):
            continue
        for y in scb.years(t["id"]):
            if str(y) in YEARS:
                v = scb.values(t["id"], "0080", ["Tot250", "TotSNI"], y)
                share = v.get("Tot250", v.get("TotSNI"))
                if share is not None:
                    pts.append((y, t["id"], share))
    pts.sort()
    got = [p[0] for p in pts]
    if got != sorted(set(got)) or [str(y) for y in got] != YEARS:
        raise SystemExit(f"NV0116: expected one value per year {YEARS}, got {pts}")
    series = []
    for i, (y, tab, s) in enumerate(pts):
        brk = i > 0 and tab != pts[i - 1][1]
        series.append({"year": y, "pct": int(round(s)), "table": tab, "break": brk})
    return {"label_en": "Firms using AI, 10+ employees", "label_sv": "Företag som använder AI, 10+ anställda",
            "unit": "% of firms", "source": "SCB NV0116", "series": series}


def ad_lines() -> tuple[dict, dict, str, str]:
    ann = pd.read_csv(DERIVED / "series_annual.csv", dtype={"year": str})
    quarters = sorted(y for y in ann.year if y.startswith(YEARS[-1] + "-Q"))
    if not quarters:
        raise SystemExit("no part-year quarters for the current year in series_annual.csv")
    last_q = int(quarters[-1][-1])
    cov_en = f"January–{MONTHS_EN[3 * last_q - 1]}"
    cov_sv = f"januari–{MONTHS_SV[3 * last_q - 1]}"
    ann["y"] = ann.year.str[:4]
    a = ann.groupby("y")[["ads", "floor", "ai_any", "genai"]].sum()
    national = {
        "label_en": "Job ads asking for a named AI skill in the role itself",
        "label_sv": "Jobbannonser där tjänsten kräver en namngiven AI-kompetens",
        "unit": "% of advertisements",
        "series": [{"year": int(y), "pct": round(float(a.loc[y, "floor"] / a.loc[y, "ads"] * 100), 2),
                    "part": bool(y == YEARS[-1])} for y in YEARS],
        "genai_share_of_ai": [{"year": int(y), "pct": round(float(a.loc[y, "genai"] / a.loc[y, "ai_any"] * 100))}
                              for y in YEARS],
    }

    occ = pd.read_csv(DERIVED / "series_ssyk4.csv", dtype={"ssyk4": str, "year": str})
    occ = occ[occ.ssyk4.notna()].copy()
    occ["y"] = occ.year.str[:4]
    groups = {}
    for key, g in GROUPS.items():
        sub = occ[occ.ssyk4.isin(g["codes"])]
        missing = sorted(set(g["codes"]) - set(sub.ssyk4))
        if missing:
            raise SystemExit(f"{key}: SSYK codes not in the series: {missing}")
        t = sub.groupby("y")[["total_dd", "floor_dd", "ai_any_dd"]].sum()
        rows = []
        for y in t.index:
            if int(y) < HIST_FROM:
                continue
            r = t.loc[y]
            rows.append({"year": int(y), "ads": int(r.total_dd),
                         "floor_n": int(r.floor_dd), "broad_n": int(r.ai_any_dd),
                         "floor_pct": round(float(r.floor_dd / r.total_dd * 100), 2),
                         "broad_pct": round(float(r.ai_any_dd / r.total_dd * 100), 2),
                         "part": bool(y == YEARS[-1])})
        labels = sorted(set(sub.label.dropna()))
        groups[key] = {k: v for k, v in g.items()} | {"labels": labels, "series": rows}

    # The benchmark the office group is read against: ALL occupations, from the same file, the
    # same distinct-ad columns and the same years, so the two lines on the December chart are
    # like for like (added 30 Nov 2026, when the chart became office against all jobs).
    t = occ.groupby("y")[["total_dd", "floor_dd"]].sum()
    national["all_occupations"] = [
        {"year": int(y), "ads": int(t.loc[y, "total_dd"]), "floor_n": int(t.loc[y, "floor_dd"]),
         "floor_pct": round(float(t.loc[y, "floor_dd"] / t.loc[y, "total_dd"] * 100), 2),
         "part": bool(y == YEARS[-1])}
        for y in t.index if int(y) >= HIST_FROM]
    return national, groups, cov_en, cov_sv


def main() -> None:
    pop = population_lines()
    firms = firm_line()
    national, groups, cov_en, cov_sv = ad_lines()
    doc = {
        "meta": {
            "years": [int(y) for y in YEARS],
            "ads_source": f"JobTech / Platsbanken job advertisements (CC0), {DEF_LABEL}, distinct advertisements",
            "ads_definition": DEF_VERSION,
            "part_coverage_en": cov_en,
            "part_coverage_sv": cov_sv,
            "measures": {
                "floor": "the role itself asks for a named AI skill (strict)",
                "broad": "a named AI skill appears anywhere in the advertisement, the employer's description of itself included",
            },
        },
        "population": pop,
        "firms": firms,
        "ads": national,
        "groups": groups,
    }
    hdr = ("# Generated by scripts/refresh_year_review.py. Do not hand-edit.\n"
           "# The December Brief (the year in review). Every number on that page comes from here.\n")
    OUT.write_text(hdr + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=110),
                   encoding="utf-8")
    p = {k: [s["pct"] for s in v["series"]] for k, v in pop.items()}
    print(f"wrote {OUT.relative_to(ROOT)}: population {p}; firms "
          f"{[s['pct'] for s in firms['series']]}; ads floor {[s['pct'] for s in national['series']]} "
          f"({cov_en} for {YEARS[-1]}); office floor "
          f"{[r['floor_pct'] for r in groups['office']['series']]}")


if __name__ == "__main__":
    main()
