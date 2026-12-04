#!/usr/bin/env python3
"""LinkedIn card, December 2026: professional office jobs against other jobs OUTSIDE IT.

    python3 scripts/card_office_vs_nonit.py

Why (ML, 4 Dec 2026, fine-tuning the LinkedIn post): the brief compares professional office jobs
with ALL jobs, but half of all ads requiring an AI skill are IT jobs, so the all-jobs average is
carried by IT. Outside IT the office jobs now ask for AI skills about twice as often as other
jobs. This card shows that comparison, in the brief cards' design (1200x675, EN and SV).

Data: the Monitor's strict measure (floor: the role itself requires a named AI skill), distinct
ads, frozen v1.7, from the same derived file as the brief (series_ssyk4.csv). Groups:
  office  = SSYK 24, 261, 331, 334 (as signed for the December brief)
  IT      = SSYK 25 (ICT specialists) and 351 (ICT technicians), left out of the comparison
  other   = everything else
Writes build/social/aiel-monitor-brief-202612-card-li{,-sv}.png and prints the numbers.
"""
import subprocess, sys, tempfile, time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from monitor_root import MONITOR_ROOT, bulk_dir, DEF_VERSION  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "social"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OFFICE = ["2411", "2412", "2413", "2414", "2415", "2419", "2421", "2422", "2423", "2431", "2432",
          "2611", "2612", "2613", "2614", "2615", "2619", "3311", "3312", "3313", "3314",
          "3341", "3342", "3343"]


def series():
    """Strict AI-skill share (%) by year for office jobs, other non-IT jobs, and IT jobs."""
    s = pd.read_csv(MONITOR_ROOT / f"data/{bulk_dir()}/derived/series_ssyk4.csv", dtype={"ssyk4": str})
    s = s.dropna(subset=["ssyk4"])
    s["y"] = s.year.astype(str).str[:4].astype(int)
    s = s[s.y >= 2020]
    it = s.ssyk4.str[:2].eq("25") | s.ssyk4.str[:3].eq("351")
    off = s.ssyk4.isin(OFFICE)
    out = {}
    for k, m in {"office": off, "other": ~it & ~off, "it": it}.items():
        t = s[m].groupby("y")[["total_dd", "floor_dd"]].sum()
        out[k] = (t.floor_dd / t.total_dd * 100).round(2).to_dict()
    tot = s.groupby(it.rename("it")).floor_dd.sum()
    last = s.y.max()
    it_share = s[s.y == last].groupby(it[s.y == last]).floor_dd.sum()
    return out, last, round(100 * it_share[True] / it_share.sum())


def svg(d, last, sv):
    """The chart, drawn like the brief's review chart: two lines, value labels, hollow part-year point."""
    W, H, x0, x1, top, bot = 1080, 400, 70, 820, 20, 350
    years = sorted(d["office"])
    hi = 0.7
    X = lambda y: x0 + (y - years[0]) / (years[-1] - years[0]) * (x1 - x0)
    Y = lambda v: bot - v / hi * (bot - top)
    f = (lambda v, n=2: f"{v:.{n}f}".replace(".", ",")) if sv else (lambda v, n=2: f"{v:.{n}f}")
    p = [f'<svg viewBox="0 0 {W} {H + 40}" xmlns="http://www.w3.org/2000/svg">']
    k = 0.0
    while k <= hi + 1e-9:
        p.append(f'<line x1="{x0}" y1="{Y(k):.1f}" x2="{x1}" y2="{Y(k):.1f}" stroke="#e6e8ee" stroke-width="1.2"/>')
        p.append(f'<text x="{x0 - 12}" y="{Y(k) + 6:.1f}" text-anchor="end" class="tk">{f(k, 1)}</text>')
        k += 0.1
    for y in years:
        p.append(f'<text x="{X(y):.1f}" y="{bot + 32}" text-anchor="middle" class="tk">{y}</text>')
    # Names on two lines beside the end value, so they fit in the right margin.
    lines = [("other", "#8a8f98", ("Andra yrken", "utanför IT") if sv else ("Other jobs", "outside IT"), 1),
             ("office", "#d55e00", ("Kvalificerade", "kontorsyrken") if sv else ("Professional", "office jobs"), -1)]
    for key, col, name, side in lines:
        pts = [(X(y), Y(d[key][y]), d[key][y], y) for y in years]
        p.append(f'<polyline fill="none" stroke="{col}" stroke-width="5" stroke-linejoin="round" points="'
                 + " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts) + '"/>')
        for x, y, v, yr in pts:
            fill = "#fff" if yr == last else col
            p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{fill}" stroke="{col}" stroke-width="3"/>')
        x, y, v, _ = pts[0]
        p.append(f'<text x="{x + 10:.1f}" y="{y + (-14 if side > 0 else 30):.1f}" class="vl" fill="{col}">{f(v)}</text>')
        x, y, v, _ = pts[-1]
        p.append(f'<text x="{x + 16:.1f}" y="{y + 8:.1f}" class="vl" fill="{col}">{f(v)}</text>')
        for i, part in enumerate(name):
            p.append(f'<text x="{x + 16:.1f}" y="{y + 36 + 26 * i:.1f}" class="nm" fill="{col}">{part}</text>')
    p.append("</svg>")
    return "".join(p)


def main():
    d, last, it_pct = series()
    print({k: v for k, v in d.items()}, "IT share of AI ads", last, it_pct, "%")
    ratio = d["office"][last] / d["other"][last]
    if not 1.8 <= ratio < 2.3:
        raise SystemExit(f"card: office is {ratio:.2f}x other non-IT jobs, not 'twice'. Reword the title.")
    if not 45 <= it_pct <= 55:
        raise SystemExit(f"card: IT holds {it_pct}% of AI ads, not 'half'. Reword the subtitle.")
    txt = {
        "en": ("Outside IT, professional office jobs now ask for AI skills twice as often as other jobs",
               f"Share of job ads where the role requires a named AI skill, %, 2020 to September {last}. "
               f"IT jobs, with half of all such ads, are left out.",
               f"Source: JobTech / Platsbanken, frozen {DEF_VERSION} term list, distinct ads. Professional office jobs: "
               f"SSYK 24, 261, 331, 334. IT: SSYK 25, 351. AI‑Econ Lab, AIEL Monitor {last}‑12. ai‑econlab.com/monitor"),
        "sv": ("Utanför IT efterfrågar kvalificerade kontorsyrken nu AI‑kompetens dubbelt så ofta som andra yrken",
               f"Andel jobbannonser där tjänsten kräver en namngiven AI-kompetens, procent, 2020 till september {last}. "
               f"IT-jobben, med hälften av alla sådana annonser, ingår inte.",
               f"Källa: JobTech / Platsbanken, fryst termlista {DEF_VERSION}, unika annonser. Kvalificerade kontorsyrken: "
               f"SSYK 24, 261, 331, 334. IT: SSYK 25, 351. AI‑Econ Lab, AIEL Monitor {last}‑12. ai‑econlab.com/monitor"),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for lang, (title, sub, src) in txt.items():
        html = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
html,body{{margin:0;background:#fff}}
.card{{width:1200px;height:675px;box-sizing:border-box;padding:44px 56px 30px;display:flex;flex-direction:column;
font-family:-apple-system,"Helvetica Neue",Arial,sans-serif}}
.k{{font-family:"SF Mono",Menlo,monospace;font-size:15px;letter-spacing:.12em;text-transform:uppercase;color:#0072b2}}
.t{{font-family:"Iowan Old Style",Palatino,Georgia,serif;font-size:36px;line-height:1.15;font-weight:600;margin:10px 0 6px;color:#111}}
.s{{font-size:17px;color:#555;margin-bottom:6px}} .c{{flex:1;display:flex;align-items:center}} .c svg{{width:100%;height:auto;max-height:410px}}
.f{{font-family:"SF Mono",Menlo,monospace;font-size:13px;color:#666;margin-top:6px}}
.tk{{font-family:"SF Mono",Menlo,monospace;font-size:19px;fill:#6b7280}}
.vl{{font-family:"SF Mono",Menlo,monospace;font-size:22px;font-weight:700}}
.nm{{font-family:"SF Mono",Menlo,monospace;font-size:20px;font-weight:700}}
</style></head><body><div class="card"><div class="k">AI-Econ Lab · AIEL Monitor</div>
<div class="t">{title}</div><div class="s">{sub}</div><div class="c">{svg(d, last, lang == "sv")}</div>
<div class="f">{src}</div></div></body></html>"""
        png = OUT / f"aiel-monitor-brief-{last}12-card-li{'' if lang == 'en' else '-sv'}.png"
        with tempfile.TemporaryDirectory() as td:
            page = Path(td) / "card.html"
            page.write_text(html, encoding="utf-8")
            if png.exists():
                png.unlink()
            proc = subprocess.Popen([CHROME, "--headless", "--disable-gpu", "--hide-scrollbars",
                                     f"--user-data-dir={td}/prof", "--window-size=1200,675",
                                     "--force-device-scale-factor=2", f"--screenshot={png}", page.as_uri()],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(40):
                time.sleep(1)
                if png.exists() and png.stat().st_size > 20000:
                    break
            proc.kill(); proc.wait()
        print("wrote", png)


if __name__ == "__main__":
    main()
