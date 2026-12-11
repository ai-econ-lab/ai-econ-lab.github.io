#!/usr/bin/env python3
"""
AI-Econ Lab — static site builder.

Reads data/*.yaml, renders self-contained HTML into docs/ (what GitHub Pages
serves), and writes sitemap.xml, robots.txt, CNAME and .nojekyll. No template
engine and no third-party deps beyond PyYAML — so it runs the same on your Mac
and in CI. Edit the YAML, run `python3 build.py`, commit, push.
"""
from pathlib import Path
import os, shutil, sys, yaml, html, re, unicodedata, hashlib, datetime, json

ROOT = Path(__file__).parent
DATA = ROOT / "data"
def load(name): return yaml.safe_load((DATA / name).read_text(encoding="utf-8"))

# ── the frozen definition, in ONE place ──────────────────────────────────────
# Five figure footers and two CSV exports each carried their own "frozen v1.2" literal, so a
# re-freeze meant finding all seven and the monitor served a mix until someone did. Twice it
# was missed. Keep the version and its fingerprint here and interpolate; methods.yaml remains
# the citable record, this is only the label the figures wear.
sys.path.insert(0, str(ROOT / "scripts"))
from monitor_root import DEF_VERSION, DEF_FP, DEF_LABEL  # noqa: E402
from labels import MAX_LABEL_CHARS, shorten  # noqa: E402

# ── data freshness ───────────────────────────────────────────────────────────
# The masthead strip carries an UPDATED stamp next to a "● LIVE" badge, so it has
# to mean the DATA, not the prose. It is derived here rather than typed into
# site.yaml, because a hand-maintained date silently drifts behind the content
# (it sat at 2026-07-21 while eight commits of new data landed on the 22nd).
#
# Only the files that actually carry numbers count. Editing a person's title or
# adding a news item is not a data refresh and must not move this date.
DATA_FILES = [
    "monitor.yaml", "cross_country.yaml", "cross_country_adoption.yaml",
    "cross_country_demand.yaml", "swe_adoption.yaml", "swe_adoption_sector.yaml", "demand_by_sector.yaml",
    "outside_it.yaml", "training_offer.yaml",
    "nordic_adoption_size.yaml",
    "daioe_exposure.yaml",
    "entry_level_squeeze.yaml", "working_conditions.yaml", "akavia.yaml",
    "us_adoption_rps.yaml", "population_ai.yaml", "wages.yaml",
    "occupations.yaml", "occupation_tiers.yaml", "barriers.yaml",
    "monthly_demand.yaml", "job_quality.yaml", "governance.yaml",
    "vocabulary.yaml", "capability.yaml", "employment_exposure.yaml",
    "yrkesbarometer_x_daioe.yaml",
]

def data_updated():
    """Date the newest of the numeric data files last CHANGED, as YYYY-MM-DD.

    Uses the git commit date, not the filesystem mtime: a fresh clone or a branch
    switch rewrites every mtime, which would make the site claim a refresh that
    never happened. Falls back to mtime only when git is unavailable (and the
    caller should treat that as a soft signal).

    Note this is 'when the series behind the figures last moved', which is a
    different and weaker claim than 'the data are current as of this date'. The
    per-figure `foot:` vintages carry that stronger claim, source by source.
    """
    import subprocess
    present = [f for f in DATA_FILES if (DATA / f).exists()]
    paths = [f"data/{f}" for f in present]

    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=10, check=True).stdout

    try:
        # docs/ is built locally and committed, so build.py always runs BEFORE the
        # commit that carries the data change. An uncommitted edit to a data file
        # therefore means the data moved today, and git log would report the
        # previous refresh -- always one behind.
        if git("status", "--porcelain", "--", *paths).strip():
            return datetime.date.today().isoformat()
        out = git("log", "-1", "--format=%cs", "--", *paths).strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", out):
            return out
    except Exception:
        pass
    newest = max((DATA / f).stat().st_mtime for f in present)
    return datetime.date.fromtimestamp(newest).isoformat()

DATA_UPDATED = data_updated()

MONTHS = ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")
def display_date(iso):
    """'2026-07-22' -> '22 Jul 2026': day-month-year with the month in letters, the
    unambiguous format for an international audience (the all-caps strip renders it
    22 JUL 2026). ISO stays in machine-readable places; this is for copy humans read."""
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month-1]} {d.year}"
DATA_UPDATED_DISPLAY = display_date(DATA_UPDATED)

def sources_checked():
    """Date the weekly source sweep last RAN, or None if the record is missing.

    A different fact from DATA_UPDATED, and the strip needs both. DATA_UPDATED is when a
    series last MOVED; this is when the sources were last ASKED. They come apart exactly when
    the sweep is working and the world is quiet: on 24 Aug 2026 every source was fetched at
    05:17 UTC, all five refreshers returned ok, the run printed "changed: nothing" because
    none of them had published anything new, and the front page went on saying "DATA UPDATED
    20 Aug 2026 - SOURCES CHECKED WEEKLY". Read together those two clauses say the site is
    four days behind, which is the opposite of what had happened.

    Written by scripts/weekly_refresh.py into the watcher's state file, and only from CI, for
    the reason at CI_OWNS_STATE in refresh_capability.py. Absent is normal and not an error:
    the key does not exist until the first sweep after this was added, and a clone that has
    never run one has nothing to report. The caller falls back to the old, weaker wording.
    """
    f = ROOT / "scripts" / "watch_state.json"
    try:
        v = json.loads(f.read_text(encoding="utf-8")).get("sources_checked")
        return v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None
    except (OSError, json.JSONDecodeError):
        return None

SOURCES_CHECKED = sources_checked()
# "WEEKLY" is the honest fallback: it is what the strip claimed before the date existed, and
# it stays true whether or not this particular checkout has a record of the last sweep.
SOURCES_CHECKED_DISPLAY = display_date(SOURCES_CHECKED) if SOURCES_CHECKED else "WEEKLY"

SITE     = load("site.yaml")
PAPERS   = load("papers.yaml")
PEOPLE   = load("people.yaml")
MONITOR  = load("monitor.yaml")
DAIOE    = load("daioe.yaml")
SEMINARS = load("seminars.yaml")
DAIOE_EXP = load("daioe_exposure.yaml")
NEWS     = load("news.yaml")
WAGES    = load("wages.yaml")
OCCUP    = load("occupations.yaml")
OUTIT    = load("outside_it.yaml")       # AI demand outside IT (scripts/refresh_outside_it.py, 4 Dec 2026)
TRAIN    = load("training_offer.yaml")   # training offered in ads by DAIOE fifth (scripts/refresh_training_offer.py, 5 Dec 2026)
# Sweden-Norway panel (scripts/refresh_nordic_panel.py; release January 2027, ML 4 Dec 2026). The yaml
# exists only once monitor.yaml says `nordic_panel: {release: true}`; before that the block is absent,
# unless AIEL_NORDIC_PREVIEW names the private preview file for a LOCAL build (never commit docs/ then).
_np = DATA / "nordic_panel.yaml"
if not _np.exists() and os.environ.get("AIEL_NORDIC_PREVIEW"):
    _np = Path(os.environ["AIEL_NORDIC_PREVIEW"])
SENO = yaml.safe_load(_np.read_text(encoding="utf-8")) if _np.exists() else None
OCCTIER  = load("occupation_tiers.yaml")
MONTHLY  = load("monthly_demand.yaml")
# The trend is generated (scripts/refresh_trend.py) rather than typed into monitor.yaml,
# and it carries the definition it was built from. See that script for why.
TREND    = load("trend.yaml")
SAMEM    = load("washing_samemonths.yaml")   # Jan-Jun vs same months a year earlier (brief 2026-10)

JOBQ     = load("job_quality.yaml")
EMPEXP   = load("employment_exposure.yaml")
YBX      = load("yrkesbarometer_x_daioe.yaml")   # Arbetsförmedlingen's assessments by exposure (ML, 9 Dec 2026)
BLSX     = load("bls_projections_x_daioe.yaml")    # BLS ten-year projections by exposure, US counterpart (ML, 11 Dec 2026)
GOV      = load("governance.yaml")
VOCAB    = load("vocabulary.yaml")
BARRIERS = load("barriers.yaml")
CROSS    = load("cross_country.yaml")
ADOPT    = load("cross_country_adoption.yaml")
DEMAND   = load("cross_country_demand.yaml")
WORKCOND = load("working_conditions.yaml")

# ── the live window, and whether it is still live ────────────────────────────
# data/livewindow.yaml is written by scripts/refresh_livewindow.py from the JobStream store
# and is the preferred source. monitor.yaml's block is the fallback and the last figures that
# were placed by hand; it carries the framing prose either way.
#
# THE BADGE IS DERIVED, because the alternative was tested and failed. site.yaml carried a
# literal "● LIVE" and monitor.yaml a hand-typed `asof`, and on 17 Aug 2026 the site showed
# "● LIVE" beside a window stamped five days earlier, while the daily poll had ingested ads
# every one of those days. Both statements were separately defensible and the pair was not.
# A badge that cannot go out means nothing when it is on.
LIVEWINDOW = dict(MONITOR.get("livewindow") or {})
try:
    LIVEWINDOW.update(load("livewindow.yaml") or {})
except FileNotFoundError:
    pass

def _livewindow_age():
    """Days since the live window's as-of date, or None if it cannot be read."""
    iso = LIVEWINDOW.get("asof_iso")
    try:
        d = (datetime.date.fromisoformat(str(iso)) if iso
             else datetime.datetime.strptime(LIVEWINDOW["asof"], "%d %b %Y").date())
    except (KeyError, ValueError, TypeError):
        return None
    return (datetime.date.today() - d).days

LIVEWINDOW_AGE = _livewindow_age()
# Two days: the poll runs daily at 04:17 UTC and JobStream publishes on the day, so a window
# one day behind is normal operation and two is a single missed run. Three means the feed,
# the emit step or the push has been down since before yesterday, which is a fact about the
# site and not about the labour market.
LIVE_OK = LIVEWINDOW_AGE is not None and LIVEWINDOW_AGE <= 2
# The strip carries THREE clocks and they legitimately differ: the weekly source sweep, the
# date a stamped series last moved, and the daily job-ads window. Until 27 Aug 2026 only the
# first two were dated and the fastest showed as a bare "● LIVE", so a reader comparing
# "SOURCES CHECKED 24 Aug · SERIES LAST MOVED 25 Aug" against today's date saw a site three
# days stale and had nothing on the strip to correct the impression. Magnus read it exactly
# that way twice: on 24 Aug, which is why SOURCES CHECKED gained a date at all, and again on
# 27 Aug, when both dated clocks were correct and the undated one was the current one.
# Dating the badge closes the class rather than the instance: every clock on the strip now
# says when it last moved, so no pair of them can imply staleness the third disproves.
_LW_ASOF = str(LIVEWINDOW.get("asof") or "").strip()
_LW_SUFFIX = f" {_LW_ASOF}" if _LW_ASOF else ""
LIVE_STATUS = (f'<span class="lv">● LIVE FEED{_LW_SUFFIX} · PUBLIC + PARTNER DATA</span>' if LIVE_OK else
               f'<span class="lv stale">◌ FEED DELAYED · WINDOW{_LW_SUFFIX} · PUBLIC + PARTNER DATA</span>')

# Every count the site states about its own corpus and coverage, derived from the file that
# holds it. Typed counts cannot contradict their data anywhere a build can notice, which is
# how the monthly series came to say 16,113,466 while the masthead said 8.1M (13 Aug 2026).
DISTINCT_ADS = f"{MONTHLY['meta']['total_ads'] / 1e6:.1f}M"
RECORD_ADS   = f"{MONTHLY['meta']['total_records'] / 1e6:.1f}M"
# The archive's last month, for caveat prose that names it (monitor.yaml placeholders
# {archive_month} and {archive_quarters}). Typed as "June" and "Q1–Q2" until 8 Oct 2026, when
# 2026-Q3 arrived and both would have gone stale without anyone noticing.
_ARCH_M = int(str(MONTHLY["meta"]["last"])[5:7])
ARCHIVE_MONTH = ["January", "February", "March", "April", "May", "June", "July", "August",
                 "September", "October", "November", "December"][_ARCH_M - 1]
ARCHIVE_QUARTERS = "Q1" if _ARCH_M <= 3 else f"Q1–Q{(_ARCH_M + 2) // 3}"


def fill_placeholders(t):
    return (str(t).replace("{records_m}", RECORD_ADS[:-1]).replace("{distinct_m}", DISTINCT_ADS[:-1])
            .replace("{archive_month}", ARCHIVE_MONTH).replace("{archive_quarters}", ARCHIVE_QUARTERS))
N_COUNTRIES  = CROSS['meta']['n_countries']
# The occupation explorer plots assets/daioe_occupations.json, so the count comes from there.
# Built by scripts/build_daioe_occupations.py from the published DAIOE release.
DAIOE_OCC = json.loads((ROOT / 'assets' / 'daioe_occupations.json').read_text(encoding='utf-8'))
N_OCCUPATIONS = DAIOE_OCC['sets']['isco']['n']
N_OCC_SSYK = DAIOE_OCC['sets']['ssyk']['n']

AKAVIA   = load("akavia.yaml")
RELATED  = load("related_research.yaml")
METHODS  = load("methods.yaml")
# AISCAF cluster items for the Monitor and the brief (14 Oct 2026); credit rules in the file.
CLUSTER  = load("cluster.yaml")
# The AI Sweden function: ready but OFF until the consortium is signed (see the file).
FUNCTION = load("function.yaml")
CAPABILITY = (load("capability.yaml") if (DATA / "capability.yaml").exists()
              else MONITOR["capability"])
ELS      = load("entry_level_squeeze.yaml")
SWEAD    = load("swe_adoption.yaml")
SWESEC   = load("swe_adoption_sector.yaml")   # sibling cut: same table, by industry
DEMSEC   = load("demand_by_sector.yaml")      # OUR ad series on SCB's industry groups
NORDSZ   = load("nordic_adoption_size.yaml")  # the one depth cut that goes Nordic
USRPS    = load("us_adoption_rps.yaml")
POPAI    = load("population_ai.yaml")
YR       = load("year_review.yaml")         # December brief: the year in review (generated)
# The occupation-search data lives in assets/daioe_occupations.json and is fetched at runtime
# (see app.js occSearch), so it is NOT embedded here. It auto-tracks the latest DAIOE year.

OUT = ROOT / SITE["build"]["out"]
BASE = SITE["brand"]["base_url"].rstrip("/")
h = lambda s: html.escape(str(s), quote=True)   # escape plain-text (titles, names)

def num_html(s):
    """Escape a tile's headline value, keeping only the one bit of markup it may carry.

    Tile values follow a presentational convention: a <span> wraps the unit, so
    "30<span>% of human level</span>" sets the unit smaller than the figure. Everything else
    in the string is data, and capability.yaml is written by refresh_capability.py out of
    external APIs, so it cannot be trusted to be markup-safe.

    The two failure modes are symmetric and both have shipped. Emitting num raw, as the
    overview and monitor tiles did, makes an API field an injection path. Escaping it
    wholesale, as the capability tiles did, printed "30<span>% of human level</span>" on the
    public page as literal text. So: escape everything, then restore the span wrapper alone.
    """
    return (h(s).replace("&lt;span&gt;", "<span>").replace("&lt;/span&gt;", "</span>"))

# Prose helper: escape text but turn [label](url) into a link (for about paragraphs etc.).
_MDLINK = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')
def linkify(s):
    out, i = [], 0
    for m in _MDLINK.finditer(s):
        out.append(h(s[i:m.start()]))
        out.append(f'<a href="{h(m.group(2))}">{h(m.group(1))}</a>')
        i = m.end()
    out.append(h(s[i:]))
    return "".join(out)

# Anti-spam e-mail: return (user, domain, obfuscated-display). Rendered with data-attrs;
# app.js assembles a real mailto at runtime so scrapers never see a live address.
def email_bits(addr):
    u, d = addr.split("@")
    return u, d, f'{u} (at) {d.replace(".", " (dot) ")}'

def assetv(rel):   # cache-busting token for a file under the repo root
    p = ROOT / rel
    return hashlib.md5(p.read_bytes()).hexdigest()[:8] if p.exists() else "0"

# ── shared chrome ────────────────────────────────────────────────────────────
def sheet_pair(label="The whole picture, 2 pages (PDF)"):
    """The two-page sheet, with the language as a subordinate choice.

    Two failed designs are worth recording, because both got the hierarchy wrong.

    First, Lydia's review asked for the Swedish edition to be reachable from both "whole
    picture" buttons, and it was: as a second ghost button reading "svenska (PDF)". Two
    adjacent buttons of equal weight read as two different downloads, so the Swedish edition
    looked like an afterthought bolted onto the English one.

    Second, a segmented English/Swedish control fixed that and broke something worse. It made
    the LANGUAGE PICKER the prominent object and demoted the sheet itself to small grey label
    text, so the page shouted the least interesting decision on it. Magnus, 12 Aug: "the whole
    picture is super important but is like hidden while English and Svenska is really large".

    The sheet is the offer, so the sheet is the button. The language is a detail, so it is
    small text beneath, with the current one marked and not a link. "Swedish", not "Svenska":
    this is an English page, the same rule that governs the occupation names.
    """
    return (f'<span class="sheet">'
            f'<a class="btn ghost" href="/aiel-monitor-onepager.pdf">{label} →</a>'
            f'<span class="sheetlang"><a href="/aiel-monitor-onepager.pdf" aria-current="page">English</a>'
            f' · <a href="/aiel-monitor-onepager-sv.pdf">Swedish</a></span>'
            f'</span>')


def masthead(active):
    b = SITE["brand"]
    items = ""
    for n in SITE["nav"]:
        cur = ' aria-current="page"' if (not n.get("cta") and n["href"] == active) else ""
        cls = ' class="cta"' if n.get("cta") else ""
        items += f'<a href="{n["href"]}"{cls}{cur}>{h(n["label"]).replace("&gt;",">")}</a>'
    # Plain substitution, not str.format: the strip is hand-authored HTML and a
    # stray brace in a future entry must not raise.
    # {distinct_ads} is substituted from monthly_demand.yaml, the series that actually counts
    # them. It was typed as "8.1M" until 13 Aug 2026, when the figure beside it on the Monitor
    # page read 16,113,466: the monthly file had been built from a duplicate-poisoned CSV, and
    # nothing could notice, because the two numbers had no common source. A headline count that
    # is typed cannot disagree with its own data loudly enough to be heard.
    reg = "".join(
        f'<span>{s.replace("{data_updated}", DATA_UPDATED_DISPLAY).replace("{distinct_ads}", DISTINCT_ADS)
                    .replace("{sources_checked}", SOURCES_CHECKED_DISPLAY)
                    .replace("{n_countries}", str(N_COUNTRIES)).replace("{live_status}", LIVE_STATUS)}</span>'
        for s in SITE["registration"])
    return f"""<div class="mast"><div class="wrap"><div class="mastbar">
  <a class="brand" href="/"><span class="plaque"><b>{h(b['monogram'])}</b></span>
    <span class="brandtext"><b>{h(b['name'])}</b><small>{h(b['tagline'])}</small></span></a>
  <nav class="top">{items}</nav>
  <button class="tbtn" id="themebtn" aria-label="Toggle colour theme">◐ Theme</button>
</div></div><div class="regstrip"><div class="wrap"><div class="reg">{reg}</div></div></div></div>"""

def footer():
    cols = ""
    for c in SITE["footer"]["columns"]:
        ls = "".join(f'<a href="{l["href"]}">{h(l["label"])}</a>' for l in c["links"])
        cols += f'<div><h4>{h(c["title"])}</h4>{ls}</div>'
    b = SITE["brand"]
    return f"""<footer><div class="wrap"><div class="foot">
  <div><a class="brand" href="/" style="color:var(--navy-ink);margin-bottom:14px">
    <span class="plaque"><b>{h(b['monogram'])}</b></span>
    <span class="brandtext"><b style="color:#fff">{h(b['name'])}</b><small>{h(b['tagline'])}</small></span></a>
    <p>{h(b['description'])}</p></div>
  {cols}
  <div><h4>Contact</h4><a href="/about/#contact">Contact &amp; visit →</a></div>
</div><div class="footend">
  <span>© 2026 {h(b['name'])} · Örebro University &amp; RATIO</span>
  <span>PUBLIC DATA · MONITOR PROTOTYPE · CITE THE VERSION AND DATE</span>
</div></div></footer>"""

def shell(title, desc, path, body, jsonld="", need_chart=False, lang="en"):
    canonical = BASE + path
    trend_js = ""
    if need_chart:
        t = TREND["trend"]
        trend_js = (f'<script>window.AIEL_TREND={{years:{t["years"]},values:{t["values"]},'
                    f'floor:{t.get("floor_values", [])},ceiling:{t["ceiling_values"]},'
                    f'provisionalFrom:{t["provisionalFrom"]},ymax:{t["ymax"]},yticks:{t["yticks"]}}};</script>')
    ld = f'<script type="application/ld+json">{jsonld}</script>' if jsonld else ""
    return f"""<!doctype html><html lang="{lang}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)}</title>
<meta name="description" content="{h(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website"><meta property="og:title" content="{h(title)}">
<meta property="og:description" content="{h(desc)}"><meta property="og:url" content="{canonical}">
<meta property="og:site_name" content="{h(SITE['brand']['name'])}">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/assets/styles.css?v={assetv('assets/styles.css')}">{ld}
</head><body>
<a class="skip" href="#main">Skip to content</a>
{masthead(path)}
<main id="main">{body}</main>
{footer()}
<div class="tip" id="tip"></div>
{trend_js}<script src="/assets/app.js?v={assetv('assets/app.js')}"></script>
</body></html>"""

# ── JSON-LD ──────────────────────────────────────────────────────────────────
import json
def org_ld():
    b = SITE["brand"]
    return json.dumps({"@context":"https://schema.org","@type":"Organization","name":b["name"],
        "url":BASE,"description":b["description"],
        "parentOrganization":{"@type":"CollegeOrUniversity","name":"Örebro University"}}, ensure_ascii=False)

def dataset_ld():
    return json.dumps({"@context":"https://schema.org","@type":"Dataset","name":"AI in Demand",
        "description":MONITOR["lede"],"license":"https://creativecommons.org/publicdomain/zero/1.0/",
        "creator":{"@type":"Organization","name":SITE["brand"]["name"]},
        "isAccessibleForFree":True,"temporalCoverage":"2006/2026",
        "spatialCoverage":"Sweden","url":BASE+"/monitor/"}, ensure_ascii=False)

def daioe_ld():
    return json.dumps({"@context":"https://schema.org","@type":"Dataset","name":"DAIOE — data-driven AI Occupational Exposure",
        "description":DAIOE["lede"],"license":"https://creativecommons.org/licenses/by/4.0/",
        "creator":{"@type":"Organization","name":SITE["brand"]["name"]},"isAccessibleForFree":True,
        # encodingFormat is required on a DataDownload and was missing, which Search Console
        # reported on 16 Aug 2026. The repository publishes each vintage in three formats, so
        # all three are declared rather than guessing at one. contentUrl is the repository
        # landing page, which is where a human starts; the formats say what they will find.
        # Pinned to the Zenodo deposit (23 Nov 2026), not resources[0]: the first resource is now
        # the simple CSVs on GitHub, for people, while search engines should get the citable DOI.
        "distribution":{"@type":"DataDownload","contentUrl":next(r["href"] for r in DAIOE["resources"] if "zenodo" in r["href"]),
                        "encodingFormat":["text/csv",
                                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                          "application/x-stata-dta"]},
        "url":BASE+"/daioe/"}, ensure_ascii=False)

def people_ld():
    ppl = [{"@type":"Person","name":m["name"],"jobTitle":m["role"],
            **({"url":m["url"]} if m.get("url") else {})}
           for g in PEOPLE["groups"] for m in g["members"]]
    return json.dumps({"@context":"https://schema.org","@type":"ItemList",
        "itemListElement":[{"@type":"ListItem","position":i+1,"item":p} for i,p in enumerate(ppl)]},
        ensure_ascii=False)

# ── pages ────────────────────────────────────────────────────────────────────
def home():
    b, m = SITE["brand"], MONITOR
    affils = "".join(f"<span>{h(a)}</span>" for a in SITE["affiliations"])
    tiles = ""
    for t in m["tiles"]:
        cls = f' {t["cls"]}' if t["cls"] else ""
        tiles += (f'<div class="tile{cls}"><div class="stripe"></div>'
                  f'<div class="num">{num_html(t["num"])}</div><div class="lab">{h(t["lab"])}</div>'
                  f'<div class="foot">{h(t["foot"])}</div></div>')
    body = f"""<div class="wrap"><div class="hero"><div class="herogrid">
  <div>
    <div class="eyebrow"><span class="dot"></span> A multi-country, multi-disciplinary lab on the economics of AI</div>
    <h1 class="title">We study how <em>artificial intelligence</em> is reshaping the world of work.</h1>
    <!-- NOT "part of AISCAF" and NOT "contributing to" it. The lab was founded in 2019 and the
         cluster began in September 2025, so "part of" implies the cluster came first and that
         the lab sits inside it; "contributing to" errs the other way, putting the lab outside
         and hiding that the cluster funds Lydia, Yifan and part of Magnus's time. State the two
         facts and the date instead, and let no preposition carry what it cannot.
         NOTE the seminar series is a different case: it IS formally part of AISCAF from autumn
         2025, and the events page and seminars.yaml say so correctly. Do not "harmonise" those
         to match this. -->
    <p class="lede">An economics-led, multi-disciplinary research lab at Örebro University and RATIO,
      founded in 2019. Örebro is a node of <a href="https://www.aiscaf.se/w/ac/">AISCAF</a>,
      the <a href="https://wasp-hs.org">WASP-HS</a> research cluster.
      We combine administrative registers from
      several European countries with job advertisements, surveys and public cross-country data.
      The <b>AIEL Monitor</b> is where
      part of that work becomes public: open indicators on AI and work across countries, with Sweden
      in depth, updated as the data arrive.</p>
    <div class="cta-row"><a class="btn primary" href="/monitor/">Open the Monitor →</a>
      {sheet_pair()}</div>
    <div class="cta-row"><a class="btn ghost" href="/monitor/methods/">How we measure it</a></div>
    <div class="affil">{affils}</div>
  </div>
  {hero_exposure_panel("/monitor/#method", "/monitor/#exposure")}
</div></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">What the lab is</p>
  <h2 class="sec">A research lab first.</h2>
  <p class="secintro">The monitor is our measurement infrastructure made public: the same data and measures our
    own research runs on. We work across countries on public data and international comparisons, and, rarely for
    any lab, on linked employer–employee register data in several of them: deepest in Sweden, reaching Denmark,
    Portugal and Germany, and expanding to more. Economists work alongside sociologists, business scholars and computer
    scientists, because a labour market changed by AI cannot be read from one discipline or one country alone.</p>
  <div class="pillars">
    <div class="pillar"><div class="n">01 · DATA</div><h3>Register-grade evidence</h3>
      <p>Linked employer–employee register data at population scale in Sweden: annual, with 4-digit occupations
        (LISA), and monthly individual employment (AGI); plus comparable access in a handful of other countries.
        Rare reach, paired with {DISTINCT_ADS} distinct public job ads ({RECORD_ADS} ad records).</p></div>
    <div class="pillar"><div class="n">02 · REACH</div><h3>Multi-country</h3>
      <p>Register-level in Sweden, Denmark, Portugal and Germany, with more countries planned; 30-plus via EU-LFS
        and international job-ad data for external validity.</p></div>
    <div class="pillar"><div class="n">03 · LENS</div><h3>Multi-disciplinary</h3>
      <p>Economics, sociology, business administration and computer science, partly through the
        <a href="https://wasp-hs.org">WASP-HS</a> cluster <a href="https://www.aiscaf.se/w/ac/">AISCAF</a>,
        co-led with Uppsala and Stockholm.</p></div>
    <div class="pillar"><div class="n">04 · OUTPUT</div><h3>Open public goods</h3>
      <p>Peer-reviewed research, plus citable, versioned public tools: the AIEL Monitor and the DAIOE
        exposure measure and Explorer.</p></div>
  </div>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Flagship · The AIEL Monitor</p>
  <h2 class="sec">Sweden, in depth: four things the live job-ad data show.</h2>
  <p class="secintro">One of the monitor's country cuts, read from Sweden's public job-ad stream (JobTech / Platsbanken).
    Every figure is measured from the ad text with a versioned, citable term list. Where something is not yet
    measured, we say so.</p>
  <div style="margin-top:22px">{sweden_trend_panel("/monitor/#method", "AI in Demand · share of Swedish job ads")}</div>
  <div class="tiles">{tiles}</div>
  <div class="two">
    <div class="prod"><div class="tag">The Monitor · public data</div><h3>The AI-Econ Lab Monitor</h3>
      <p>How AI shows up in the labour market: AI in Demand (live), the Occupations Explorer (live), AI exposure across countries (live), and
        modules on adoption, augmentation and barriers in development.</p>
      <a class="go" href="/monitor/">Open the monitor →</a></div>
    <div class="prod"><div class="tag">The measure · open &amp; versioned</div><h3>DAIOE</h3>
      <p>Our data-driven AI Occupational Exposure measure, published openly and mapped across SOC / ISCO / SSYK so
        others can join it onto their own data.</p>
      <a class="go" href="/daioe/">Explore DAIOE →</a></div>
  </div>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Research</p><h2 class="sec">Selected recent work.</h2>
  <div class="rows">{research_rows(limit=4)}</div>
  <p style="margin-top:20px"><a class="mono" style="font-size:12.5px" href="/research/">All {paper_count()} papers →</a></p>
</section></div></div>"""
    return shell(f"{b['name']} · measuring AI and the future of work", b["description"], "/",
                 body, jsonld=org_ld(), need_chart=True)

def paper_row(p, detail):
    primary = p["links"][0]["url"] if p.get("links") else ""
    title = h(p["title"])
    if primary: title = f'<a href="{primary}" style="color:inherit">{title}</a>'
    bcls = " pub" if p in PAPERS["published"] else ""
    tag = h(p["venue"]) if p.get("venue") else "Working paper"
    det = ""
    if detail and (p.get("abstract") or p.get("coverage") or p.get("links")):
        parts = ""
        if p.get("abstract"):
            parts += f'<p class="pab">{h(p["abstract"])}</p>'
        if p.get("coverage"):
            covs = ""
            for c in p["coverage"]:
                nm = c["name"] if isinstance(c, dict) else c
                if isinstance(c, dict) and c.get("url"):
                    covs += f'<a class="lchip" href="{c["url"]}">{h(nm)}</a>'
                else:
                    covs += f'<span class="lchip nolink">{h(nm)}</span>'
            parts += f'<p class="pmeta2"><span class="lbl">In the media</span> {covs}</p>'
        if p.get("links"):
            chips = "".join(f'<a class="lchip" href="{l["url"]}">{h(l["label"])}</a>' for l in p["links"])
            parts += f'<p class="plinks"><span class="lbl">Versions &amp; links</span> {chips}</p>'
        det = f'<details class="pdetail"><summary>Details</summary><div class="pbody">{parts}</div></details>'
    return (f'<div class="rrow"><span class="yr tnum">{h(p["year"])}</span>'
            f'<span><span class="rt">{title}</span><span class="ra">{h(p["authors"])}</span>{det}</span>'
            f'<span class="badge{bcls}">{tag}</span></div>')

def research_rows(limit=None, detail=False):
    if limit:
        merged = (PAPERS["published"] + PAPERS["working"])[:limit]
        return "".join(paper_row(p, detail) for p in merged)
    out = ""
    for gname, items in [("Published", PAPERS["published"]), ("Working papers & in review", PAPERS["working"])]:
        out += f'<div class="grouphdr">{h(gname)}</div>' + "".join(paper_row(p, detail) for p in items)
    return out

def paper_count(): return len(PAPERS["published"]) + len(PAPERS["working"])

def research():
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">Research</p><h2 class="sec">Papers &amp; publications</h2>
  <p class="secintro">Peer-reviewed articles and working papers from the lab and its network. Data-driven measures,
    causal identification, and register-grade evidence on AI and work.</p></div></div>
<div class="wrap"><section style="padding-top:8px"><div class="rows">{research_rows(detail=True)}</div></section></div>"""
    return shell(f"Research · {SITE['brand']['name']}",
                 "Peer-reviewed articles and working papers on AI and the labour market.",
                 "/research/", body)

def initials(name):
    parts = [p for p in name.replace("-", " ").split() if p]
    return (parts[0][0] + parts[-1][0]).upper() if len(parts) >= 2 else name[:2].upper()

def pslug(name):
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().replace("ø", "o")
    return re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")

def photo_for(name):
    """Auto-detect assets/people/<slug>.<ext>; drop a correctly named file and it appears.
    Appends ?v=<hash> so browsers refetch when a photo's content changes (no stale cache)."""
    for ext in ("jpg", "jpeg", "png", "webp"):
        p = ROOT / "assets" / "people" / f"{pslug(name)}.{ext}"
        if p.exists():
            v = hashlib.md5(p.read_bytes()).hexdigest()[:8]
            return f"{pslug(name)}.{ext}?v={v}"
    return None

def person_card(m):
    photo = m.get("photo") or photo_for(m["name"])
    if photo:
        avatar = f'<img class="avatar" src="/assets/people/{photo}" alt="{h(m["name"])}" loading="lazy" width="52" height="52">'
    else:
        avatar = f'<span class="avatar mono" aria-hidden="true">{h(initials(m["name"]))}</span>'
    role = f'<div class="role">{h(m["role"])}</div>' if m.get("role") else ""
    link = f'<a class="pl" href="{m["url"]}">Profile →</a>' if m.get("url") else ""
    bio = (f'<details class="bio"><summary>Read more</summary><p>{h(m["bio"])}</p></details>'
           if m.get("bio") else "")
    return (f'<div class="person">{avatar}<div class="pmeta"><h3>{h(m["name"])}</h3>{role}'
            f'<div class="aff">{h(m["aff"])}</div>{bio}{link}</div></div>')

def people():
    blocks = ""
    for g in PEOPLE["groups"]:
        cards = "".join(person_card(m) for m in g["members"])
        blocks += f'<div class="grouphdr">{h(g["name"])}</div><div class="people">{cards}</div>'
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">People</p><h2 class="sec">The lab &amp; its network</h2>
  <p class="secintro">Economists, statisticians, computer scientists and business scholars across Sweden, Denmark,
    Portugal, Germany and Switzerland. Select any name to read more.</p></div></div>
<div class="wrap"><section style="padding-top:8px">{blocks}</section></div>"""
    return shell(f"People · {SITE['brand']['name']}",
                 "The AI-Econ Lab team and its international, multi-disciplinary network.",
                 "/people/", body, jsonld=people_ld())

def exposure_bars(items, cls):
    mx = DAIOE_EXP["most"][0]["score"]
    out = ""
    for it in items:
        w = max(4, it["score"] / mx * 100)
        out += (f'<div class="exprow"><span class="expocc">{h(it["occ"])}</span>'
                f'<span class="expval tnum">{it["score"]:.2f}</span>'
                f'<div class="expbarwrap"><div class="expbar {cls}" style="width:{w:.1f}%"></div></div></div>')
    return out

def daioe():
    # The PURE measure. The interactive Explorer lives under the Monitor (it consumes DAIOE + SCB).
    d = DAIOE
    res = "".join(f'<li><a href="{r["href"]}">{h(r["label"])}</a> <span class="mono">· {h(r["note"])}</span></li>'
                  for r in d["resources"])
    faq = "".join(f'<details class="faq"><summary>{h(q["q"])}</summary><p>{h(q["a"])}</p></details>'
                  for q in d.get("faq", []))
    most = exposure_bars(DAIOE_EXP["most"], "hi")
    least = exposure_bars(list(reversed(DAIOE_EXP["least"])), "lo")
    body = f"""<div class="wrap"><div class="hero" style="padding-bottom:6px"><div>
  <div class="eyebrow"><span class="dot"></span> {h(d['tagline'])}</div>
  <h1 class="title" style="max-width:16ch">{h(d['headline'])}: how exposed is each job to AI?</h1>
  <p class="lede" style="max-width:60ch">{h(d['lede'])}</p>
  <p class="mono" style="margin:26px 0 0;font-size:var(--fs-sec)">Download the {DAIOE_OCC['year']} scores, one CSV per classification:</p>
  <div class="cta-row" style="margin-top:10px">{daioe_dl_buttons()}</div>
  <p class="mono" style="margin:10px 0 0;font-size:var(--fs-sec)">Seven columns: generative AI and all AI, each with its percentile.
    <a href="{d['resources'][0]['href']}">All years 2012–2025, the full release and code →</a></p>
  <div class="cta-row" style="margin-top:18px"><a class="btn ghost" href="/monitor/#occupations-explorer">See it applied in the Monitor</a></div>
</div></div></div>

<div class="rule" id="find"><div class="wrap"><section>
  <p class="kicker">How exposed is your job?</p>
  <h2 class="sec">Find your occupation.</h2>
  <p class="secintro">Search {N_OCCUPATIONS} occupations in English (ISCO-08, the international classification) or
    {N_OCC_SSYK} in Swedish (SSYK 2012), and see where each sits among all occupations in {DAIOE_OCC['year']}.
    <a class="mono" style="font-size:12px;white-space:nowrap" href="https://www.zeit.de/wirtschaft/2026-05/automatisierungsrisiko-arbeitnehmer-ki-arbeitsmarkt-bedrohung">As featured in Die Zeit ↗</a></p>
  <div class="occtool" data-measure="genai">
    <div class="occmeasure">
      <span class="occmlab" id="occmlab">Exposure to</span>
      <div class="occseg" role="radiogroup" aria-labelledby="occmlab">
        <button type="button" role="radio" class="occsegbtn" data-m="genai" aria-checked="true"><span class="occsw"></span>Generative AI</button>
        <button type="button" role="radio" class="occsegbtn" data-m="allapps" aria-checked="false"><span class="occsw"></span>All AI</button>
      </div>
    </div>
    <p class="occdef" id="occdef">{h(DAIOE_OCC['measures']['genai']['def'])}</p>
    <div class="occsearchbox">
      <input id="occsearch" type="search" autocomplete="off" spellcheck="false" role="combobox"
        aria-autocomplete="list" aria-expanded="false" aria-controls="occsugg" aria-describedby="occdef"
        aria-label="Search for an occupation, in English or Swedish"
        placeholder="Your occupation, e.g. nurse, economist, lärare…">
      <div id="occsugg" class="occsugg" role="listbox" aria-label="Matching occupations"></div>
    </div>
    <div class="occchips" id="occchips" aria-label="Examples"></div>
    <div id="occresult" class="occresult" aria-live="polite"></div>
    <noscript><p class="occsent">The lookup needs JavaScript. The full scores are in the
      <a href="{DAIOE['resources'][0]['href']}">published data</a>.</p></noscript>
  </div>
  <p class="prov" style="margin-top:14px">Source: DAIOE v{DAIOE_OCC['version']}, {DAIOE_OCC['year']} vintage,
    <a href="https://doi.org/{DAIOE_OCC['doi']}">doi:{DAIOE_OCC['doi']}</a>. Exposure measures how far AI capabilities
    overlap with the abilities an occupation uses. It is not a forecast of job loss: exposed work can be
    complemented by AI as well as replaced.</p>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">The whole landscape · generative AI, {DAIOE_EXP['year']}</p>
  <h2 class="sec">Every occupation, placed by its exposure.</h2>
  <div class="scrolly">
    <div class="scrolly-chart">
      <svg id="beeswarm" viewBox="0 0 760 340" role="img" aria-label="Beeswarm of about {N_OCCUPATIONS} occupations by generative-AI exposure"></svg>
      <div class="beeaxis"><span>← less exposed</span><span>more exposed →</span></div>
    </div>
    <div class="scrolly-steps">
      <div class="step" data-hl="all"><p>Roughly {N_OCCUPATIONS} occupations, each a dot, placed left to right by how exposed they are to generative AI. Hover any dot to name it.</p></div>
      <div class="step" data-hl="hi"><p><b>The exposed end is desk work.</b> Writers, programmers, analysts, marketers and, yes, economists cluster on the right.</p></div>
      <div class="step" data-hl="lo"><p><b>The other end is hands and bodies.</b> Care, craft, construction, cleaning and farming sit on the left, where generative AI reaches least.</p></div>
      <div class="step" data-hl="hi"><p><b>It cuts against intuition.</b> The more schooling a job needs, the more exposed it tends to be. Exposure is not replacement, but the pattern is stark.</p></div>
    </div>
  </div>
  <p class="prov" style="margin-top:8px">Source: DAIOE v{DAIOE_EXP['year']} · ISCO-08. Look up your own job in the search above.</p>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">The named extremes · generative AI, {DAIOE_EXP['year']}</p>
  <h2 class="sec">Where generative AI reaches, and where it doesn't.</h2>
  <p class="secintro">DAIOE's generative-AI exposure across roughly {N_OCCUPATIONS} occupations. Writers, marketers, programmers
    and, yes, economists sit at the very top; hands-on manual, craft and outdoor work sits at the bottom.</p>
  <div class="expgrid">
    <div><div class="exphead"><span class="dotc hi"></span>Most exposed to generative AI</div>
      <div class="expbars">{most}</div></div>
    <div><div class="exphead"><span class="dotc lo"></span>Least exposed</div>
      <div class="expbars">{least}</div></div>
  </div>
  {figfooter("daioe_most_least.csv", f"DAIOE generative-AI composite (g2gen) v{DAIOE_EXP['year']} · ISCO-08", next_up="with the DAIOE v2026 release", cite=f"2025 vintage, generative-AI composite (daioe_g2gen), ISCO-08, file vintage-2025/daioe_isco08")}
  <p class="prov" style="margin-top:16px">Source: DAIOE v{DAIOE_EXP['year']} · ISCO-08 · higher score = more exposed.
    Explore every occupation in the <a href="/monitor/#occupations-explorer">Occupations Explorer</a>.</p>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">The measure</p>
  <h2 class="sec">Data-driven, not expert-guessed.</h2>
  <p class="secintro">DAIOE scores each occupation's exposure to AI from data, and publishes those scores openly and with
    versions, mapped across the US (SOC), international (ISCO) and Swedish (SSYK) classifications, so others can join
    it straight onto their own data.</p>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Use it in your own work</p>
  <h2 class="sec">Open data &amp; crosswalks.</h2>
  <ul class="reslist">{res}</ul>
  <p class="secintro" style="margin-top:18px">Introduced and validated in the working paper
    &ldquo;{h(d['paper']['title'])}&rdquo;. See <a href="/research/">Research</a>.</p>
</section></div></div>

<div class="rule" id="faq"><div class="wrap"><section>
  <p class="kicker">FAQ</p>
  <h2 class="sec">What DAIOE is, and isn't.</h2>
  <div class="faqlist">{faq}</div>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">See it live</p>
  <h2 class="sec">DAIOE in the Monitor.</h2>
  <p class="secintro">The <a href="/monitor/#occupations-explorer">Occupations Explorer</a>, part of the AIEL Monitor, sets
    Swedish employment by occupation against DAIOE exposure levels, in yearly and monthly views.</p>
</section></div></div>"""
    return shell(f"DAIOE · data-driven AI occupational exposure · {SITE['brand']['name']}",
                 "DAIOE: the lab's open, data-driven measure of occupational AI exposure, mapped across SOC / ISCO / SSYK.",
                 "/daioe/", body, jsonld=daioe_ld())

def events():
    s = SEMINARS; ser = s["series"]
    fmt = "".join(f"<li>{h(x)}</li>" for x in ser["format"])
    def surname(name): return name.split("&")[0].strip().split()[-1] if name and name != "TBD" else name
    # Three optional keys, all added for the 11 Sep 2026 seminar and all absent-by-default:
    # coauthors (the presenter is rarely the only author), abstract (folded away, so a long
    # one cannot push the next seminar off the screen) and a Slides link, which is a chip
    # rather than the title link because the title already points at the paper.
    def sem_row(e):
        spk_url = next((l["url"] for l in e.get("links", []) if l["label"] not in ("Paper", "Slides")), "")
        paper_url = next((l["url"] for l in e.get("links", []) if l["label"] == "Paper"), "")
        slides_url = next((l["url"] for l in e.get("links", []) if l["label"] == "Slides"), "")
        speaker = h(e["speaker"])
        if spk_url:   # link the presenter's own name (surname), not a "Speaker" chip
            speaker = speaker.replace(h(surname(e["speaker"])), f'<a href="{spk_url}">{h(surname(e["speaker"]))}</a>', 1)
        aff = f' <span class="saff">{h(e["affil"])}</span>' if e.get("affil") else ""
        if e["title"] and e["title"] != "TBD":
            title = f'<a href="{paper_url}">{h(e["title"])}</a>' if paper_url else h(e["title"])
        else:
            title = '<span class="tbd">To be announced</span>'
        co = f'<span class="rco">{h(e["coauthors"])}</span>' if e.get("coauthors") else ""
        abstract = (f'<details class="semabs"><summary>Abstract</summary>'
                    f'<p>{h(e["abstract"])}</p></details>') if e.get("abstract") else ""
        chips = (f'<span class="lk"><a class="lchip" href="{slides_url}">Slides</a></span>'
                 if slides_url else "")
        # A div, not a span: <details> is flow content and may not sit inside a span. The
        # grid places whatever the second child is, so the column layout is unchanged.
        return (f'<div class="semrow"><span class="yr tnum">{h(e["date"])}</span>'
                f'<div><span class="rt">{speaker}{aff}</span><span class="ra">{title}</span>'
                f'{co}{abstract}{chips}</div></div>')
    # Only forthcoming seminars are shown; the rest go behind a toggle (ISO dates sort chronologically).
    today = datetime.date.today().isoformat()
    allsem = [e for season in s["seasons"] for e in season["seminars"]]
    upcoming = sorted((e for e in allsem if e["date"] >= today), key=lambda e: e["date"])
    past = sorted((e for e in allsem if e["date"] < today), key=lambda e: e["date"], reverse=True)
    up_html = "".join(sem_row(e) for e in upcoming) or '<p class="psub">No seminars scheduled just now; the series resumes after the summer.</p>'
    prev_block = (f'<details class="yearblock"><summary>Previous seminars ({len(past)})</summary>'
                  f'<div class="rows semlist">{"".join(sem_row(e) for e in past)}</div></details>') if past else ""
    def cfp_link(c):
        out = ""
        if c.get("cfp"): out += f' <a class="lchip" href="{c["cfp"]}">Call for papers</a>'
        if c.get("programme"): out += f' <a class="lchip" href="{c["programme"]}">Programme</a>'
        return out
    past_conf = ""
    for c in s["conferences"]["past"]:
        past_conf += (f'<div class="confentry"><div class="confhd"><span class="confedition">{h(c["edition"])} conference</span>'
                 f'<span class="yr tnum">{h(c["when"])}</span></div>'
                 f'<div class="conftitle">{h(c["title"])}</div>'
                 f'<div class="confmeta">{h(c["where"])}. {h(c["note"])}{cfp_link(c)}</div></div>')
    nx = s["conferences"]["next"]
    nxdetails = "".join(f"<li>{h(x)}</li>" for x in nx["details"])
    kv = assetv("assets/conferences/katrinelund.jpg")
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">Events</p><h2 class="sec">Conference &amp; seminars</h2>
  <p class="secintro">The lab runs two things. Its flagship is an annual, interdisciplinary conference on AI and
    white-collar work, held since 2020 at Katrinelund on Lake Hjälmaren near Örebro. Alongside it runs a monthly
    online brown-bag seminar series, part of <a href="https://www.aiscaf.se/w/ac/">AISCAF</a>.
    For publications, media, grants and people since 2019, see the <a href="/news/">news archive</a>.</p></div></div>

<div class="rule" id="conference-2028"><div class="wrap"><section style="padding-top:20px">
  <p class="kicker">Flagship · next conference · {h(nx['edition'])} AIEL conference</p>
  <h2 class="sec">{h(nx['title'])}.</h2>
  <div class="conf2028">
    <div>
      <p class="secintro">{h(nx['when'])} · {h(nx['where'])}. Hosted by {h(nx['hosts'])}. Organisers: {h(nx['organisers'])}.</p>
      <ul class="reslist" style="margin-top:12px">{nxdetails}</ul>
    </div>
    <figure class="confphoto">
      <img src="/assets/conferences/katrinelund.jpg?v={kv}" alt="Katrinelund conference venue on Lake Hjälmaren near Örebro" loading="lazy">
      <figcaption>Katrinelund, on Lake Hjälmaren near Örebro, has hosted the conference since 2020.</figcaption>
    </figure>
  </div>
  <div class="grouphdr" style="margin-top:30px">Earlier conferences</div>
  {past_conf}
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Seminar series</p>
  <h2 class="sec">{h(ser['title'])}.</h2>
  <p class="secintro" style="max-width:72ch">{h(ser['intro'])}</p>
  <div class="two" style="grid-template-columns:1.5fr 1fr;align-items:start;margin-top:14px">
    <div>
      <div class="grouphdr">Upcoming</div>
      <div class="rows semlist">{up_html}</div>
      {prev_block}
    </div>
    <div class="card"><div class="charttitle" style="margin-bottom:8px">Attending</div>
      <ul class="reslist">{fmt}</ul>
      <p style="margin:12px 0 0"><a class="btn ghost" style="font-size:12px" href="{ser['zoom']}">Join on Zoom →</a></p>
      <p class="psub" style="margin-top:12px">Contact: {h(ser['contact'])}</p></div>
  </div>
</section></div></div>"""
    body += recent_news_block()
    return shell(f"Events & news · {SITE['brand']['name']}",
                 "The AIEL conference on AI and white-collar work, the monthly brown-bag seminar series "
                 "(part of AISCAF), and recent lab news.",
                 "/events/", body)


def recent_news_block(n=8):
    """The newest news items, shown on the Events page.

    Merging Events and News into one nav entry (Schroeder's review) pointed that entry at
    /events/, which holds only the conference and the seminar series. News then had no route
    from the navigation at all, which Magnus caught the same day. Showing the latest items
    here makes the merged label honest, while the full archive keeps its own page and its
    permalinks: a summary, not a second copy of the archive.
    """
    items = []
    for yr in NEWS["years"]:                     # newest year first
        for it in yr["items"]:
            items.append((yr["year"], it))
            if len(items) >= n:
                break
        if len(items) >= n:
            break
    rows = ""
    for year, it in items:
        links = "".join(f'<a class="lchip" href="{l["url"]}">{h(l["label"])}</a>'
                        for l in it.get("links", []))
        linkrow = f' <span class="nlinks">{links}</span>' if links else ""
        rows += (f'<div class="nrow"><span class="yr tnum">{h(it["date"])} {h(year)}</span>'
                 f'<span class="ntext">{it["text"]}{linkrow}</span></div>')
    return f"""
<div class="rule"><div class="wrap"><section>
  <p class="kicker">News</p>
  <h2 class="sec">Latest from the lab.</h2>
  <p class="secintro">Publications, media, grants and people. The {len(items)} most recent items;
    the full record since 2019 is in the <a href="/news/">news archive</a>.</p>
  <div class="rows" style="margin-top:18px">{rows}</div>
  <p style="margin-top:20px"><a class="mono" style="font-size:12.5px" href="/news/">All news since 2019 →</a></p>
</section></div></div>"""

def news():
    def nrow(it):
        links = "".join(f'<a class="lchip" href="{l["url"]}">{h(l["label"])}</a>' for l in it.get("links", []))
        linkrow = f' <span class="nlinks">{links}</span>' if links else ""
        return (f'<div class="nrow"><span class="yr tnum">{h(it["date"])}</span>'
                f'<span class="ntext">{it["text"]}{linkrow}</span></div>')
    blocks = ""
    for i, yr in enumerate(NEWS["years"]):   # newest year first; only it is open
        items = "".join(nrow(it) for it in yr["items"])
        if i == 0:
            blocks += f'<div class="grouphdr">{h(yr["year"])}</div><div class="rows">{items}</div>'
        else:
            blocks += (f'<details class="yearblock"><summary>{h(yr["year"])}</summary>'
                       f'<div class="rows">{items}</div></details>')
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">News</p><h2 class="sec">What the lab has been up to</h2>
  <p class="secintro">Publications, media, grants, conferences and people, since the lab was initiated in 2019.
    The current year is shown; select any earlier year to expand it.
    For the annual conference and the seminar series, see <a href="/events/">events</a>.</p></div></div>
<div class="wrap"><section style="padding-top:8px">{blocks}</section></div>"""
    return shell(f"News · {SITE['brand']['name']}",
                 "News and history of the AI-Econ Lab since 2019: publications, media, grants and events.",
                 "/news/", body)

def note(visible, method, label="How this is counted"):
    """Split a caveat: what changes the reading stays visible, how it was computed collapses.

    The page carried 39 blocks over 180 characters, the longest 926, and each earned its place
    by defending a claim against a real objection. The problem was never that they were wrong,
    it was that a reader meets the hedging before the finding, so the page reads as less
    confident than its evidence.

    The split rule is deliberately NOT about length. `visible` is the caveat that changes how
    you read the number -- "this cannot separate AI from the rate cycle" belongs there and must
    never collapse. `method` is the caveat explaining how the number was made: denominators,
    display gates, comparison groups, which a reader wants on demand rather than in the way.

    Nothing is removed. The text stays in the DOM for search and screen readers, <details> is
    keyboard-accessible by default, and the print stylesheet expands it so a PDF loses nothing.
    """
    if not method:
        return f'<p class="secintro">{visible}</p>\n'
    return (f'<p class="secintro">{visible}</p>\n'
            f'<details class="note"><summary>{h(label)}</summary><p>{method}</p></details>\n')


def akavia_provenance(m):
    """Provenance plus the split caveat, rendered identically wherever Akavia data appear.

    The full caveat ran to 225 words and was printed verbatim in two places, so a reader met a
    wall twice and the second time learned nothing. What changes the reading stays visible; the
    panel mechanics collapse behind a summary, exactly as note() prescribes. One function so the
    two sites cannot drift apart.
    """
    vis = (f'Data shared with the lab by <a href="{m["url"]}">Akavia</a>. {h(m["caveat"])}')
    meth = h(m.get("caveat_method", ""))
    if not meth:
        return f'<p class="prov" style="margin-top:10px">{vis}</p>'
    return (f'<p class="prov" style="margin-top:10px">{vis}</p>\n'
            f'<details class="note"><summary>About the Akavia panel</summary>'
            f'<p>{meth}</p></details>')


# ---- one convention for authoring the split -------------------------------------------------
# note() above is the renderer and predates this. What was missing was a way to AUTHOR the split
# inside a single paragraph: copy carries a marker, everything before [[note]] stays visible and
# everything after folds away. Moving one marker moves one sentence, which is reviewable, and
# removing every marker restores the page exactly. It delegates to note() rather than emitting
# its own <details>, so there is one renderer and the two cannot drift apart.
NOTE_MARK = "[[note]]"

def folded(txt, cls="secintro", style="", label=None):
    """Author a paragraph with an inline [[note]] marker; render it through note()."""
    st = f' style="{style}"' if style else ""
    if NOTE_MARK not in txt:
        return f'<p class="{cls}"{st}>{txt}</p>'
    if label is None:
        raise ValueError(
            "folded(): every disclosure needs a label that names what is inside it. The page's own "
            "convention is specific ('Where the dip goes when you count each advertisement once'); "
            "a catch-all makes the reader guess, and 'How to read this' puts the problem on the "
            "reader rather than on the measurement (Magnus, 13 Aug 2026).")
    lead, rest = [x.strip() for x in txt.split(NOTE_MARK, 1)]
    if not rest:
        return f'<p class="{cls}"{st}>{lead}</p>'
    return note(lead, rest, label=label).replace('<p class="secintro">', f'<p class="{cls}"{st}>', 1)


def figfooter(csv_name, source, svg_name=None, method_href=None, next_up=None, cite=None):
    """Item 10: download + provenance under a figure. Source states DAIOE variant + year.
    Offers the data (CSV) plus, when the figure has a static SVG, the chart as SVG and PNG
    (PNG is rasterised client-side from the SVG, so no build dependency). method_href, when
    given, appends a link to the fuller method/sources note. next_up states when the figure's
    source is next expected to move (release-calendar practice, per module: sources publish on
    their own cadences, so there is no single site-wide next date).
    cite, when given, replaces the Monitor citation: on the DAIOE page a figure is cited to the
    DAIOE release, not to the Monitor (ML, 25 Nov 2026)."""
    dl = f'<a class="figdl" href="/assets/data/{csv_name}" download>↓ Data (CSV)</a>'
    if svg_name:
        dl += (f'<a class="figdl" href="/assets/data/{svg_name}" download>↓ SVG</a>'
               f'<button class="figdl figpng" type="button" data-svg="/assets/data/{svg_name}">↓ PNG</button>'
               f'<button class="figdl figpng" type="button" data-svg="/assets/data/{svg_name}" data-scale="4" '
               f'title="High-resolution PNG on a white ground, sized for Beamer and PowerPoint slides">↓ PNG (slides)</button>')
    nxt = f'<span class="fignext">Next: {h(next_up)}</span>' if next_up else ""
    meth = f'<a class="figml" href="{h(method_href)}">Method &amp; sources →</a>' if method_href else ""
    return (f'<div class="figfoot">{dl}<span class="figsrc">Source: {h(source)}</span>{nxt}{meth}'
            f'{daioe_cite(cite) if cite else figcite(source)}</div>')


def _frozen_date():
    """The freeze date of the live definition, from methods.yaml (the citable record)."""
    for v in METHODS.get("versions", []):
        if v.get("version") == DEF_VERSION:
            return v.get("frozen", "")
    return ""


DAIOE_DL = (("daioe_isco08_2025.csv", "ISCO-08 (international)"),
            ("daioe_soc2010_2025.csv", "SOC 2010 (US)"),
            ("daioe_ssyk2012_2025.csv", "SSYK 2012 (Swedish)"))


def daioe_dl_buttons():
    """One-click downloads on the DAIOE page (25 Nov 2026, ML): the pipeline's seven-column
    CSVs, copied into assets/daioe-scores/ by scripts/build_daioe_occupations.py. Served from
    this site so the download attribute saves the file; a missing copy fails the build."""
    for f, _ in DAIOE_DL:
        if not (ROOT / "assets" / "daioe-scores" / f).exists():
            raise SystemExit(f"assets/daioe-scores/{f} missing: run scripts/build_daioe_occupations.py")
    return "".join(f'<a class="btn primary" href="/assets/daioe-scores/{f}" download>↓ {h(lab)}</a>'
                   for f, lab in DAIOE_DL)


def daioe_cite(obj):
    """Cite disclosure for a figure on the DAIOE page: the Zenodo release first, in the form
    Zenodo itself prints (authors from CITATION.cff), then the object used (25 Nov 2026, ML)."""
    authors = ("Engberg, E., Görg, H., Hellsten, M., Javed, F., Lodefalk, M., Längkvist, M., "
               "Monteiro, N., Kyvik Nordås, H., Pulito, G., Schroeder, S., & Tang, A.")
    txt = (f"{authors} (2026). DAIOE: Dynamic AI Occupational Exposure (Version {DAIOE_OCC['version']}) "
           f"[Data set]. Zenodo. https://doi.org/{DAIOE_OCC['doi']}. Object: {obj}. "
           f"Please also cite the paper (see the FAQ).")
    return (f'<details class="figcite"><summary>Cite</summary>'
            f'<p>{h(txt)}</p></details>')


def figcite(source):
    """A "Cite" disclosure under every figure (14 Oct 2026, ML).

    PRODUCER FIRST. A series the lab builds itself (the job-advertisement series, DAIOE on its
    own) is cited as the AIEL Monitor, version and freeze date. A series someone else produces
    (SCB, Eurostat, Akavia, Stanford, Tillväxtanalys, ...) is cited to its producer first, with
    the Monitor only as where it was compiled: credit goes to whom credit is due. No DOI for now
    (ML, 12 Oct 2026); the version and freeze date make the citation stable."""
    ours = source.startswith(("JobTech", "DAIOE", "AIEL"))
    mon = f"AIEL Monitor {DEF_VERSION} (frozen {_frozen_date()}). Örebro University and Ratio. https://ai-econlab.com/monitor/"
    if ours:
        txt = f"AI-Econ Lab (2026). {mon}. Data: {source}. Accessed [date]."
    else:
        txt = f"{source}. Compiled in: AI-Econ Lab (2026), {mon}. Accessed [date]."
    return (f'<details class="figcite"><summary>Cite</summary>'
            f'<p>{h(txt)}</p></details>')

def dotplot(cc):
    """Server-rendered ranked dot plot (Cleveland) — dots, not bars, since the index is
    compressed and a bar would imply a false zero baseline. Sweden highlighted; mean marked."""
    rows = cc["countries"]; n = len(rows)
    hy = int(cc["meta"].get("weight_year", 0))
    W, rowh, top, bot = 640, 16, 16, 34
    H = top + n * rowh + bot
    xmin, xmax, x0, x1 = 1.65, 2.25, 140, 560
    X = lambda v: x0 + (v - xmin) / (xmax - xmin) * (x1 - x0)
    p = [f'<svg class="rankchart dotplot" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Ranked dot plot of employment-weighted AI exposure by country, {n} countries, Sweden highlighted">']
    for t in (1.7, 1.8, 1.9, 2.0, 2.1, 2.2):
        gx = X(t)
        p.append(f'<line class="grid" x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" y2="{top+n*rowh}"/>')
        p.append(f'<text class="tick" x="{gx:.1f}" y="{H-14}" text-anchor="middle">{t:.1f}</text>')
    mx = X(cc["meta"]["mean"])
    p.append(f'<line class="meanline" x1="{mx:.1f}" y1="{top-1}" x2="{mx:.1f}" y2="{top+n*rowh}"/>')
    p.append(f'<text class="meanlab" x="{mx:.1f}" y="{top-4}" text-anchor="middle">'
             f'{cc["meta"]["n_countries"]}-country mean</text>')
    # This gutter is a fixed 128px and the canvas does not grow with it, so a long label here
    # is CLIPPED, silently, the way barplot's used to be. Country names have never come close,
    # but "has never happened" is not a guarantee: shortening to what the gutter can actually
    # show turns a future clip into a marked abbreviation. ~6.2px per character at 10px mono.
    dot_limit = int((128 - 10) / 6.2)
    for i, r in enumerate(rows):
        y = top + i * rowh + rowh * 0.62
        se = " se" if r["is_se"] else ""
        vx = X(r["exposure"])
        full = str(r["name"])
        disp = shorten(full, limit=dot_limit)
        nm = h(disp) + (f" ’{str(r['year'])[-2:]}" if hy and int(r.get("year", hy)) != hy else "")
        tip = f"<title>{h(full)}</title>" if disp != full else ""
        p.append(f'<line class="rowguide" x1="{x0}" y1="{y-3:.1f}" x2="{x1}" y2="{y-3:.1f}"/>')
        p.append(f'<text class="dname{se}" x="128" y="{y:.1f}" text-anchor="end">{tip}{nm}</text>')
        p.append(f'<circle class="dot{se}" cx="{vx:.1f}" cy="{y-3:.1f}" r="{4.4 if r["is_se"] else 3.1}"/>')
        p.append(f'<text class="dval{se}" x="600" y="{y:.1f}" text-anchor="end">{r["exposure"]:.2f}</text>')
    p.append("</svg>")
    return "".join(p)


# The Nordic set, for the weaker highlight tier on the country charts. Iceland is here even
# though the adoption table has no row for it: a country missing from a source is missing, and
# the flag should not quietly differ between two charts.
NORDIC = {"SE", "DK", "NO", "FI", "IS"}


def nordic(rows):
    """Tag rows for the second highlight tier without touching is_se."""
    return [dict(r, is_nordic=r.get("code") in NORDIC) for r in rows]

def barplot(data, eu_avg, xmax, hy=0, vkey="adoption", vfmt=".0f", what="countries",
            mean_label="EU27", cmp_key=None, cmp_label="", series_label="", lang="en"):
    """Ranked horizontal bar chart (share; meaningful zero). Bar = latest year; a muted delta
    shows the year-on-year change from the previous wave (when present). Sweden highlighted.

    mean_label names the reference line's population and DEFAULTS TO EU27, because every caller
    that takes the default draws Eurostat's EU27_2020 aggregate. Pass it whenever the line is
    something else. It was defaulted to "EU" until 12 Aug 2026, and the exposure charts, whose
    line is the mean over 36 EU-LFS countries including Switzerland, the UK and Turkey,
    inherited it in four places and told the reader they were looking at an EU average.

    The label gutter is sized to the longest label. It used to be a fixed 128px, which was
    fine for country names but silently CLIPPED longer ones: Akavia's official profession
    titles ("Communication professionals", "Business professionals and economists") ran off
    the left of the viewBox and rendered as "ication professionals". Labels are 10px in the
    mono face, so ~0.62em per character is a safe advance width; the gutter grows and the
    bars shorten rather than anything being cut.

    That fix carried a `min(300, ...)` cap, which quietly reintroduced the very defect the
    paragraph above says it removed: any label past ~46 characters was clipped again, exactly
    as before, and the cap's own comment ("so bars stay readable") described a trade-off that
    was never made -- nothing shortened the bars, the label was simply cut. It survived
    because only one label in the whole dataset is that long: SCB's "Assistant nurses, home
    care, home nursing, elderly care and habilitation" (72 chars) rendered on the live site as
    "care, home nursing, elderly care and habilitation", losing the occupation's actual name.

    So the gutter is now uncapped and the CANVAS grows with it instead. W is no longer a
    constant; every x to the right of the gutter is measured from W, which keeps the plotting
    area exactly 216px and the right-hand columns exactly where they were for every existing
    chart (all of which sit under the old 300px cap and are therefore byte-identical), while a
    long label widens the viewBox rather than losing characters. A wider viewBox scales down
    inside the same container, which is a visible, self-announcing trade; clipping is not.

    THAT TRADE TURNED OUT TO BE A BAD ONE ON A PHONE, which is where most readers are. The
    72-character nursing title pushed the viewBox to 796, so the gutter took 57 per cent of
    the width; scaled into a portrait screen the reader got a column of titles and a sliver of
    chart, all of it too small to read. Neither clipping nor growing was the answer: the title
    was simply too long to print in full beside a bar.

    Labels are shortened for display now (scripts/labels.py, the way a statistical agency
    does it: keep the head, drop the enumeration, mark it "etc." or "m.m."), and the full
    official title goes into a <title> child of the text element, so hover and assistive
    technology still read it. The CSV exports keep the full title too: a data file has no
    width to run out of. The uncapped gutter stays as the backstop for anything the shortener
    cannot help, and with a 36-character cap the canvas is back to a constant 640."""
    rows = data; n = len(rows); hy = int(hy)
    rowh, top, bot = 15, 18, 34
    H = top + n * rowh + bot
    short = {str(r["name"]): shorten(str(r["name"]), lang) for r in rows}
    longest = max((len(v) for v in short.values()), default=0)
    gutter = max(128, int(longest * 10 * 0.62) + 10)
    W = 640 + max(0, gutter - 300)      # grow the canvas, never the clip
    x0, x1 = gutter + 12, W - 112
    X = lambda v: x0 + v / xmax * (x1 - x0)
    step = 10 if xmax > 25 else 5 if xmax > 12 else 1
    p = [f'<svg class="rankchart barplot" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Ranked bar chart, {n} {h(what)}, latest value with change since the previous wave">']
    # A paired chart without a key is a puzzle: two colours and no way to tell which is which.
    if cmp_key:
        gap = int(x0 + 13 + len(series_label) * 6.2 + 10)
        # PLAIN bar, not `bar se`. It was `se`, so the legend showed blue for the current year
        # while almost every bar rendered grey, and blue separately meant "highlighted row":
        # one colour, two meanings, with the legend backing the wrong one. Yifan caught it on
        # the September brief. In comparison mode the bars now carry no colour highlight at all
        # and the emphasis moves to the row LABEL, so the chart has two colours and each means
        # exactly one thing.
        p.append(f'<rect class="bar" x="{x0}" y="4" width="9" height="7" rx="2"/>'
                 f'<text class="tick" x="{x0+13}" y="10.5">{h(series_label)}</text>'
                 f'<rect class="barcmp" x="{gap}" y="4" width="9" height="7" rx="2"/>'
                 f'<text class="tick" x="{gap+13}" y="10.5">{h(cmp_label)}</text>')
    # The delta column carried bare numbers, so "+32" could be read as per cent or as percentage
    # points. It is percentage points. A header rather than a suffix on every row, which would
    # widen the column for no gain.
    if not cmp_key and any(r.get("prev") is not None for r in data):
        # Spelled out in Swedish: "pp" is an English abbreviation and "pe" would be guessed at.
        unit = "procentenheter" if lang == "sv" else "pp"
        p.append(f'<text class="tick" x="{W-8}" y="10.5" text-anchor="end">{unit}</text>')
    elif cmp_key:
        # The right-hand column carries the comparison YEAR's value, not a change. Unlabelled it
        # reads as a mystery number beside the bar: "88  31" tells you nothing about what 31 is.
        p.append(f'<text class="tick" x="{W-8}" y="10.5" text-anchor="end">{h(cmp_label)}</text>')
    for t in range(0, int(xmax) + 1, step):
        gx = X(t)
        p.append(f'<line class="grid" x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" y2="{top+n*rowh}"/>')
        p.append(f'<text class="tick" x="{gx:.1f}" y="{H-13}" text-anchor="middle">{t}%</text>')
    if eu_avg:
        mx = X(eu_avg)
        p.append(f'<line class="meanline" x1="{mx:.1f}" y1="{top-1}" x2="{mx:.1f}" y2="{top+n*rowh}"/>')
        # The reference line is not always the EU average. Two callers pass a SWEDISH figure
        # (the national floor on the occupations cut, the national rate on the population cut),
        # and hardcoding "EU" printed "EU 0.52" and "EU 42" over Sweden's own numbers -- on a
        # chart whose caption directly beneath said "the line marks the national figure".
        # Magnus, 3 Sep 2026: the Swedish sheet printed "19.9" with a decimal POINT while every
        # other number on the same page uses a comma. Swedish orthography takes a comma; this
        # is the one number in the whole brief generated as a raw float rather than through svn().
        eu_avg_s = f'{eu_avg:g}'.replace(".", ",") if lang == "sv" else f'{eu_avg:g}'
        p.append(f'<text class="meanlab" x="{mx:.1f}" y="{top-5}" text-anchor="middle">'
                 f'{h(mean_label)} {eu_avg_s}</text>')
    for i, r in enumerate(rows):
        # Two highlight tiers. `is_se` stays Sweden-only, because three call sites do
        # next(r for r in countries if r["is_se"]) and would break on a second match.
        # `is_nordic` is the weaker tier: visible, but never mistaken for Sweden.
        y = top + i * rowh
        se = " se" if r["is_se"] else (" nordic" if r.get("is_nordic") else "")
        v = r[vkey]
        full = str(r["name"])
        suffix = f" ’{str(r['year'])[-2:]}" if hy and int(r.get("year", hy)) != hy else ""
        nm = h(short[full]) + suffix
        # The official title, in full, for hover and for assistive technology. Only when the
        # display label actually differs -- an identical <title> on every row is noise that
        # screen readers read out twice.
        tip = f"<title>{h(full)}</title>" if short[full] != full else ""
        p.append(f'<text class="dname{se}" x="{gutter}" y="{y+rowh*0.72:.1f}" '
                 f'text-anchor="end">{tip}{nm}</text>')
        if cmp_key and r.get(cmp_key) is not None:
            cv = r[cmp_key]
            p.append(f'<rect class="barcmp" x="{x0}" y="{y+rowh*0.16:.1f}" '
                     f'width="{max(1.5,X(cv)-x0):.1f}" height="{rowh*0.30:.1f}" rx="2"/>')
            p.append(f'<rect class="bar" x="{x0}" y="{y+rowh*0.52:.1f}" '
                     f'width="{max(1.5,X(v)-x0):.1f}" height="{rowh*0.30:.1f}" rx="2"/>')
            p.append(f'<text class="dvalcmp" x="{W-8}" y="{y+rowh*0.72:.1f}" text-anchor="end">{cv:{vfmt}}</text>')
        else:
            # In comparison mode a row with no earlier value still lands here, and it used to
            # keep the blue highlight while every neighbouring row was grey-and-orange. That is
            # the mixed rendering Yifan saw: within one chart, blue meant "the current year" on
            # some rows and "the highlighted row" on others. In comparison mode the bars carry
            # no highlight at all; the emphasis lives in the row label.
            _c = "bar" if cmp_key else f"bar{se}"
            p.append(f'<rect class="{_c}" x="{x0}" y="{y+rowh*0.26:.1f}" width="{max(1.5,X(v)-x0):.1f}" height="{rowh*0.5:.1f}" rx="2"/>')
        p.append(f'<text class="dval{se}" x="{W-66}" y="{y+rowh*0.72:.1f}" text-anchor="end">{v:{vfmt}}</text>')
        # The delta column and the comparison value both sit at x = W-8, so drawing both puts
        # one on top of the other. When a comparison series is shown the change is already IN
        # the chart as a second bar, so the delta column is redundant as well as illegible.
        if not cmp_key and r.get("prev") is not None:
            p.append(f'<text class="ddelta" x="{W-8}" y="{y+rowh*0.72:.1f}" text-anchor="end">{v-r["prev"]:+.0f}</text>')
    p.append("</svg>")
    return "".join(p)

# Swedish labels for the SCB work-environment indicators, so the Swedish brief does not carry
# English row labels (the class of bug that shipped on the one-pager and the September brief).
WC_LABEL_SV = {"PsykAnst": "Psykiskt ansträngande arbete", "OlustAEO": "Kan påverka sitt arbete",
               "KanSEAKopplaBort": "Kan inte koppla bort jobbet", "TekUtvNegativ": "Negativ till teknikutvecklingen",
               "Meningsfullt": "Arbetet känns meningsfullt"}


def dumbbell_svg(conds, gkey, active=False, lang="en"):
    """Least- vs most-AI-exposed occupations across working-condition indicators (one gender)."""
    n = len(conds); W, rowh, top, bot = 640, 38, 16, 32
    H = top + n * rowh + bot; x0, x1 = 205, 556
    X = lambda v: x0 + v / 100 * (x1 - x0)
    on = " on" if active else ""
    p = [f'<svg class="rankchart dumb{on}" data-g="{gkey}" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Working conditions in least- vs most-AI-exposed occupations, {gkey}">']
    for t in (0, 25, 50, 75, 100):
        gx = X(t)
        p.append(f'<line class="grid" x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" y2="{top+n*rowh}"/>')
        p.append(f'<text class="tick" x="{gx:.1f}" y="{H-13}" text-anchor="middle">{t}%</text>')
    for i, c in enumerate(conds):
        y = top + i * rowh + rowh * 0.5
        d = c[gkey]; lo, hi = d["lo"], d["hi"]
        _lab = WC_LABEL_SV.get(c["code"], c["label"]) if lang == "sv" else c["label"]
        p.append(f'<text class="dname" x="192" y="{y+3.5:.1f}" text-anchor="end">{h(_lab)}</text>')
        p.append(f'<line class="dbtrack" x1="{X(lo):.1f}" y1="{y:.1f}" x2="{X(hi):.1f}" y2="{y:.1f}"/>')
        p.append(f'<circle class="dblo" cx="{X(lo):.1f}" cy="{y:.1f}" r="4"/>')
        p.append(f'<circle class="dbhi" cx="{X(hi):.1f}" cy="{y:.1f}" r="5.5"/>')
        p.append(f'<text class="dval" x="632" y="{y+3.5:.1f}" text-anchor="end">{lo:.0f}→{hi:.0f}</text>')
    p.append("</svg>")
    return "".join(p)

# Share of the bare-AI band that hand-reading finds to be genuine AI roles: 32 of 230 read over
# four periods, re-derived on the v1.4 band as 12.8% (95% interval 8.9-18.1). v1.7 re-scored
# the labels with its own score(): 26 of 203 still in the band are AI roles, 12.8%, identical to
# v1.4 (v1.6's score() band gave 14.5%, 30/207, because score() missed ML-only ads until rule 8;
# v1.7 revision log). Source of the published ceiling (monitor.yaml, "The upper bound is now
# measured across the whole series"); 2025 checks out: 1.055 + 0.128 x 1.344 = 1.23%.
CEIL_BAND_SHARE = 0.128
CEIL_BAND_LO, CEIL_BAND_HI = 0.089, 0.181     # its 95% interval, same derivation


def _add_ceiling(t):
    """Attach the ceiling series to the trend block, so every surface draws the same number.

    30 Sep 2026 (ML): the October brief put the ceiling at 1.5% for January-June 2026 while the
    site's upper line read 1.20%, because the site only ever drew the whole-text line and gave
    the ceiling (1.23% for 2025) in a methods caveat. A reader moving from the brief to the site
    saw two different upper bounds. The ceiling is now a series in its own right, drawn, exported
    and quoted wherever the floor is."""
    ce = [round(w + CEIL_BAND_SHARE * b, 3) for w, b in zip(t["values"], t["band_values"])]
    t["ceiling_values"] = ce
    t["ceiling_lo"] = [round(w + CEIL_BAND_LO * b, 3) for w, b in zip(t["values"], t["band_values"])]
    t["ceiling_hi"] = [round(w + CEIL_BAND_HI * b, 3) for w, b in zip(t["values"], t["band_values"])]
    # The axis in trend.yaml was sized for the whole-text line; make room for the ceiling.
    top = max(ce)
    if top > 0.95 * t["ymax"]:
        t["ymax"] = 0.5 * (int(top * 1.1 / 0.5) + 1)      # 10% headroom for the end label
        t["yticks"] = [round(0.5 * k, 1) for k in range(int(t["ymax"] / 0.5) + 1)]


_add_ceiling(TREND["trend"])


def washing_series(t, start=2016):
    """Floor, ceiling and bare-AI band from `start`. Ceiling = whole-text + CEIL_BAND_SHARE x band."""
    ys = t["years"]
    i0 = ys.index(start) if start in ys else 0
    fl, wt, bd = t["floor_values"][i0:], t["values"][i0:], t["band_values"][i0:]
    ce = [w + CEIL_BAND_SHARE * b for w, b in zip(wt, bd)]
    return ys[i0:], fl, ce, bd, i0


def washing_svg(t, lang="en"):
    """The October brief chart: AI-skill demand as a floor-to-ceiling range, against advertisements
    that only mention AI.

    Redesigned 28 Sep 2026 after ML found the first ceiling version hard to read. Demand is ONE
    entity drawn as a blue range (floor and ceiling are two strictnesses of it); the talk is the
    contrasting orange line. Labels sit in a gutter to the right of the plot, in ink, each beside
    a short colour key, so nothing is placed on top of a line and identity is never colour alone.
    First version (3 Sep) drew the floor alone against the talk; ML: the ceiling captures more
    without counting the cheap talk, so the comparison must be with the whole range.

    Starts at 2016 because every line sits under 0.02% before that.
    """
    ys, fl, ce, bd, i0 = washing_series(t)
    # The naive total, every advertisement that mentions AI at all: named AI term anywhere
    # (whole-text) plus bare-only. The two do not overlap. ML, 29 Sep 2026: the figure must show
    # the naive total while making clear which measure we stand behind (the blue band).
    nv = [w + b for w, b in zip(t["values"][i0:], t["band_values"][i0:])]
    pf = max(1, int(t["provisionalFrom"]) - i0)
    n = len(ys)
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    pc = (lambda v: f"{v:.1f}".replace(".", ",") + " %") if lang == "sv" else (lambda v: f"{v:.1f}%")
    W, H = 640, 214                      # the brief's one figure (29 Sep 2026), so it gets the room
    x0, x1, top, bot = 34, 468, 12, 188
    ymax = max(nv) * 1.06
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - v / ymax * (bot - top)
    ink, mute = "var(--ink-2)", "var(--muted)"
    p = [f'<svg class="rankchart trend" style="max-height:none" viewBox="0 0 {W} {H}" role="img" aria-label="'
         f'{h(L("AI-skill demand from floor to ceiling, against advertisements that only mention AI, share of Swedish job advertisements",
                "Efterfrågan på AI-kompetens från golv till tak, mot annonser som bara nämner AI, andel av svenska jobbannonser"))}">']
    for tk in [v for v in (0, 1, 2, 3) if v <= ymax]:
        gy = Y(tk)
        p.append(f'<line x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}" stroke="var(--border)" '
                 f'stroke-width="{1 if tk else 1.2}"/>')
        p.append(f'<text x="{x0-6}" y="{gy+4:.1f}" text-anchor="end" font-size="11" fill="{mute}">{tk} %</text>'
                 if lang == "sv" else
                 f'<text x="{x0-6}" y="{gy+4:.1f}" text-anchor="end" font-size="11" fill="{mute}">{tk}%</text>')
    for i, yr in enumerate(ys):
        if yr % 2 == 0:
            p.append(f'<text x="{X(i):.1f}" y="{H-6}" text-anchor="middle" font-size="11" fill="{mute}">{yr}</text>')
    # demand range
    poly = " ".join(f"{X(i):.1f},{Y(fl[i]):.1f}" for i in range(n)) + " " + \
           " ".join(f"{X(i):.1f},{Y(ce[i]):.1f}" for i in reversed(range(n)))
    p.append(f'<polygon points="{poly}" fill="var(--c1)" opacity=".13"/>')

    def line(vals, colour, wdt, dash=None):
        pts = [(X(i), Y(vals[i])) for i in range(n)]
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts[:pf])}" fill="none" '
                 f'stroke="{colour}" stroke-width="{wdt}" stroke-linejoin="round" stroke-linecap="round"{d}/>')
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts[pf-1:])}" fill="none" '
                 f'stroke="{colour}" stroke-width="{wdt}" stroke-dasharray="3 3" stroke-linecap="round"/>')
        p.append(f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.2" fill="{colour}" '
                 f'stroke="var(--bg)" stroke-width="1.5"/>')
    line(nv, "var(--muted)", 1.5, "6 3")
    line(ce, "var(--c1)", 1.4)
    line(fl, "var(--c1)", 2.2)
    line(bd, "var(--c2)", 2.4)
    # Name the band inside itself, where it is widest before 2024: this is the measure we stand
    # behind, and the reader should not have to find that out from the legend.
    cand = [i for i in range(n) if ys[i] <= 2023] or list(range(n))
    ib = max(cand, key=lambda i: ce[i] - fl[i])
    p.append(f'<text x="{X(ib):.1f}" y="{(Y(fl[ib]) + Y(ce[ib])) / 2 + 4:.1f}" text-anchor="middle" '
             f'font-size="10.5" font-weight="600" fill="var(--c1)">'
             f'{h(L("our estimate of demand", "vår bedömning av efterfrågan"))}</text>')
    # right-hand labels, spaced so they never overlap
    labs = sorted([(Y(nv[-1]), L("Every mention of AI", "Alla som nämner AI"), pc(nv[-1]), "var(--muted)"),
                   (Y(bd[-1]), L("Only mentions AI", "Nämner bara AI"), pc(bd[-1]), "var(--c2)"),
                   (Y(ce[-1]), L("Ceiling", "Tak"), pc(ce[-1]), "var(--c1)"),
                   (Y(fl[-1]), L("Floor", "Golv"), pc(fl[-1]), "var(--c1)")])
    placed, gap = [], 28
    for y, *rest in labs:
        y = max(y, placed[-1][0] + gap) if placed else y
        placed.append((y, *rest))
    lx = x1 + 16
    for y, name, val, colour in placed:
        p.append(f'<rect x="{lx}" y="{y-9:.1f}" width="3" height="22" rx="1.5" fill="{colour}"/>')
        p.append(f'<text x="{lx+10}" y="{y:.1f}" font-size="11.5" fill="{ink}" font-weight="600">{h(name)}</text>')
        p.append(f'<text x="{lx+10}" y="{y+13:.1f}" font-size="11" fill="{mute}">{val} · {ys[-1]}*</text>')
    p.append("</svg>")
    return "".join(p)


def washing_ladder(t, dm, lang="en"):
    """ONE bar that shows how the Swedish numbers nest, for the same period the chart ends on.

    Built 29 Sep 2026 after ML found the brief's Swedish numbers impossible to track: three
    tiles (floor, ceiling, bare mentions) looked like parallel measures. They are nested, not
    parallel, so this bar stacks them left to right and every number is a point on one ruler:

        floor | + AI term elsewhere in the ad | + bare "AI", a real AI role (1 in 8) | + other bare "AI"
        '-floor-'
        '---------------- ceiling -----------------'
        '------------------------ every mention of AI ------------------------------------'
                                                '------- only mentions AI (below the bar) ----'

    The bracket UNDER the bar is the chart's orange line, with the same label and number, so the
    two figures agree (ML, 29 Sep 2026: 2.2 in the chart against 2.44 in a 2025 bar was a clash).
    Same period as the chart's end point, one decimal like the chart. Replaces washing_tiles().
    `dm` is kept in the signature for the Lightcast comparison, dropped from the brief 29 Sep.
    """
    ys = t["years"]; i = len(ys) - 1
    fl, wt, bd = t["floor_values"][i], t["values"][i], t["band_values"][i]
    real = CEIL_BAND_SHARE * bd
    segs = [fl, wt - fl, real, bd - real]
    ce, allm = wt + real, wt + bd
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    f1 = (lambda v: f"{v:.1f}".replace(".", ",") + " %") if lang == "sv" else (lambda v: f"{v:.1f}%")
    per = L(f"{ys[i]} so far", f"hittills {ys[i]}")
    W, H = 640, 166
    x0, x1 = 8, 632
    vmax = allm * 1.02
    X = lambda v: x0 + v / vmax * (x1 - x0)
    y0, y1 = 66, 92                                    # the bar
    ink, mute = "var(--ink-2)", "var(--muted)"
    fills = [("var(--c1)", 1), ("var(--c1)", .55), ("var(--c1)", .28), ("var(--c2)", .8)]
    # Full print width on purpose: under the brief's 40 mm chart cap the labels print at 6 pt.
    p = [f'<svg class="rankchart" style="max-height:none" viewBox="0 0 {W} {H}" role="img" aria-label="'
         f'{h(L(f"How Swedish job advertisements mention AI, {per}", f"Hur svenska jobbannonser nämner AI {per}"))}">']
    x = X(0); cum = 0
    for (col, op), v in zip(fills, segs):
        cum += v; xe = X(cum)
        p.append(f'<rect x="{x:.1f}" y="{y0}" width="{max(0, xe - x - 1.5):.1f}" height="{y1 - y0}" '
                 f'fill="{col}" opacity="{op}"/>')
        x = xe
    def bracket(v, yb, label):
        xe = X(v)
        p.append(f'<path d="M{X(0):.1f},{yb + 6} V{yb} H{xe:.1f} V{yb + 6}" fill="none" '
                 f'stroke="{ink}" stroke-width="1"/>')
        p.append(f'<text x="{xe:.1f}" y="{yb - 5}" text-anchor="end" font-size="11.5" fill="{ink}" '
                 f'font-weight="600">{h(label)}</text>')
    bracket(allm, 17, L(f"Every mention of AI {f1(allm)}", f"Alla som nämner AI {f1(allm)}"))
    bracket(ce, 36, L(f"Ceiling {f1(ce)}", f"Tak {f1(ce)}"))
    bracket(fl, 55, L(f"Floor {f1(fl)}", f"Golv {f1(fl)}"))
    # under the bar: the light-blue and orange slices together = the chart's orange line
    xa, xe = X(wt), X(allm)
    p.append(f'<path d="M{xa:.1f},{y1 + 4} V{y1 + 10} H{xe:.1f} V{y1 + 4}" fill="none" '
             f'stroke="var(--c2)" stroke-width="1.2"/>')
    p.append(f'<text x="{(xa + xe) / 2:.1f}" y="{y1 + 24}" text-anchor="middle" font-size="11.5" '
             f'fill="{ink}" font-weight="600">'
             f'{h(L(f"Only mentions AI {f1(bd)} (the orange line below)", f"Nämner bara AI {f1(bd)} (den orange linjen nedan)"))}</text>')
    items = [L("named AI skill in the job", "namngiven AI-kompetens i tjänsten"),
             L("AI term elsewhere in the ad", "AI-term på annat ställe i annonsen"),
             L("bare \u201cAI\u201d, a real AI role (1 in 8)", "bara \u201dAI\u201d, verklig AI-tjänst (1 av 8)"),
             L("bare \u201cAI\u201d, the rest", "bara \u201dAI\u201d, övriga")]
    for k, ((col, op), txt, v) in enumerate(zip(fills, items, segs)):
        lx = x0 + (k % 2) * 316; ly = 142 + (k // 2) * 17
        p.append(f'<rect x="{lx}" y="{ly - 9}" width="11" height="11" fill="{col}" opacity="{op}"/>')
        p.append(f'<text x="{lx + 17}" y="{ly}" font-size="11" fill="{ink}">{h(txt)} '
                 f'<tspan fill="{mute}">{f1(v)}</tspan></text>')
    p.append("</svg>")
    cap = L(f"How Swedish job advertisements mention AI, {per}, share of all advertisements",
            f"Hur svenska jobbannonser nämner AI {per}, andel av alla annonser")
    return f'<p class="bsrc" style="margin:0 0 4px">{h(cap)}</p>' + "".join(p)


def _solid(col, op):
    """A translucent colour as an opaque one, mixed on the page colour (see washing_stack_svg)."""
    op = float(op)
    return col if op >= 1 else f"color-mix(in srgb, {col} {op * 100:.0f}%, var(--paper))"


def washing_stack_svg(t, lang="en"):
    """The October figure as ONE stacked chart (ML, 29 Sep 2026).

    Bottom to top: the floor (dark blue); up to the ceiling (light blue); up to every advertisement
    that mentions AI at all (grey). The two blue layers are our estimate of demand, the grey layer
    is the part of "every mention" we do not trust, and the full height is the naive count. It
    replaces the four-line chart, where the reader had to work out which lines nest in which.

    Arithmetic: all = whole-text + bare-only (disjoint); ceiling = whole-text + share x bare-only;
    so grey = all - ceiling = the bare-only mentions that hand-reading does not find to be AI roles.
    """
    ys, fl, ce, bd, i0 = washing_series(t)
    al = [w + b for w, b in zip(t["values"][i0:], t["band_values"][i0:])]
    n = len(ys)
    pf = max(1, int(t["provisionalFrom"]) - i0)
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    pc = (lambda v: f"{v:.1f}".replace(".", ",") + " %") if lang == "sv" else (lambda v: f"{v:.1f}%")
    # 170/144 (was 208/182), 30 Sep 2026: Lydia's longer Swedish text needed the lines.
    W, H = 640, 170
    # The Swedish gutter labels are longer ("= AI-efterfrågan, högst 1,5 %"); at x1=452 the bold
    # line ran past the viewBox and the brief and the Swedish social card showed "1,5" with the
    # "%" cut off (found 8 Oct, fixed 14 Oct 2026). The plot gives up the width instead.
    x0, x1, top, bot = 34, (432 if lang == "sv" else 452), 26, 144
    ymax = max(al) * 1.05
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - v / ymax * (bot - top)
    ink, mute = "var(--ink-2)", "var(--muted)"
    p = [f'<svg class="rankchart trend" style="max-height:none" viewBox="0 0 {W} {H}" role="img" aria-label="'
         f'{h(L("Swedish job advertisements that mention AI, stacked: floor, up to the ceiling, and the rest",
                "Svenska jobbannonser som nämner AI, staplat: golv, upp till taket och resten"))}">']
    for tk in range(0, int(ymax) + 1):
        gy = Y(tk)
        p.append(f'<line x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}" stroke="var(--border)" '
                 f'stroke-width="{1 if tk else 1.2}"/>')
        p.append(f'<text x="{x0-6}" y="{gy+4:.1f}" text-anchor="end" font-size="11" fill="{mute}">'
                 f'{tk}{" %" if lang == "sv" else "%"}</text>')
    for i, yr in enumerate(ys):
        if yr % 2 == 0 and i < n - 1:
            p.append(f'<text x="{X(i):.1f}" y="{H-6}" text-anchor="middle" font-size="11" fill="{mute}">{yr}</text>')
    _pm = MONTHS[SAMEM["months"] - 1]     # the part-year's last month (Jun until 2026-Q3 arrived)
    p.append(f'<text x="{X(n - 1):.1f}" y="{H-6}" text-anchor="middle" font-size="11" fill="{mute}">'
             f'{h(L(f"{ys[-1]} (Jan\u2013{_pm})", f"{ys[-1]} (jan\u2013{_pm.lower()})"))}</text>')
    def band(lo, hi, fill, op):
        pts = " ".join(f"{X(i):.1f},{Y(hi[i]):.1f}" for i in range(n)) + " " + \
              " ".join(f"{X(i):.1f},{Y(lo[i]):.1f}" for i in reversed(range(n)))
        # Solid, pre-mixed on the page colour, never `opacity`: in the PDF a translucent fill
        # becomes a soft mask, which simple viewers skip (Lydia lost the chart's middle, 30 Sep 2026).
        p.append(f'<polygon points="{pts}" style="fill:{_solid(fill, op)}"/>')
    zero = [0] * n
    band(ce, al, "var(--muted)", .32)
    band(fl, ce, "var(--c1)", .38)
    band(zero, fl, "var(--c1)", .95)
    # the provisional part-year: a light veil and a label, rather than dashing three edges
    # Part-year: reviewers (29 Sep 2026) found the lighter veil washed out the category colours
    # and read as part of a label. A dashed rule at the last full year and a named axis tick instead.
    xp = X(pf - 1)
    p.append(f'<line x1="{xp:.1f}" y1="{top}" x2="{xp:.1f}" y2="{bot}" stroke="{mute}" stroke-width="1" stroke-dasharray="3 3"/>')
    p.append(f'<text x="{x0 - 30}" y="{top - 12}" font-size="10.5" fill="{mute}">'
             f'{h(L("Share of all job advertisements on Platsbanken", "Andel av alla jobbannonser på Platsbanken"))}</text>')
    # Right-hand gutter as a SUM, read from the bottom up (ML, 29 Sep 2026): each "+" line is one
    # layer's own size, at the layer's middle; each "=" line is a running total, at the edge it
    # names. Floor + the addition up to the ceiling = AI demand; + AI talk (grey) = every mention.
    lx = x1 + 12
    add, rest = ce[-1] - fl[-1], al[-1] - ce[-1]
    rows = [  # (y, text, bold, colour, swatch)
        (Y(fl[-1] / 2), L(f"Floor {pc(fl[-1])}", f"Golv {pc(fl[-1])}"), False, ink, ("var(--c1)", .95)),
        (Y(fl[-1] + add / 2), L(f"+ up to ceiling {pc(add)}", f"+ upp till taket {pc(add)}"), False, ink, ("var(--c1)", .38)),
        (Y(ce[-1]), L(f"= AI demand, up to {pc(ce[-1])}", f"= AI-efterfrågan, högst {pc(ce[-1])}"), True, "var(--c1)", None),
        (Y(ce[-1] + rest / 2), L(f"+ AI talk {pc(rest)}", f"+ AI-prat {pc(rest)}"), False, ink, ("var(--muted)", .32)),
        (Y(al[-1]), L(f"= every mention of AI {pc(al[-1])}", f"= alla som nämner AI {pc(al[-1])}"), True, ink, None),
    ]
    placed = []
    for r in sorted(rows, key=lambda r: -r[0]):                  # bottom first
        y = min(r[0], placed[-1][0] - 17) if placed else r[0]
        placed.append((y,) + r[1:])
    for y, txt, bold, col, swatch in placed:
        tx = lx + (14 if swatch else 0)
        if swatch:
            p.append(f'<rect x="{lx}" y="{y - 8:.1f}" width="9" height="9" style="fill:{_solid(swatch[0], swatch[1])}"/>')
        p.append(f'<text x="{tx}" y="{y + 1:.1f}" font-size="11" fill="{col}"'
                 f'{" font-weight=\"700\"" if bold else ""}>{h(txt)}</text>')
    p.append("</svg>")
    return "".join(p)


def washing_legend(lang="en"):
    """Legend under the October figure: one line per layer, with a real example where it helps.
    Rewritten 29 Sep 2026 for the stacked design; the "one in eight" point is now in the text,
    spelled out, because ML found it unreadable in compressed form."""
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    sw = lambda fill, op: (f'<svg width="14" height="12"><rect x="0" y="1" width="14" height="10" '
                           f'style="fill:{_solid(fill, op)}"/></svg>')
    rows = [
        (sw("var(--c1)", .95), L("Floor", "Golv"),
         L("the job itself asks for a named AI skill. Example: a software developer required to use AI "
           "tools in coding.",
           "själva tjänsten kräver en namngiven AI-kompetens. Exempel: en systemutvecklare som ska ha "
           "erfarenhet av AI-verktyg i kodarbetet.")),
        (sw("var(--c1)", .38), L("Up to the ceiling", "Upp till taket"),
         L("AI terms elsewhere in the advertisement, and advertisements that only say \u201cAI\u201d "
           "but turn out, when read by hand, to be genuine AI roles. Example: a specialist advising on "
           "EU AI regulation.",
           "AI-termer på andra ställen i annonsen, och annonser som bara säger \u201dAI\u201d men vid "
           "manuell läsning visar sig gälla en verklig AI-tjänst. Exempel: en specialist som ger råd om "
           "EU:s AI-regler.")),
        (sw("var(--muted)", .32), L("AI talk", "AI-prat"),
         L("advertisements that only say \u201cAI\u201d and name no skill or tool, for instance an "
           "employer describing itself as AI-driven. We do not count these as demand.",
           "annonser som bara säger \u201dAI\u201d och inte anger någon kompetens eller något verktyg, "
           "till exempel en arbetsgivare som beskriver sig som AI-driven. Dem räknar vi inte som "
           "efterfrågan.")),
    ]
    lead = L("Floor + up to the ceiling = AI demand. Adding the AI talk gives every mention of AI.",
             "Golv + upp till taket = AI-efterfrågan. Med AI-pratet blir det alla som nämner AI.")
    items = "".join(
        f'<div style="display:flex;gap:8px;align-items:baseline;margin:2px 0">'
        f'<span style="flex:0 0 14px">{sw_}</span>'
        f'<span><b>{h(name)}</b>: {h(txt)}</span></div>' for sw_, name, txt in rows)
    return (f'<div class="bleg" style="font-size:8.9pt;line-height:1.35;color:var(--ink-2);'
            f'margin:4px 0 8px">{items}</div>')   # lead line dropped: the chart margin shows the sum


def washing_legend_lines(lang="en"):
    """Superseded 29 Sep 2026 by the stacked design; kept for the four-line chart."""
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    rows = [
        ('<svg width="22" height="10"><line x1="0" y1="5" x2="22" y2="5" stroke="var(--c1)" stroke-width="3"/></svg>',
         L("Floor", "Golv"),
         L("the job itself asks for a named AI skill. Example: a software developer required to use "
           "AI tools in coding.",
           "själva tjänsten kräver en namngiven AI-kompetens. Exempel: en systemutvecklare som ska ha "
           "erfarenhet av AI-verktyg i kodarbetet.")),
        ('<svg width="22" height="10"><rect x="0" y="0" width="22" height="10" fill="var(--c1)" opacity=".2"/>'
         '<line x1="0" y1="1" x2="22" y2="1" stroke="var(--c1)" stroke-width="1.5"/></svg>',
         L("Ceiling", "Tak"),
         L("also counts AI terms elsewhere in the advertisement, and the one in eight bare mentions "
           "of \u201cAI\u201d that turn out, when read by hand, to be genuine AI roles. Example: a "
           "specialist advising on EU AI regulation, whose advertisement names no AI technique. The "
           "blue band between floor and ceiling is our estimate of demand for AI skills.",
           "räknar också AI-termer på andra ställen i annonsen, och den var åttonde annons med bara "
           "ordet AI som vid manuell läsning visar sig gälla en verklig AI-tjänst. Exempel: en "
           "specialist som ger råd om EU:s AI-regler, vars annons inte nämner någon AI-teknik. Det "
           "blå bandet mellan golv och tak är vår bedömning av efterfrågan på AI-kompetens.")),
        ('<svg width="22" height="10"><line x1="0" y1="5" x2="22" y2="5" stroke="var(--c2)" stroke-width="3"/></svg>',
         L("Only mentions AI", "Nämner bara AI"),
         L("says \u201cAI\u201d but names no skill or tool, for instance an employer describing itself "
           "as AI-driven. The one in eight of these that are genuine AI roles are also counted in the "
           "ceiling.",
           "säger \u201dAI\u201d men anger ingen kompetens eller något verktyg, till exempel en "
           "arbetsgivare som beskriver sig som AI-driven. Den var åttonde av dessa som gäller en "
           "verklig AI-tjänst räknas också in i taket.")),
        ('<svg width="22" height="10"><line x1="0" y1="5" x2="22" y2="5" stroke="var(--muted)" '
         'stroke-width="2" stroke-dasharray="6 3"/></svg>',
         L("Every mention of AI", "Alla som nämner AI"),
         L("the naive count: every advertisement that mentions AI in any way, that is, those that "
           "only mention AI plus those that name a specific AI term. It is the simplest way to count "
           "\u201cAI jobs\u201d, and it overstates demand.",
           "den naiva räkningen: varje annons som nämner AI på något sätt, alltså de som bara nämner "
           "AI plus de som nämner en specifik AI-term. Det är det enklaste sättet att räkna "
           "\u201dAI-jobb\u201d, och det överskattar efterfrågan.")),
    ]
    items = "".join(
        f'<div style="display:flex;gap:8px;align-items:baseline;margin:3px 0">'
        f'<span style="flex:0 0 22px">{sw}</span>'
        f'<span><b>{h(name)}</b>: {h(txt)}</span></div>' for sw, name, txt in rows)
    return (f'<div class="bleg" style="font-size:8.9pt;line-height:1.35;color:var(--ink-2);'
            f'margin:4px 0 8px">{items}</div>')


def washing_tiles(t, lang="en"):
    """Three headline figures above the chart: the reader gets the month in three numbers
    before reading a line. Replaces the 28 Sep figures table, which repeated the chart."""
    ys, fl, ce, bd, _ = washing_series(t)
    L = (lambda a, b: b) if lang == "sv" else (lambda a, b: a)
    pc = (lambda v: f"{v:.2f}".replace(".", ",") + "<span> %</span>") if lang == "sv" else (lambda v: f"{v:.2f}<span>%</span>")
    # Examples added 28 Sep 2026 on ML's suggestion. Both are real 2024 Platsbanken ads from the
    # hand-labelled gold set (data/gold/gold_labels_master.json), paraphrased, employer unnamed:
    #   floor   -- ad 31438313, ".NET-utvecklare", live feed Sep 2026, floor=1 on github copilot,
    #              chatgpt, claude, llm, ai-agenter, all in the role text. Software developers are
    #              35% of September's floor ads, so this is the modal floor ad. ML chose it on
    #              28 Sep 2026 from five representative candidates, after rejecting a public-agency
    #              controller (odd) and an accountant.
    #   ceiling -- id 007e36a6ab..., "Forskare och specialist på AI regelverk"; gold tier ADJACENT
    #              (about-AI, ceiling only), stratum S1 bare-AI: it names no AI term, so it reaches
    #              the ceiling only through the hand-read share of the bare mentions. ML's example
    #              of a lawyer advising on AI regulation is exactly this tier.
    #   bare    -- no single ad; monitor.yaml: the band "is mostly company boilerplate".
    tiles = [("", L("Floor", "Golv"), fl[-1], L("ask for a named AI skill in the role itself",
                                                  "kräver en namngiven AI-kompetens i själva tjänsten"),
              L("Example: a software developer required to use AI tools in coding, with AI agents a plus.",
                "Exempel: en systemutvecklare som ska ha erfarenhet av AI-verktyg i kodarbetet, gärna också av AI-agenter.")),
             ("", L("Ceiling", "Tak"), ce[-1], L("AI terms anywhere, plus the one in eight bare mentions that are real AI roles",
                                                  "AI-termer var som helst, plus var åttonde allmänt AI-omnämnande som gäller en verklig AI-tjänst"),
              L("Example: a specialist advising on EU AI regulation; the ad names no AI technique.",
                "Exempel: en specialist som ger råd om EU:s AI-regler; annonsen nämner ingen AI-teknik.")),
             ("b", L("Only mentions AI", "Nämner bara AI"), bd[-1], L("name no specific AI skill or tool",
                                                                       "anger ingen specifik AI-kompetens eller AI-verktyg"),
              L("Typically the employer describing itself, not the job.",
                "Oftast arbetsgivaren som beskriver sig själv, inte tjänsten."))]
    cells = "".join(f'<div class="bstat {c}" style="padding:10px 12px 9px"><span class="stripe"></span><div class="bk">{h(k)}</div>'
                    f'<div class="bnum">{pc(v)}</div><div class="blab">{h(lab)}</div>'
                    f'<div class="blab" style="margin-top:6px;color:var(--muted);font-style:italic">{h(ex)}</div></div>'
                    for c, k, v, lab, ex in tiles)
    cap = L(f"Share of Swedish job advertisements, {ys[-1]} so far",
            f"Andel av svenska jobbannonser, {ys[-1]} hittills")
    return (f'<div class="bstats" style="grid-template-columns:repeat(3,1fr);gap:10px;margin:2px 0 10px">{cells}</div>'
            f'<p class="bsrc" style="margin:-6px 0 8px">{h(cap)}</p>')


def trend_svg(t):
    """Server-rendered static version of the AI-in-Demand trend (the hero panel is JS-drawn;
    this is the downloadable twin). Solid line to the last final year, dashed to the provisional year."""
    # Top line = the ceiling (30 Sep 2026); the whole-text line is drawn thin inside the range.
    ys = t["years"]; vs = t.get("ceiling_values") or t["values"]; ymax = t["ymax"]
    pf = int(t["provisionalFrom"]); n = len(ys)
    W, H = 640, 300
    x0, x1, top, bot = 46, 606, 22, 262
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - v / ymax * (bot - top)
    pts = [(X(i), Y(vs[i])) for i in range(n)]
    p = [f'<svg class="rankchart trend" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="AI in demand, share of Swedish job ads, {ys[0]} to {ys[-1]}">']
    for tk in t["yticks"]:
        gy = Y(tk)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-6}" y="{gy+3.5:.1f}" text-anchor="end">{tk:g}%</text>')
    for i, yr in enumerate(ys):
        if yr % 3 == 0 or i == n - 1:
            p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-8}" text-anchor="middle">{yr}</text>')
    area = " ".join(f'{x:.1f},{y:.1f}' for x, y in pts[:pf]) if pf else ""
    if pf:
        area = f'{pts[0][0]:.1f},{Y(0):.1f} ' + area + f' {pts[pf-1][0]:.1f},{Y(0):.1f}'
        p.append(f'<polygon class="trendarea" points="{area}"/>')
        p.append(f'<polyline class="trendline" points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in pts[:pf])}"/>')
    p.append(f'<polyline class="trenddash" points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in pts[pf-1:])}"/>')
    fv = t.get("floor_values")
    if fv and len(fv) == n:
        fpts = [(X(i), Y(fv[i])) for i in range(n)]
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in fpts[:pf])}" '
                 f'fill="none" stroke="var(--c2)" stroke-width="2"/>')
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in fpts[pf-1:])}" '
                 f'fill="none" stroke="var(--c2)" stroke-width="2" stroke-dasharray="4 3"/>')
    if t.get("ceiling_values"):
        npts = [(X(i), Y(t["values"][i])) for i in range(n)]
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in npts[:pf])}" '
                 f'fill="none" stroke="var(--muted)" stroke-width="1.4"/>')
        p.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in npts[pf-1:])}" '
                 f'fill="none" stroke="var(--muted)" stroke-width="1.4" stroke-dasharray="4 3"/>')
    lx, ly = pts[-1]
    p.append(f'<circle class="trenddot" cx="{lx:.1f}" cy="{ly:.1f}" r="4"/>')
    lab = "Ceiling (broadest measure) " if t.get("ceiling_values") else ""
    p.append(f'<text class="trendval" x="{lx-6:.1f}" y="{ly-8:.1f}" text-anchor="end">{lab}{vs[-1]:.2f}%</text>')
    p.append("</svg>")
    return "".join(p)

def squeeze_svg(els):
    """Two-line time series: the entry-level share of openings in least- vs most-AI-exposed
    occupations (employment-weighted occupations since v1.7). The vertical gap between the lines
    is the 'squeeze'; the aria label states its first and last value rather than a direction."""
    s = els["series"]; ymax = int(els["meta"]["ymax"]); n = len(s)
    W, H = 640, 292
    x0, x1, top, bot = 60, 540, 22, 250
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - v / ymax * (bot - top)
    p = [f'<svg class="rankchart squeeze" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Entry-level share of job openings in least- versus most-AI-exposed occupations, '
         f'{s[0]["year"]} to {s[-1]["year"]}; gap {s[0]["gap"]:+.1f} to {s[-1]["gap"]:+.1f} percentage points">']
    for t in range(0, ymax + 1, 10):
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-8}" y="{gy+3.5:.1f}" text-anchor="end">{t}%</text>')
    for i, r in enumerate(s):
        p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-12}" text-anchor="middle">{r["year"]}</text>')
    band = " ".join(f'{X(i):.1f},{Y(r["low"]):.1f}' for i, r in enumerate(s))
    band += " " + " ".join(f'{X(i):.1f},{Y(r["high"]):.1f}' for i, r in reversed(list(enumerate(s))))
    p.append(f'<polygon class="sqband" points="{band}"/>')
    lo_pts = " ".join(f'{X(i):.1f},{Y(r["low"]):.1f}' for i, r in enumerate(s))
    hi_pts = " ".join(f'{X(i):.1f},{Y(r["high"]):.1f}' for i, r in enumerate(s))
    p.append(f'<polyline class="sqlo" points="{lo_pts}"/>')
    p.append(f'<polyline class="sqhi" points="{hi_pts}"/>')
    for i, r in enumerate(s):
        p.append(f'<circle class="sqdot lo" cx="{X(i):.1f}" cy="{Y(r["low"]):.1f}" r="2.7"/>')
        p.append(f'<circle class="sqdot hi" cx="{X(i):.1f}" cy="{Y(r["high"]):.1f}" r="2.7"/>')
    last = s[-1]; xl = X(n - 1)
    p.append(f'<text class="sqval lo" x="{xl+8:.1f}" y="{Y(last["low"])+3:.1f}">{last["low"]:.0f}%</text>')
    p.append(f'<text class="sqval hi" x="{xl+8:.1f}" y="{Y(last["high"])+3:.1f}">{last["high"]:.0f}%</text>')
    p.append("</svg>")
    return "".join(p)

def working_conditions_block():
    """Working-environment view (dumbbell + gender lens). A sub-view inside the Outcomes module."""
    w = WORKCOND; mt = w["meta"]; conds = w["conditions"]
    _ctl = next(c for c in conds if c["code"] == "OlustAEO")   # the control gap quoted below
    views = "".join(dumbbell_svg(conds, g, active=(g == "all")) for g in ("all", "women", "men"))
    return f"""<div class="grouphdr" id="working-conditions" style="margin-top:36px">Working conditions and AI exposure</div>
  <p class="secintro" style="margin-top:4px">More AI-exposed occupations are the classic "active job": more mentally demanding, but with
    <b>more control</b> over one's work; harder to switch off after hours, yet more meaningful and markedly more
    positive about technology. Public survey data by occupation, set against DAIOE {h(mt['daioe_variant'])}
    ({h(mt['daioe_version'])}); descriptive, not causal, and a single cross-section: more-exposed work is also
    more qualified work, so part of every gap here is occupational composition rather than anything AI does.</p>
  <div class="lensmod">
    <div class="lensbar2"><span class="ll">Gender</span>
      <button class="gbtn on" data-g="all">All</button><button class="gbtn" data-g="women">Women</button><button class="gbtn" data-g="men">Men</button></div>
    <div class="dotwrap">{views}</div>
    <div class="dblegend"><span><i class="lo"></i>least-exposed occupations</span><span><i class="hi"></i>most-exposed occupations</span></div>
  </div>
  {figfooter("working_conditions.csv", f"{mt['wc_source']} × DAIOE {mt['daioe_variant']} {mt['daioe_version']}", svg_name="working_conditions.svg", next_up="with SCB's next work-environment survey wave")}
  <p class="prov" style="margin-top:10px">Toggle gender: the control gap narrows as exposure rises. In low-exposure jobs women
    report far less influence than men ({_ctl['women']['lo']:.0f}% vs {_ctl['men']['lo']:.0f}%); in high-exposure jobs it nearly closes ({_ctl['women']['hi']:.0f}% vs {_ctl['men']['hi']:.0f}%).</p>"""

def ordinal(n):
    """1 -> '1st', 2 -> '2nd', 3 -> '3rd', 4 -> '4th' (the rank is computed, never typed)."""
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

def exposure_section():
    """Module 1 — Exposure. Interpretable metric: the share of a country's jobs in the most
    AI-exposed occupations (top 25% of ISCO-08 2-digit groups by DAIOE's generative-AI composite,
    g2gen, v2025 since 8 Oct 2026), rather than an abstract mean score."""
    cc = CROSS; mt = cc["meta"]
    se = next(r for r in cc["countries"] if r["is_se"])
    xmax = 10 * (int(max(r["share"] for r in cc["countries"]) // 10) + 1)
    src = (f'DAIOE {mt["variant"]} {mt["daioe_version"]}; most-exposed = top 25% of occupations × Eurostat EU-LFS '
           f'employment {mt["weight_year"]} (a few countries: latest available, marked ’YY)')
    return f"""<div class="rule module-sec" id="exposure"><div class="wrap"><section>
  <p class="kicker">Module 1 · Exposure · which jobs sit in AI’s path</p>
  <h2 class="sec">How much of each country's work is AI-exposed?</h2>
  {folded(f"""<b>{se['share']:.0f}%</b> of Swedish jobs, more than four in ten, sit in the most AI-exposed quarter of occupations, and <b>exposure is not displacement</b>: it marks where AI overlaps with the work, not what follows from it. [[note]] DAIOE scores every occupation (ISCO-08) for how far generative AI overlaps with its tasks; since 8 October 2026 the Monitor uses its second-generation generative composite (g2gen, {h(mt['daioe_version'])}), of which only the ranking enters here. We label the <b>top 25% of occupations</b> by that score the most AI-exposed; the bars show the share of each country's jobs in them (Eurostat EU-LFS employment, <b>{h(mt['weight_year'])}</b>; a few countries use their latest year, marked ’YY). On displacement: in the lab's own firm-level panel for Sweden, Denmark and Portugal, exposure shows no robust association with total firm employment, and within firms what it predicts is a shift away from clerical and administrative work rather than broad job loss (AI Unboxed and Jobs, linked below). Where movement has appeared so far, it is in who is employed rather than in how many: at the most exposed employers, workers aged 22 to 25 have lost ground relative to older colleagues, through more separations rather than less hiring (the Same Storm, Different Boats paper).""", label="How exposure is measured, and what it says about displacement")}
  <div class="dotwrap">{barplot(nordic(cc['countries']), mt['mean_share'], xmax, mt['weight_year'], 'share', '.0f', mean_label=f"{mt['n_countries']}-country")}</div>
  {figfooter("cross_country.csv", src, "cross_country.svg", next_up="with the DAIOE v2026 release")}
  <div class="depth"><p class="dk">Sweden, in depth</p>
    <p class="secintro" style="margin:0"><b>{se['share']:.0f}%</b> of Swedish jobs are in the most AI-exposed
      occupations (the <b>top 25%</b> by generative-AI exposure), the <b>{ordinal(cc['countries'].index(se) + 1)}-highest of {h(mt['n_countries'])}</b>
      countries (mean {mt['mean_share']:.0f}%, seven of them outside the EU). The rank depends on where the line is drawn: Sweden is
      3rd at this quarter cut and 4th at a 20% cut, a 30% cut or a third, so read it as among the most
      exposed rather than as a precise placing.
      The occupation-by-occupation detail lives on the <a href="/daioe/">DAIOE</a> page, and Swedish employment is
      set against exposure over time in the <a href="#occupations-explorer">Occupations Explorer</a> below.</p></div>
  {related_research("exposure")}
</section></div></div>"""

def hero_exposure_panel(method_href, all_href):
    """Compact cross-country exposure chart for the hero. Added 4 Aug 2026.

    Both heroes used to open on the Swedish job-ad series, which taught the eye that this
    is a Swedish site before the reader reached the cards that say international headline,
    Sweden inside. The positioning line ("international context, Sweden in depth") was a
    claim the layout did not support. This figure carries it in one image: the reader sees
    a ranked field of countries and their eye lands on the highlighted Swedish bar.

    Only the leading dozen appear here. The full ranking is ~590px tall and would unbalance
    the hero grid, so it stays in Module 1 and this panel links to it. The caption says
    "among the highest", never a rank: Sweden's placing moves between 2nd and 5th depending
    on where the exposure cut is drawn, and that sensitivity is stated in Module 1."""
    cc = CROSS; mt = cc["meta"]
    rows = cc["countries"][:12]
    se = next(r for r in cc["countries"] if r["is_se"])
    xmax = 10 * (int(max(r["share"] for r in rows) // 10) + 1)
    src = (f'DAIOE {mt["variant"]} {mt["daioe_version"]} × Eurostat EU-LFS employment {mt["weight_year"]} · '
           f'{mt["n_countries"]} countries, leading 12 shown')
    return f"""<div class="panel">
    <div class="panelhead"><span class="ttl">AI exposure · share of jobs in the most exposed occupations</span>
      <span class="vint">{h(mt['n_countries'])} countries</span></div>
    <div class="panelbody">
      <p class="psub"><b>{se['share']:.0f}%</b> of Swedish jobs sit in the most AI-exposed quarter of occupations,
        among the highest of {h(mt['n_countries'])} countries (mean {mt['mean_share']:.0f}%). Exposure marks
        where AI overlaps with the work, not what follows from it.</p>
      <div class="dotwrap">{barplot(rows, mt['mean_share'], xmax, mt['weight_year'], 'share', '.0f', mean_label=f"{mt['n_countries']}-country")}</div>
      {figfooter("cross_country.csv", src, "cross_country.svg", method_href=method_href)}
      <p style="margin:12px 0 0"><a class="mono" style="font-size:12px" href="{all_href}">All {h(mt['n_countries'])} countries →</a></p>
    </div></div>"""

def sweden_trend_panel(method_href, title="Sweden, in depth · AI in Demand · share of Swedish job ads"):
    """The Swedish AI-in-Demand series. Moved out of the hero on 4 Aug 2026 and placed
    directly beneath it, where it reads as what it is: the depth cut that follows the
    international opener, and the one series here no other country's monitor can produce.

    The title is overridable because on the home page this panel sits under a heading that
    already says "Sweden, in depth", and repeating it two lines apart reads as an oversight."""
    # The headline sentence is computed from the same trend data the chart draws, never typed
    # in: hardcoded values here survived two freezes unchanged (still v1.1's 1.07%/0.52% after
    # the v1.3 move) until an external reviewer caught the mismatch against the stat tiles.
    t = TREND["trend"]; pf = t["provisionalFrom"]
    yr_c, ai_c, fl_c = t["years"][pf - 1], t["values"][pf - 1], t["floor_values"][pf - 1]
    yr_p, ai_p, fl_p = t["years"][-1], t["values"][-1], t["floor_values"][-1]
    tm = TREND["meta"]
    # Name what the part-year point actually covers. The archive advances one JobTech quarter
    # at a time, so "2026 so far" can stand unchanged for months; a reader who sees the same
    # 1.20% in September as in July should be able to see why (Magnus, 4 Sep 2026). The window
    # comes from refresh_trend.py's meta, i.e. from the same rows the point is computed from.
    cov = f' ({h(tm["part_coverage"])})' if tm.get("part_coverage") else ""
    # 30 Sep 2026 (ML): lead with the floor-to-ceiling range, the same numbers and the same
    # words as the brief, so a reader arriving from the brief's 1.5% finds 1.5% here.
    ce_c, ce_p = t["ceiling_values"][pf - 1], t["ceiling_values"][-1]
    # ML, 30 Sep 2026: say what the naive count would be, every ad that mentions AI in any form.
    nv_c = t["values"][pf - 1] + t["band_values"][pf - 1]
    nv_p = t["values"][-1] + t["band_values"][-1]
    return f"""<div class="panel">
    <div class="panelhead"><span class="ttl">{h(title)}</span>
      <span class="livechip"><i></i>live</span></div>
    <div class="panelbody"><p class="psub">We measure AI demand in job ads as a range. The floor counts ads that ask for
        AI in the job's own requirements; the ceiling, our broadest measure of AI demand written in words, adds AI
        terms anywhere in the ad, and the one in eight
        ads that only say \u201cAI\u201d which turn out, read by hand, to be genuine AI roles. In {yr_c} AI demand was
        between <b>{fl_c:.2f}%</b> and <b>{ce_c:.2f}%</b> of ads; {yr_p} so far{cov} runs higher, between
        <b>{fl_p:.2f}%</b> and <b>{ce_p:.2f}%</b> (provisional). Counting naively every ad that mentions AI in any
        form, a bare \u201cAI\u201d included, would bring the share to {nv_c:.2f}% in {yr_c} and {nv_p:.2f}% in
        {yr_p} so far; most of that difference is AI talk rather than demand. Ads naming an AI term anywhere, the thin middle line,
        reached {ai_c:.2f}% in {yr_c}, {tm["multiple"]:.0f} times the pooled {h(tm["base_years"]).replace("-", "\u2013")}
        level, with generative-AI skills now {tm["genai_share_of_ai_pct"]}% of them.</p>
      <svg id="trend" viewBox="0 0 640 300" role="img" aria-label="AI demand in Swedish job ads, floor to ceiling, 2006 onwards"></svg>
      <div class="legend"><span><i style="background:var(--c1)"></i>Ceiling (broadest measure)</span>
        <span><i style="background:var(--muted);height:2px"></i>AI term named anywhere</span>
        <span><i style="background:var(--c2)"></i>Floor: asks for AI in the role</span>
        <span class="mono" style="color:var(--muted);font-size:11px">╌ newest point provisional</span></div>
      {figfooter("ai_in_demand_trend.csv", f"JobTech / Platsbanken job ads (CC0), 2006 onwards · {h(tm['definition'])} term list · distinct advertisements", svg_name="ai_in_demand_trend.svg", method_href=method_href, next_up="tier split: built, integrated or simply used")}</div></div>"""

def livewindow_block():
    """The live 60-day window as its own labelled instrument. Never a point on the archive
    line: the JobStream flow is a different subset of ads and runs higher in level (splice
    check 2026-07-24), so the honest presentation is side-by-side, not spliced.

    The first sentence is COMPOSED from the figures, not stored beside them. It used to be one
    hand-written `sentence:` carrying "32,022", "1.57" and "0.80" as literal characters, which
    meant a refresh that advanced `asof` would have moved the date over three frozen numbers --
    strictly worse than being visibly stale, because the staleness would no longer show. The
    framing that follows is genuine prose about the two instruments and stays in monitor.yaml
    as `note`; it makes no numeric claim, so it does not need generating.

    When the window is behind, the block says so in the chip rather than dropping the numbers:
    a figure with an honest old date is worth more to a reader than a gap."""
    lw = LIVEWINDOW
    if not lw or lw.get("n") is None:
        return ""
    n = f"{int(lw['n']):,}"
    # 30 Sep 2026: no live CEILING until v1.7 is live. The feed scored every ad with the
    # ungated term list before v1.7 (the annual series is gated), so a ceiling built on it would
    # not be the annual chart's ceiling. Restore it after the v1.7 reseed.
    nm, fl = float(lw["names_pct"]), float(lw["floor_pct"])
    lead = (f"Of the {n} most recent job ads, {nm:.2f}% name an AI term somewhere in the ad "
            f"and {fl:.2f}% ask for one in the job itself, our floor")
    ci = ""
    if lw.get("names_ci") and lw.get("floor_ci"):
        nlo, nhi = lw["names_ci"]; flo, fhi = lw["floor_ci"]
        ci = (f" (95% intervals: floor {float(flo):.2f}–{float(fhi):.2f}, named anywhere "
              f"{float(nlo):.2f}–{float(nhi):.2f})")
    note = lw.get("note") or ""
    age = LIVEWINDOW_AGE
    chip = (f"last {int(lw.get('window_days', 60))} days, as of {h(str(lw['asof']))}"
            if LIVE_OK else
            f"last {int(lw.get('window_days', 60))} days, as of {h(str(lw['asof']))} · "
            f"not refreshed for {age} days")
    cls = "livechip" if LIVE_OK else "livechip stale"
    return f"""<div class="grouphdr" style="margin-top:26px">Right now · the live feed
      <span class="{cls}"><i></i>{chip}</span></div>
    <p class="secintro" style="margin-top:4px">{h(lead + ci + ".")} {h(note)}</p>"""


def titles_block():
    """Top occupation names among AI-skill ads + taxonomy-level churn (newcomers/cooled).
    Free-text titles (true neologisms) wait for the extraction layer; keep the flag honest."""
    tt = MONITOR.get("titles")
    if not tt:
        return ""
    tops = "".join(
        f'<div class="prod"><h3>{y["year"]}</h3><p>{h(" · ".join(y["items"]))}</p></div>'
        for y in tt["top"])
    def lst(block):
        return (f'<div class="prod"><h3>{h(block["label"])}</h3>'
                f'<p>{h(", ".join(block["items"]))}</p></div>')
    return f"""<div class="grouphdr" style="margin-top:26px">Who asks? Top advertisement titles
      <span class="preview-flag">◔ {h(tt['flag'])}</span></div>
    <p class="secintro" style="margin-top:4px">{h(tt['intro'])}</p>
    <div class="two" style="grid-template-columns:1fr 1fr 1fr">{tops}</div>
    <div class="two" style="grid-template-columns:1fr 1fr;margin-top:10px">{lst(tt['newcomers'])}{lst(tt['cooled'])}</div>
    <p class="psub" style="margin-top:6px">{h(tt['caveat'])}</p>"""



MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_FULL = ["January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December"]

def month_label(ym, full=False):
    """'2026-06' -> 'Jun 2026' (or 'June 2026'). The monthly chart's end label carries its
    own date so a reader cannot mistake the archive's latest 12-month mean for today's level:
    the live 60-day window below it is a different instrument and runs at a different value."""
    y, m = ym.split("-")
    return f"{(MONTH_FULL if full else MONTH_ABBR)[int(m) - 1]} {y}"

def monthly_svg(md):
    """The AI-skill share of Swedish vacancies at monthly resolution, 2006 to now.

    Faint line = the raw month, which is genuinely noisy (Swedish hiring collapses every July
    and again in December). Bold line = the 12-month trailing mean. Both are drawn because
    showing only the smoothed line would hide how little weight one month carries."""
    s = md["series"]; n = len(s); ymax = md["meta"]["ymax"]
    W, H = 640, 300
    x0, x1, top, bot = 46, 606, 22, 256
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - min(v, ymax) / ymax * (bot - top)
    # The geometry travels on the tag so the hover script reads the chart's own mapping
    # instead of keeping a second copy of these constants in JavaScript.
    p = [f'<svg class="rankchart monthly" viewBox="0 0 {W} {H}" role="img" '
         f'data-x0="{x0}" data-x1="{x1}" data-top="{top}" data-bot="{bot}" data-ymax="{ymax}" '
         f'aria-label="Share of Swedish job ads requiring an AI skill, by month, '
         f'{md["meta"]["first"]} to {md["meta"]["last"]}">']
    v = 0.0
    while v <= ymax + 1e-9:
        gy = Y(v)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-6}" y="{gy+3.5:.1f}" text-anchor="end">{v:g}%</text>')
        v += 0.5
    for i, r in enumerate(s):
        yy, mm = r["m"].split("-")
        if mm == "01" and int(yy) % 3 == 0:
            p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-8}" text-anchor="middle">{yy}</text>')
    # November 2022 is dated, not claimed: the marker says when the tool arrived, nothing about cause.
    for i, r in enumerate(s):
        if r["m"] == "2022-11":
            p.append(f'<line x1="{X(i):.1f}" y1="{top}" x2="{X(i):.1f}" y2="{bot}" '
                     f'stroke="var(--ink)" stroke-width="1" stroke-dasharray="3 3" opacity=".35"/>')
            p.append(f'<text class="tick" x="{X(i)+5:.1f}" y="{top+10}" text-anchor="start" '
                     f'opacity=".65">ChatGPT released</text>')
            break
    # 30 Sep 2026: the bold blue line is the CEILING (total), as on the annual chart; the
    # named-anywhere line is thin and muted inside the range. The faint line is the raw month
    # of the ceiling.
    raw = " ".join(f'{X(i):.1f},{Y(r["ceil"]):.1f}' for i, r in enumerate(s))
    p.append(f'<polyline points="{raw}" fill="none" stroke="var(--c1)" stroke-width="1" opacity=".32"/>')
    for key, colour, wd in (("ai_ma", "var(--muted)", 1.4), ("floor_ma", "var(--c2)", 2.2),
                            ("ceil_ma", "var(--c1)", 2.2)):
        pts = " ".join(f'{X(i):.1f},{Y(r[key]):.1f}' for i, r in enumerate(s))
        p.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="{wd}"/>')
    lx, ly = X(n - 1), Y(s[-1]["ceil_ma"])
    p.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="var(--c1)"/>')
    p.append(f'<text class="trendcov" x="{lx-6:.1f}" y="{ly-22:.1f}" text-anchor="end">'
             f'Ceiling (broadest measure), 12-mo mean, {month_label(md["meta"]["last"])}</text>')
    p.append(f'<text class="trendval" x="{lx-6:.1f}" y="{ly-9:.1f}" text-anchor="end">'
             f'{md["meta"]["last_ceil_ma"]:.2f}%</text>')
    p.append("</svg>")
    return "".join(p)


def monthly_block():
    """The annual series at monthly cadence: what turns a yearbook into a tracker."""
    m = MONTHLY["meta"]
    return (f'<div class="grouphdr" style="margin-top:26px">Month by month, {h(m["first"])} to '
            f'{h(m["last"])}</div>\n'
            f'<p class="secintro" style="margin-top:4px">The same measure at monthly resolution, '
            f'{m["n_months"]} months built on <b>{m["total_ads"]:,}</b> distinct advertisements. The faint line is the raw '
            f'month of the ceiling and the bold lines are 12-month trailing means: the ceiling (broadest measure) in blue, '
            f'the floor in orange, and the thin grey line between them the ads naming an AI term anywhere. A single month carries little weight, because Swedish hiring falls '
            # The level is DATED, never "now": the archive advances one JobTech quarter at a
            # time, so between releases this number stands still while the live window below
            # keeps moving (1.18% vs 1.14% read as a contradiction until 4 Sep 2026).
            f'sharply every July and again in December, so the trend is the line to read. On that basis '
            f'AI demand lies between <b>{m["last_floor_ma"]:.2f}%</b> (floor) and <b>{m["last_ceil_ma"]:.2f}%</b> '
            f'(ceiling, total) in {month_label(m["last"], full=True)}, the latest month in the quarterly archive; '
            f'the live feed below tracks the weeks since.</p>\n'
            # The two-lines explainer sits with this chart (moved 12 Aug 2026, Lydia's review):
            # it had floated between the stat tiles and this section, two scrolls from either
            # chart that actually draws the two lines.
            + f'<p class="psub" style="margin-top:6px">{h(MONITOR["captions"]["guard"])}</p>\n'
            + note(
                '<b>This chart, like the whole Monitor, counts each distinct advertisement once.</b> '
                'That matters for the 2022 to 2023 dip: Swedish employers, mostly staffing, care and '
                'door-to-door sales agencies, repost the same advertisement many times, and that practice '
                'grew sharply and then receded. Counted this way the share drifts 7% from 2021 to 2023, '
                'against the 30% collapse a raw record count shows. The rise since 2024 survives either way.',
                'Repeat postings are 13% of all records in 2008, 33% in 2021, 49% in 2023 and 29% in 2025. '
                'Because AI ads are repeated at about half that rate, the denominator swells faster than the '
                'numerator exactly when the dip appears. On distinct advertisements the share runs 0.81% in '
                '2021, 0.78% in 2022 and 0.75% in 2023; the raw-record series is kept alongside as the '
                'robustness line. Total advertisement volume also fell over the same period as hiring cooled '
                'with the rate rises that began in April 2022 (the downturn our Same Storm, Different Boats '
                'paper works with), so the denominator moves with the cycle as well.',
                'Where the dip goes when you count each advertisement once')
            + f'<div class="dotwrap">{monthly_svg(MONTHLY)}</div>\n'
            # The series travels with the chart so app.js can give it the same hover readout
            # as the hero trend chart (Magnus, 4 Sep 2026). One source dict for both: the SVG
            # above and this payload are rendered from MONTHLY in the same build.
            + '<script type="application/json" id="aiel-monthly">'
            + json.dumps({"m": [r["m"] for r in MONTHLY["series"]],
                          "ai": [r["ai"] for r in MONTHLY["series"]],
                          "ai_ma": [r["ai_ma"] for r in MONTHLY["series"]],
                          "floor_ma": [r["floor_ma"] for r in MONTHLY["series"]],
                          "ceil": [r["ceil"] for r in MONTHLY["series"]],
                          "ceil_ma": [r["ceil_ma"] for r in MONTHLY["series"]],
                          "ads": [r["ads"] for r in MONTHLY["series"]]},
                         separators=(",", ":"))
            + '</script>\n'
            # Three lines on the flagship chart were identified only in prose, by colour name.
            # A legend beats "the blue line" for anyone reading out of order, printing, or
            # colour-blind; the faint raw series needed naming most, since it is the one a
            # reader mistakes for noise in the data rather than in hiring.
            + '<div class="dblegend">'
              '<span><i style="background:var(--c1)"></i>ceiling (broadest measure), 12-month mean</span>'
              '<span><i style="background:var(--muted);height:2px"></i>AI term named anywhere, 12-month mean</span>'
              '<span><i style="background:var(--c2)"></i>asks for it in the role (floor), 12-month mean</span>'
              '<span><i style="background:var(--c1);opacity:.32"></i>ceiling, single month, unsmoothed</span>'
              '</div>\n'
            + figfooter("monthly_ai_share.csv",
                        # The monthly block states the definition IT was built from, which is
                        # not necessarily the site's. DEF_LABEL here is what let a v1.4 monthly
                        # series be published under a v1.5 footer on 19 Aug 2026.
                        f'{h(m["source"])}, {h(m["first"])} to {h(m["last"])} · '
                        f'{h(m.get("definition", DEF_LABEL))} term list · distinct advertisements',
                        "monthly_ai_demand.svg"))


def jobquality_svg(jq, lang="en"):
    """Three gap lines in percentage points: AI-skill ads minus everything else, on full-time,
    permanent and regular employment. Zero is drawn heavy, because the permanent line crosses it."""
    s = jq["series"]; n = len(s)
    lo, hi = jq["meta"]["ymin"], jq["meta"]["ymax"]
    W, H = 640, 300
    x0, x1, top, bot = 52, 522, 24, 254
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    p = [f'<svg class="rankchart jobq" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Gap in percentage points between AI-skill job ads and all other ads on '
         f'full-time, permanent and regular employment, {s[0]["year"]} to {s[-1]["year"]}">']
    t = lo - (lo % 5)
    while t <= hi:
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-7}" y="{gy+3.5:.1f}" text-anchor="end">{t:+g}</text>'.replace(">+0<", ">0<"))
        t += 5
    zy = Y(0)
    p.append(f'<line x1="{x0}" y1="{zy:.1f}" x2="{x1}" y2="{zy:.1f}" stroke="var(--ink)" '
             f'stroke-width="1.4" opacity=".55"/>')
    for i, r in enumerate(s):
        p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-10}" text-anchor="middle">{r["year"]}</text>')
    _sv = lang == "sv"
    for key, colour, lab in (("ft_gap", "var(--c1)", "heltid" if _sv else "full-time"),
                             ("pm_gap", "var(--c2)", "tillsvidare" if _sv else "permanent"),
                             ("rg_gap", "var(--c3)", "vanlig anst." if _sv else "regular")):
        pts = " ".join(f'{X(i):.1f},{Y(r[key]):.1f}' for i, r in enumerate(s))
        p.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.4"/>')
        ly = Y(s[-1][key])
        p.append(f'<circle cx="{X(n-1):.1f}" cy="{ly:.1f}" r="3.5" fill="{colour}"/>')
        p.append(f'<text class="tick" x="{X(n-1)+7:.1f}" y="{ly+3.5:.1f}" text-anchor="start" '
                 f'fill="{colour}">{lab} {s[-1][key]:+.0f}</text>')
    p.append("</svg>")
    return "".join(p)


# Issues whose content is Swedish only: the standing subtitle promises "international trends",
# which these issues do not have (fresh-eyes critique, 2 Nov 2026).
SWEDEN_ONLY_THEMES = {"jobquality", "review"}


def jobquality_within_svg(jq, lang="en"):
    """The brief's contract chart (2 Nov 2026): AI-skill ads minus what other ads in the SAME
    occupation offer, in percentage points, on full-time and permanent. Composition is taken out
    by the shift-share in ai-monitor scripts/decompose_job_quality.py, so what is left is the
    terms themselves. The Monitor page keeps the raw gap chart (jobquality_svg)."""
    s = jq["series"]; n = len(s); _sv = lang == "sv"
    if any("ft_within" not in r for r in s):
        raise SystemExit("jobquality_within_svg: job_quality.yaml has no decomposition. Run "
                         "ai-monitor scripts/decompose_job_quality.py, then scripts/refresh_job_quality.py.")
    lo, hi = -5, 5
    W, H = 640, 150
    x0, x1, top, bot = 52, 522, 10, 122
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    p = [f'<svg class="rankchart jobq" viewBox="0 0 {W} {H}" role="img" aria-label="'
         + (f'AI-annonser minus andra annonser i samma yrke, procentenheter, heltid och tillsvidare, '
            f'{s[0]["year"]}–{s[-1]["year"]}' if _sv else
            f'AI-skill ads minus other ads in the same occupation, percentage points, full-time and '
            f'permanent, {s[0]["year"]} to {s[-1]["year"]}') + '">']
    for t in (-4, -2, 0, 2, 4):
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        lab = "0" if t == 0 else f"{t:+d}".replace("-", "−")
        p.append(f'<text class="tick" x="{x0-7}" y="{gy+3.5:.1f}" text-anchor="end">{lab}</text>')
    zy = Y(0)
    p.append(f'<line x1="{x0}" y1="{zy:.1f}" x2="{x1}" y2="{zy:.1f}" stroke="var(--ink)" '
             f'stroke-width="1.4" opacity=".55"/>')
    for i, r in enumerate(s):
        p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-10}" text-anchor="middle">{r["year"]}</text>')
    for key, colour, lab in (("ft_within", "var(--c1)", "heltid" if _sv else "full-time"),
                             ("pm_within", "var(--c2)", "tillsvidare" if _sv else "permanent")):
        pts = " ".join(f'{X(i):.1f},{Y(r[key]):.1f}' for i, r in enumerate(s))
        p.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.4"/>')
        ly = Y(s[-1][key])
        v = f"{s[-1][key]:+.1f}".replace("-", "−")
        if _sv:
            v = v.replace(".", ",")
        p.append(f'<circle cx="{X(n-1):.1f}" cy="{ly:.1f}" r="3.5" fill="{colour}"/>')
        p.append(f'<text class="tick" x="{X(n-1)+7:.1f}" y="{ly+3.5:.1f}" text-anchor="start" '
                 f'fill="{colour}">{lab} {v}</text>')
    p.append("</svg>")
    return "".join(p)


def review_svg(yr, lang="en"):
    """The December brief's exhibit (rebuilt 30 Nov 2026 after ML found the six-sparkline
    version unclear and dull). Two parts:

    1. Four large numbers: how far USE got in 2026 (SCB), each with its earliest comparable
       value. Numbers, not sparklines, because three points on six separate scales made 53% of
       people and 0.6% of job ads look like the same slope.
    2. One hero chart: the share of job ads whose role asks for a named AI skill (strict floor,
       distinct ads), office professions against all occupations, 2020 to 2026, ON ONE AXIS, so
       the reader sees office jobs catch up with the average. Both lines come from the same
       file and columns (refresh_year_review.py), so they are like for like.

    A part-year point is hollow. Every value is read from data/year_review.yaml."""
    _sv = lang == "sv"
    def fmt(v, dec):
        t = f"{v:.{dec}f}"
        return t.replace(".", ",") if _sv else t
    pop, firms, ads, off = yr["population"], yr["firms"], yr["ads"], yr["groups"]["office"]
    yrs = yr["meta"]["years"]
    ga, gy, gw, fs = (pop["genai_all"]["series"], pop["genai_young"]["series"],
                      pop["genai_work"]["series"], firms["series"])
    pc = " procent" if _sv else "%"
    tiles = [
        (ga, "har provat generativ AI, 16–\u206074\u00a0år" if _sv else "have tried generative AI, ages 16–\u206074", ""),
        (gy, "av de unga, 16–\u206024\u00a0år" if _sv else "of young people, ages\u00a016–\u206024", ""),
        (gw, "av de sysselsatta använder den i arbetet" if _sv else "of the employed use it at work", ""),
        (fs, "av företagen med 10+ anställda använder AI" if _sv else "of firms with 10+ staff use AI",
         "*" if any(r.get("break") for r in fs) else ""),
    ]
    t = ['<div class="ytiles">']
    for ser, lab, star in tiles:
        first, last = ser[0], ser[-1]
        t.append(f'<div class="ytile"><span class="ynum">{last["pct"]}%{star}</span>'
                 f'<span class="ylab">{h(lab)}</span>'
                 f'<span class="yfrom">{"från" if _sv else "from"} {first["pct"]}{pc} {"år" if _sv else "in"} {first["year"]}</span></div>')
    t.append("</div>")

    allj = ads["all_occupations"]; offs = off["series"]
    years = [r["year"] for r in allj]
    if years != [r["year"] for r in offs]:
        raise SystemExit("review_svg: office and all-occupation series cover different years")
    W, H = 900, 262
    x0, x1, top, bot = 74, 700, 32, 226
    hi = 0.1 * (int(max(r["floor_pct"] for r in allj + offs) / 0.1) + 1)
    X = lambda y: x0 + years.index(y) / (len(years) - 1) * (x1 - x0)
    Y = lambda v: bot - v / hi * (bot - top)
    cap = ("Andel jobbannonser där tjänsten kräver en namngiven AI-kompetens, procent" if _sv
           else "Share of job ads whose role asks for a named AI skill, %")
    p = [f'<svg class="rankchart review" viewBox="0 0 {W} {H}" role="img" aria-label="{h(cap)}">',
         f'<text x="{x0 - 40}" y="14" style="font-size:12.5px" fill="var(--ink-2)">{h(cap)}</text>']
    k = 0.0
    while k <= hi + 1e-9:
        gy_ = Y(k)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy_:.1f}" x2="{x1}" y2="{gy_:.1f}"/>')
        p.append(f'<text class="tick" x="{x0 - 8}" y="{gy_ + 4:.1f}" text-anchor="end" style="font-size:12px">{fmt(k, 1)}</text>')
        k += 0.1 if hi <= 0.8 else 0.2
    for y in years:
        p.append(f'<text class="tick" x="{X(y):.1f}" y="{bot + 20:.1f}" text-anchor="middle" style="font-size:12.5px">{y}</text>')
    lines = [(allj, "var(--ink-3, #8a8f98)", "Alla yrken" if _sv else "All jobs", 1),
             (offs, "var(--c2)", (off["chart_sv"] if _sv else off["chart_en"]), -1)]
    for ser, col, name, side in lines:
        pts = [(X(r["year"]), Y(r["floor_pct"]), r) for r in ser]
        p.append('<polyline fill="none" stroke="' + col + '" stroke-width="3.2" points="'
                 + " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts) + '"/>')
        for x, y, r in pts:
            fill = "var(--paper, #fff)" if r.get("part") else col
            p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.4" fill="{fill}" stroke="{col}" stroke-width="2"/>')
        # Value labels: all jobs above its line, office below it, except at the end where the
        # lines meet and the order flips. The last point carries the series name beside it.
        for i, (x, y, r) in enumerate((pts[0], pts[-2])):
            dy = -12 if side > 0 else 22
            # The first label sits right of its point so it clears the axis ticks.
            anc, x = ("start", x + 6) if i == 0 else ("middle", x)
            p.append(f'<text x="{x:.1f}" y="{y + dy:.1f}" text-anchor="{anc}" style="font-size:13px;font-weight:700" '
                     f'fill="{col}">{fmt(r["floor_pct"], 2)}</text>')
        lx, ly, lr = pts[-1]
        p.append(f'<text x="{lx + 12:.1f}" y="{ly + (16 if side > 0 else -6):.1f}" style="font-size:14px;font-weight:700" '
                 f'fill="{col}">{fmt(lr["floor_pct"], 2)}  {h(name)}</text>')
    p.append("</svg>")
    return "".join(t) + "".join(p)


def jobquality_block():
    """Job quality in AI-skill ads: the premium is narrowing, and on contracts it has reversed."""
    m = JOBQ["meta"]
    return (f'<div class="grouphdr" style="margin-top:26px">Are AI jobs better jobs?</div>\n'
            f'{mdelta_jobquality()}\n'
            f'<p class="secintro" style="margin-top:4px">Job ads carry structured fields describing the post '
            f'itself, so we can ask whether a vacancy that requires an AI skill offers better terms than '
            f'everything else advertised the same year. The chart shows the gap in percentage points, '
            f'AI-skill ads minus all other ads, on three measures.</p>\n'
            f'<div class="dotwrap">{jobquality_svg(JOBQ)}</div>\n'
            + note(
                f'AI-skill posts have always been more often full-time, but the advantage is closing: '
                f'<b>{m["ft_gap_first"]:+.0f}pp</b> in {m["first_year"]} against '
                f'<b>{m["ft_gap_last"]:+.0f}pp</b> in {m["last_year"]}. On permanent contracts the advantage '
                f'has not merely narrowed, it has <b>reversed</b>: AI-skill ads were '
                f'{m["pm_gap_first"]:+.0f}pp more often open-ended in {m["first_year"]}, and '
                f'{m["pm_gap_last"]:+.0f}pp less often by {m["last_year"]}. Read this as description, not as '
                f'a finding about what AI does to job quality: <b>composition alone could produce the whole '
                f'reversal</b>, and nothing here holds occupation fixed.',
                f'The series crossed zero in {m["pm_flip_year"]}. It does not compare like with like, because '
                f'AI-skill ads sit in different occupations from the average vacancy and AI demand has been '
                f'spreading out of a specialist niche into ordinary hiring over exactly this period. What the '
                f'series does survive is deduplication: counting each advertisement once rather than once per '
                f'posting moves every gap by under 2pp, so it is not an artefact of employers reposting.',
                'Why composition could explain this, and what it survives')
            # job_quality.csv, not job_quality_v11.csv. The _v11 name is the SOURCE file in
            # the ai-monitor repo (data/free_cuts/job_quality_v11.csv); this footer offers a
            # public download, and the export below writes job_quality.csv. The two names
            # diverged, so every reader who clicked it got a 404 and Search Console reported
            # "Blocked due to other 4xx issue" on 7 Aug 2026. scripts/check_links.py now fails
            # the build on any internal link that does not resolve.
            + figfooter("job_quality.csv",
                        f'{h(m["source"])}, {m["first_year"]} to {m["last_year"]} · complete years only'
                        f' · distinct advertisements',
                        "job_quality.svg"))


def governance_svg(g):
    """Counts, not shares: the band is small enough that a share hides the shape."""
    s = g["series"]; n = len(s); ymax = g["meta"]["ymax"]
    # H allows two label rows below the plot: the year, and the part-year note under it.
    W, H = 640, 276
    x0, x1, top, bot = 52, 560, 22, 214
    bw = (x1 - x0) / n * 0.62
    Y = lambda v: bot - v / ymax * (bot - top)
    p = [f'<svg class="rankchart gov" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Job ads in the AI governance and compliance band, '
         f'{s[0]["year"]} to {s[-1]["year"]}">']
    for t in range(0, ymax + 1, 50):
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-7}" y="{gy+3.5:.1f}" text-anchor="end">{t}</text>')
    for i, r in enumerate(s):
        cx = x0 + (i + 0.5) * (x1 - x0) / n
        y = Y(r["n"])
        partial = r.get("partial")
        p.append(f'<rect x="{cx-bw/2:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bot-y:.1f}" '
                 f'fill="var(--c1)"{' opacity="0.55"' if partial else ''}/>')
        p.append(f'<text class="tick" x="{cx:.1f}" y="{y-5:.1f}" text-anchor="middle">{r["n"]}</text>')
        p.append(f'<text class="tick" x="{cx:.1f}" y="{H-28}" text-anchor="middle">'
                 f'{r["year"]}{"*" if partial else ""}</text>')
        if partial:
            # A half-year bar drawn at full height, taller than the full year before it, needs
            # to say so inside the figure: the asterisk had no key anywhere on the page. It sits
            # UNDER THE YEAR it annotates. It used to sit at the top of the plot, where it
            # collided with the value label of any bar tall enough to reach it -- which the 2026
            # bar was, exactly (Magnus, 4 Aug).
            p.append(f'<text class="tick" x="{cx:.1f}" y="{H-13}" text-anchor="middle" '
                     f'style="font-size:8.5px">part-year (H1)</text>')
    p.append("</svg>")
    return "".join(p)


def governance_block():
    m = GOV["meta"]
    return ('<div class="grouphdr" style="margin-top:26px">How fast is AI-governance language '
            'entering job ads?</div>\n'
            '<p class="secintro" style="margin-top:4px">A separate band counts ads that mention '
            'the vocabulary of AI <b>governance</b>: responsible AI, AI ethics, AI safety, AI '
            'governance and the AI Act. It has been computed since the series began and never '
            'shown. There were none in '
            f'2018 and {m["last_n"]} in the whole of {m["last_year"]}; the first half of 2026 '
            f'alone has <b>{m["h1_2026_n"]}</b>, which is {m["h1_2026_pct"]:.1f}% of all AI ads '
            f'against {m["last_pct"]:.1f}% across {m["last_year"]} as a whole: the share has nearly '
            'doubled in half a year.</p>\n'
            + note(
                '<b>Read this as language, not as jobs.</b> Unlike our headline series, this band '
                'counts any mention rather than a requirement of the role, and <b>a hand-check of every '
                'ad in the 2026 band found that 95% mention governance only in passing</b>, usually an '
                'employer\u2019s boilerplate about building responsible AI in posts for engineers, project '
                'managers and designers. What is rising fast is how often the language of AI regulation '
                'appears in Swedish hiring copy, which is worth knowing. It is not a count of governance '
                'jobs, and we do not have one.',
                'Only ten of those ads name governance in the headline. The hand-check read the 199 '
                'RECORDS in the band; the chart plots the 185 distinct advertisements they reduce to, '
                'a difference of 14 repeat postings. The hand-check called 33 of the 199 repeats, which '
                'is more than the deduplication finds, because it recognised as the same posting some '
                'advertisements that differ in headline, employer name or opening text \u2014 the fields '
                'the dedup key uses. The published figure is therefore the conservative one.',
                'What the hand-check of all 199 ads found')
            + f'<div class="dotwrap">{governance_svg(GOV)}</div>\n'
            + figfooter("ai_governance.csv",
                        f'{h(m["source"])}, {m["first_year"]} to first half of 2026'
                        f' · distinct advertisements',
                        "ai_governance.svg"))


def vocabulary_svg(v):
    """Four families as a share of all term hits, period by period. The point of the chart is
    that the early periods are dominated by words nobody uses now."""
    s = v["series"]; n = len(s)
    W, H = 640, 300
    x0, x1, top, bot = 46, 486, 22, 252
    ymax = 70
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda val: bot - min(val, ymax) / ymax * (bot - top)
    p = [f'<svg class="rankchart vocab" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Share of AI term matches by vocabulary family, {s[0]["p"]} to {s[-1]["p"]}">']
    for t in range(0, ymax + 1, 10):
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-6}" y="{gy+3.5:.1f}" text-anchor="end">{t}%</text>')
    for i, r in enumerate(s):
        if r["p"].isdigit() and int(r["p"]) % 4 == 0:
            p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-8}" text-anchor="middle">{r["p"]}</text>')
    # Five families since 19 Aug 2026. autonomy was the ENTIRE unplotted residual -- true
    # "other" is 0.0% in every period -- so the caption's "up to 17% fall outside these four
    # families" was a sentence about one named thing the chart declined to name. Its shape is a
    # finding: 17.2% of term hits in 2016, 0.9% by 2026-Q2, displaced by ML and then generative.
    lines = (("ml", "var(--c1)", "machine learning"),
             ("early", "var(--c2)", "early terms"),
             ("genai", "var(--c3)", "generative"),
             ("generic", "var(--c4)", "\u0022AI\u0022 itself"),
             ("autonomy", "var(--warn)", "robotics & autonomy"))
    for key, colour, _ in lines:
        pts = " ".join(f'{X(i):.1f},{Y(r[key]):.1f}' for i, r in enumerate(s))
        p.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.2"/>')
        p.append(f'<circle cx="{X(n-1):.1f}" cy="{Y(s[-1][key]):.1f}" r="3.5" fill="{colour}"/>')
    # end labels collide when two families finish at a similar level; push them apart
    placed = []
    for key, colour, lab in sorted(lines, key=lambda L: Y(s[-1][L[0]])):
        ly = Y(s[-1][key])
        while any(abs(ly - q) < 12 for q in placed):
            ly += 12
        placed.append(ly)
        p.append(f'<text class="tick" x="{X(n-1)+7:.1f}" y="{ly+3.5:.1f}" text-anchor="start" '
                 f'fill="{colour}">{lab}</text>')
    p.append("</svg>")
    return "".join(p)


def vocabulary_block():
    m = VOCAB["meta"]
    return ('<div class="grouphdr" style="margin-top:26px">Is this a 2026 word list applied '
            'backwards?</div>\n'
            '<p class="secintro" style="margin-top:4px">The standing objection to any long AI '
            'series is that today\u2019s vocabulary is being read into yesterday\u2019s ads. The '
            'ads answer it. In 2006 the words were '
            f'<b>{m["early_first"]:.0f}%</b> data mining, expert systems and their kin, terms '
            f'almost nobody advertises for now ({m["early_last"]:.1f}% in the latest period). '
            'Machine-learning vocabulary took over from about 2016, and the generative vocabulary '
            f'is absent before 2022 and is <b>{m["genai_last"]:.0f}%</b> of all term matches '
            'today. The list is not anachronistic; the language turned over, and the measure '
            'follows it.</p>\n'
            f'<div class="dotwrap">{vocabulary_svg(VOCAB)}</div>\n'
            '<p class="psub" style="margin-top:6px">Shares of '
            f'{m["total_term_hits"]:,} term matches, in five families that between them account '
            'for every match. For display, product '
            'names and words with an older everyday sense are counted only from the year they '
            'acquired their AI meaning, so the chart does not show a 2006 ad matching a model '
            'released in 2023; the published series is frozen and unchanged.</p>\n'
            + figfooter("vocabulary.csv", f'{h(m["source"])}, {m["first"]} to {m["last"]}',
                        "vocabulary.svg"))


def occupations_block():
    """Where AI demand actually sits. The national share is an average over a very skewed
    distribution; this is the distribution. Reuses barplot with the national floor as the
    reference line, so every bar is read against the headline number."""
    o = OCCUP
    m = o["meta"]
    xmax = int(max(r["share"] for r in o["top"])) + 1
    bars = barplot(o["top"] + o["zero"], m["national"], xmax, 0, "share", ".1f",
                   mean_label="Sweden")
    return f"""<div class="grouphdr" id="occupations" style="margin-top:30px">Where the demand sits
      <span class="preview-flag">◔ Occupations · {h(str(m['year']))}</span></div>
    <p class="secintro" style="margin-top:4px">{h(o['lede'])}</p>
    <div class="dotwrap">{bars}</div>
    <p class="psub" style="margin-top:6px">{h(o['caveat'])} The line marks the national figure,
      {m['national']}%.</p>
    {figfooter("occupations_ai_demand.csv", f"{h(m['source'])} · {h(str(m['year']))}",
               svg_name="occupations_ai_demand.svg",
               next_up="annually, with the JobTech year files")}"""


def outside_it_svg():
    """Two lines on one axis: professional office jobs against other jobs outside IT, strict
    measure, 2020 onwards. Same drawing as the December brief's chart (review_svg); IT is left
    out because it carries half of all AI-skill ads and would flatten everything else."""
    off, oth = OUTIT["series"]["office"], OUTIT["series"]["other"]
    years = [r["year"] for r in off]
    if years != [r["year"] for r in oth]:
        raise SystemExit("outside_it_svg: series cover different years")
    W, H = 900, 262
    x0, x1, top, bot = 74, 700, 32, 226
    hi = 0.1 * (int(max(r["floor_pct"] for r in off + oth) / 0.1) + 1)
    X = lambda y: x0 + years.index(y) / (len(years) - 1) * (x1 - x0)
    Y = lambda v: bot - v / hi * (bot - top)
    p = [f'<svg class="rankchart review" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Share of job ads requiring a named AI skill, professional office jobs against other jobs outside IT">']
    k = 0.0
    while k <= hi + 1e-9:
        p.append(f'<line class="grid" x1="{x0}" y1="{Y(k):.1f}" x2="{x1}" y2="{Y(k):.1f}"/>')
        p.append(f'<text class="tick" x="{x0 - 8}" y="{Y(k) + 4:.1f}" text-anchor="end" style="font-size:12px">{k:.1f}</text>')
        k += 0.1
    for y in years:
        p.append(f'<text class="tick" x="{X(y):.1f}" y="{bot + 20:.1f}" text-anchor="middle" style="font-size:12.5px">{y}</text>')
    # Names on two lines under the end value, so they fit the right margin (clipped on one line).
    for ser, col, name, side in ((oth, "var(--ink-3, #8a8f98)", ("Other jobs", "outside IT"), 1),
                                 (off, "var(--c2)", ("Professional", "office jobs"), -1)):
        pts = [(X(r["year"]), Y(r["floor_pct"]), r) for r in ser]
        p.append(f'<polyline fill="none" stroke="{col}" stroke-width="3.2" points="'
                 + " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts) + '"/>')
        for x, y, r in pts:
            fill = "var(--paper, #fff)" if r.get("part") else col
            p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.4" fill="{fill}" stroke="{col}" stroke-width="2"/>')
        x, y, r = pts[0]
        p.append(f'<text x="{x + 6:.1f}" y="{y + (-12 if side > 0 else 22):.1f}" style="font-size:13px;font-weight:700" fill="{col}">{r["floor_pct"]:.2f}</text>')
        lx, ly, lr = pts[-1]
        p.append(f'<text x="{lx + 12:.1f}" y="{ly + 5:.1f}" style="font-size:14px;font-weight:700" fill="{col}">{lr["floor_pct"]:.2f}</text>')
        for i, part in enumerate(name):
            p.append(f'<text x="{lx + 12:.1f}" y="{ly + 22 + 15 * i:.1f}" style="font-size:12.5px;font-weight:700" fill="{col}">{h(part)}</text>')
    p.append("</svg>")
    return "".join(p)


def outside_it_block():
    """AI demand outside IT (ML, 4 Dec 2026). Half of all AI-skill ads are IT jobs, so the national
    share is carried by IT; outside it, professional office jobs have moved from below other
    jobs to about twice their share. Each phrase is guarded so a new vintage cannot leave it stale."""
    m = OUTIT["meta"]; off = {r["year"]: r for r in OUTIT["series"]["office"]}
    oth = {r["year"]: r for r in OUTIT["series"]["other"]}; it = {r["year"]: r for r in OUTIT["series"]["it"]}
    y1, y0 = m["last_year"], min(off)
    ratio = off[y1]["floor_pct"] / oth[y1]["floor_pct"]
    if not 1.8 <= ratio < 2.3:
        raise SystemExit(f"outside_it_block: office is {ratio:.2f}x other non-IT jobs, not 'about twice'. Reword.")
    if not 45 <= m["it_share_of_ai_ads_last_year"] <= 55:
        raise SystemExit("outside_it_block: IT no longer holds about half of AI-skill ads. Reword.")
    _pre = [y for y in off if y < y1 - 1]
    if not all(off[y]["floor_pct"] <= oth[y]["floor_pct"] + 0.005 for y in _pre):
        raise SystemExit("outside_it_block: office jobs were not at or below other jobs before the rise. Reword.")
    mo = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"][m["last_year_months"] - 1]
    return f"""<div class="grouphdr" id="outside-it" style="margin-top:30px">Outside IT
      <span class="preview-flag">◔ Office jobs · {y0}–{y1}</span></div>
    <p class="secintro" style="margin-top:4px">About half of all job ads that require a named AI skill are IT jobs
      ({m['it_share_of_ai_ads_last_year']}% in {y1}, where {it[y1]['floor_pct']:.1f}% of IT ads ask for one), so the
      national share is carried by IT. Outside IT, professional office jobs in finance, administration and law asked
      for AI skills no more often than other jobs until {y1 - 2}. In {y1} they do so about twice as often:
      <b>{off[y1]['floor_pct']:.2f}%</b> against {oth[y1]['floor_pct']:.2f}%.</p>
    <div class="dotwrap">{outside_it_svg()}</div>
    <p class="psub" style="margin-top:6px">{y1} covers January to {mo} (hollow points). Professional office
      jobs had {off[y1]['floor_n']} such ads in {y1}, so the latest point moves with small numbers.
      {h(m['groups']['office'])}; {h(m['groups']['it'])}.</p>
    {figfooter("outside_it.csv", f"{m['source']} · strict measure · {y0}–{y1}", svg_name="outside_it.svg",
               next_up="quarterly, with the JobTech files")}"""


def nordic_panel_svg():
    """Sweden against Norway on the same AI-skill measure and the same 60 days: strict and
    whole-text shares with 95% intervals, then the IT share of the strict hits."""
    se, no = SENO["sweden"], SENO["norway"]
    W, H = 900, 300
    x0, x1 = 300, 760
    hi = 0.5 * (int(max(se["whole_ci"][1], no["whole_ci"][1]) / 0.5) + 1)
    X = lambda v: x0 + v / hi * (x1 - x0)
    p = [f'<svg class="rankchart review" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Share of job ads naming an AI skill, Sweden and Norway, same measure, same 60 days">']
    k = 0.0
    while k <= hi + 1e-9:
        p.append(f'<line class="grid" x1="{X(k):.1f}" y1="22" x2="{X(k):.1f}" y2="226"/>')
        p.append(f'<text class="tick" x="{X(k):.1f}" y="244" text-anchor="middle" style="font-size:12px">{k:.1f}%</text>')
        k += 0.5
    groups = (("The role requires a named AI skill", "floor"), ("An AI skill named anywhere in the ad", "whole"))
    y = 34
    for label, key in groups:
        p.append(f'<text x="12" y="{y + 4}" style="font-size:13.5px;font-weight:700">{h(label)}</text>')
        for name, d, col in (("Sweden", se, "var(--c2)"), ("Norway", no, "var(--ink-3, #8a8f98)")):
            y += 30
            v, (lo, hi_) = d[f"{key}_pct"], d[f"{key}_ci"]
            p.append(f'<text x="{x0 - 10}" y="{y + 5}" text-anchor="end" style="font-size:13px">{name}</text>')
            p.append(f'<rect x="{x0}" y="{y - 9}" width="{X(v) - x0:.1f}" height="18" fill="{col}"/>')
            p.append(f'<line x1="{X(lo):.1f}" y1="{y}" x2="{X(hi_):.1f}" y2="{y}" stroke="var(--ink, #222)" stroke-width="1.6"/>')
            for e in (lo, hi_):
                p.append(f'<line x1="{X(e):.1f}" y1="{y - 6}" x2="{X(e):.1f}" y2="{y + 6}" stroke="var(--ink, #222)" stroke-width="1.6"/>')
            p.append(f'<text x="{X(hi_) + 8:.1f}" y="{y + 5}" style="font-size:13.5px;font-weight:700" fill="{col}">{v:.2f}%</text>')
        y += 42
    p.append(f'<text x="12" y="{H - 22}" style="font-size:13px">Of the ads requiring an AI skill in the role, IT jobs make up: '
             f'<tspan font-weight="700" fill="var(--c2)">Sweden {se["it_share_pct"]:.0f}%</tspan>, '
             f'<tspan font-weight="700" fill="var(--ink-3, #8a8f98)">Norway {no["it_share_pct"]:.0f}%</tspan></text>')
    p.append("</svg>")
    return "".join(p)


def nordic_panel_block():
    """Sweden and Norway, same measure (ML, 4 Dec 2026; released January 2027). Each phrase is
    guarded so a new window cannot leave it stale."""
    if not SENO:
        return ""
    se, no, w = SENO["sweden"], SENO["norway"], SENO["window"]
    if not se["floor_ci"][0] > no["floor_ci"][1]:
        raise SystemExit("nordic_panel_block: the Swedish and Norwegian intervals overlap; 'higher in Sweden' no longer holds. Reword.")
    if not se["whole_pct"] > no["whole_pct"]:
        raise SystemExit("nordic_panel_block: Sweden is not ahead on the whole-text count. Reword.")
    if not se["it_share_pct"] - no["it_share_pct"] >= 15:
        raise SystemExit("nordic_panel_block: the IT shares are within 15 points; 'far less concentrated in IT' no longer holds. Reword.")
    fmt = lambda iso: f"{int(iso[8:]):d} {['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][int(iso[5:7]) - 1]} {iso[:4]}"
    mon = ", ".join(f"{['January','February','March','April','May','June','July','August','September','October','November','December'][int(r['month'][5:]) - 1]} {r['floor_pct']:.2f}%"
                    for r in SENO["norway_monthly"])
    pr = SENO["precision"]
    # Where Norway's data come from, unadjusted, with exact figures (ML, 7 Dec 2026).
    sn, ss = SENO["selection"]["norway"], SENO["selection"]["sweden"]
    if not sn["reach_avg_pct"] < ss["reach_avg_pct"]:
        raise SystemExit("nordic_panel_block: NAV no longer reaches a smaller part of its market than Platsbanken. Reword.")
    if not sn["public_pct_ads"] > sn["public_pct_vacancies"]:
        raise SystemExit("nordic_panel_block: NAV's ads no longer lean public. Reword.")
    _mn = ['January','February','March','April','May','June','July','August','September','October','November','December']
    _q = lambda q: f"{['first','second','third','fourth'][int(q[-1]) - 1]} quarter of {q[:4]}"
    _span = lambda m: f"{_mn[int(m[0][5:]) - 1]} to {_mn[int(m[1][5:]) - 1]} {m[1][:4]}"
    _day = lambda iso: f"{int(iso[8:])} {_mn[int(iso[5:7]) - 1]} {iso[:4]}"

    def _months(a, b):
        """'2026-10-01', '2026-11-30' -> 'In October and November 2026'."""
        ms, y, m = [], int(a[:4]), int(a[5:7])
        while (y, m) <= (int(b[:4]), int(b[5:7])):
            ms.append((y, m)); y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        nm = lambda t, yr: f"{_mn[t[1] - 1]}{' ' + str(t[0]) if yr else ''}"
        cross = ms[0][0] != ms[-1][0]
        if len(ms) == 1:
            return f"In {nm(ms[0], True)}"
        if len(ms) == 2:
            return f"In {nm(ms[0], cross)} and {nm(ms[1], True)}"
        return f"From {nm(ms[0], cross)} to {nm(ms[-1], True)}"
    adv = ss["advertised"]
    _adv_days = (f"from {_day(adv['days'][0])} to {_day(adv['days'][1])}" if adv['days'][0][:4] != adv['days'][1][:4]
                 else f"from {_day(adv['days'][0])[:-5]} to {_day(adv['days'][1])}")
    _adv_q = (_q(adv["quarters"][0]) if len(adv["quarters"]) == 1
              else f"{_q(adv['quarters'][0])} to the {_q(adv['quarters'][-1])}")
    _adv_pos = (f", or {adv['positions_pct_advertised']:.0f}% counting the positions each ad states (at most "
                f"{adv['positions_cap']} per ad)" if adv.get("positions_pct_advertised") else "")
    return f"""<div class="grouphdr" id="sweden-norway" style="margin-top:30px">Sweden and Norway, same measure
      <span class="preview-flag">◔ New · {fmt(w['start'])} – {fmt(w['end'])}</span></div>
    <p class="secintro" style="margin-top:4px">We apply the same measure to job ads on the two countries' public
      employment services, Platsbanken in Sweden and NAV in Norway, over the same {w['days']} days. Norwegian ads ask
      for AI skills less often: <b>{no['floor_pct']:.2f}%</b> require a named AI skill in the role, against
      <b>{se['floor_pct']:.2f}%</b> in Sweden, and the two intervals do not overlap. Norwegian AI demand is also far
      less concentrated in IT: IT jobs make up {no['it_share_pct']:.0f}% of the Norwegian AI-skill ads and
      {se['it_share_pct']:.0f}% of the Swedish ones.</p>
    <p class="occdef"><b>Where Norway's data come from.</b> NAV's job board reaches a smaller part of the Norwegian
      labour market than Platsbanken does of the Swedish one. {_months(*SENO['selection']['avg_days'])} it held on
      average {sn['open_ads_avg']:,} open ads a day, {sn['reach_avg_pct']:.0f}% of the {sn['vacancies']:,} vacancies
      Statistics Norway counted in the {_q(sn['vacancies_quarter'])} (the latest published); Platsbanken held
      {ss['open_ads_avg']:,}, {ss['reach_avg_pct']:.0f}% of the {ss['vacancies']:,} Statistics Sweden counted. Of the Norwegian ads published from
      {_span(sn['public_ads_months'])}, {sn['public_pct_ads']:.0f}% are for public-sector jobs, against
      {sn['public_pct_vacancies']:.0f}% of Norway's vacancies. Most private-sector hiring in Norway is advertised on
      Finn.no, which is not in NAV's feed. The Norwegian figures therefore describe ads on NAV, not all Norwegian job
      ads.</p>
    {note("""Norway's series starts in September 2026, when we began collecting its ads, so this is a level
    comparison over a short window and not yet a trend.""",
    f"""Both countries are scored by the Monitor's frozen AI-skill definition ({h(DEF_VERSION)}). Norwegian ads come
    from NAV's public job-ad feed (arbeidsplassen.nav.no), collected every four hours since 31 August 2026 because NAV
    deletes an ad's text when it expires. A translation layer rewrites Norwegian AI terms (maskinlæring, dyp
    læring, språkmodell) and section headings into the forms the Swedish definition reads; the definition itself is
    unchanged. "Kunstig intelligens", like bare "KI" or "AI", never counts on its own, just as "artificiell
    intelligens" does not in Sweden. In a hand read of
    {pr['norway_read']} Norwegian matches, {pr['norway_pct']}% really ask for an AI skill, close to the Swedish
    {h(pr['sweden_pct'])}%. Unit: one row per ad, by date of publication, on both sides ({se['n']:,} Swedish and
    {no['n']:,} Norwegian ads). Neither country's figures are adjusted for how its job board differs from all job ads.
    Not every vacancy is advertised. In Sweden {adv['advertised_pct']:.0f}% are (Statistics Sweden, {_adv_q}), and
    {_adv_days} Platsbanken's open ads equalled {adv['ads_pct_advertised']:.0f}% of them{_adv_pos}. Statistics
    Norway does not report which vacancies are advertised. Ads count as open from publication until they are taken
    down. Vacancies: Statistics Norway table 14307 and Statistics Sweden table TAB6400; public sector in Norway is
    central plus local government. IT jobs are ISCO-08 groups 25
    and 351, read from SSYK in Sweden and STYRK-08 in Norway. Norway by month: {mon}.""", "How the two countries are compared")}
    <div class="dotwrap">{nordic_panel_svg()}</div>
    <p class="psub" style="margin-top:6px">Share of job ads, %, with 95% intervals. Sweden: all ads on Platsbanken.
      Norway: all ads on NAV's job board, arbeidsplassen.nav.no, which leans towards public-sector jobs. Same
      {w['days']} days of publication.</p>
    {figfooter("sweden_norway.csv", f"JobTech / Platsbanken (CC0) and NAV arbeidsplassen · {DEF_VERSION} definition · {fmt(w['start'])} – {fmt(w['end'])}",
               svg_name="sweden_norway.svg", next_up="daily, with both feeds")}"""


def training_offer_svg():
    """Two lines on one axis: share of ads offering the hire explicit training, least against most
    AI-exposed fifth of occupations. Same drawing grammar as outside_it_svg."""
    lo, hi_s = TRAIN["series"]["low"], TRAIN["series"]["high"]
    years = [r["year"] for r in lo]
    if years != [r["year"] for r in hi_s]:
        raise SystemExit("training_offer_svg: series cover different years")
    W, H = 900, 262
    x0, x1, top, bot = 74, 700, 32, 226
    hi = 1.0 * (int(max(r["floor_pct"] for r in lo + hi_s)) + 1)
    X = lambda y: x0 + years.index(y) / (len(years) - 1) * (x1 - x0)
    Y = lambda v: bot - v / hi * (bot - top)
    p = [f'<svg class="rankchart review" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Share of job ads offering training to the person hired, least and most AI-exposed fifth of occupations">']
    k = 0
    while k <= hi + 1e-9:
        p.append(f'<line class="grid" x1="{x0}" y1="{Y(k):.1f}" x2="{x1}" y2="{Y(k):.1f}"/>')
        p.append(f'<text class="tick" x="{x0 - 8}" y="{Y(k) + 4:.1f}" text-anchor="end" style="font-size:12px">{k:.0f}%</text>')
        k += 1
    for y in years:
        if y % 3 == years[0] % 3 or y == years[-1]:
            p.append(f'<text class="tick" x="{X(y):.1f}" y="{bot + 20:.1f}" text-anchor="middle" style="font-size:12.5px">{y}</text>')
    for ser, col, name in ((lo, "var(--ink-3, #8a8f98)", ("Least exposed", "fifth")),
                           (hi_s, "var(--c2)", ("Most exposed", "fifth"))):
        pts = [(X(r["year"]), Y(r["floor_pct"]), r) for r in ser]
        p.append(f'<polyline fill="none" stroke="{col}" stroke-width="3.2" points="'
                 + " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts) + '"/>')
        for x, y, r in pts:
            fill = "var(--paper, #fff)" if r.get("part") else col
            p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.4" fill="{fill}" stroke="{col}" stroke-width="2"/>')
        lx, ly, lr = pts[-1]
        p.append(f'<text x="{lx + 12:.1f}" y="{ly + 5:.1f}" style="font-size:14px;font-weight:700" fill="{col}">{lr["floor_pct"]:.1f}%</text>')
        for i, part in enumerate(name):
            p.append(f'<text x="{lx + 12:.1f}" y="{ly + 22 + 15 * i:.1f}" style="font-size:12.5px;font-weight:700" fill="{col}">{h(part)}</text>')
    p.append("</svg>")
    return "".join(p)


def training_offer_block():
    """Training offered in job ads by AI exposure (ML, 5 Dec 2026). Registered and validated in
    ai-monitor (notes/training-offer-plan_2026-12-04.md). Each claim is guarded so a new vintage
    cannot leave it stale."""
    m = TRAIN["meta"]; lo = {r["year"]: r for r in TRAIN["series"]["low"]}
    hi_ = {r["year"]: r for r in TRAIN["series"]["high"]}
    y0, yl = m["first_year"], m["last_year"]
    yf = yl - 1 if lo[yl]["part"] else yl          # headline numbers from the last full year
    if not all(hi_[y]["floor_pct"] < lo[y]["floor_pct"] for y in lo):
        raise SystemExit("training_offer_block: the most exposed fifth is not below the least exposed every year. Reword.")
    if not m["skill_ci"][1] < 0:
        raise SystemExit("training_offer_block: the within-skill-level slope no longer excludes zero. Reword.")
    keep = m["skill_slope_within"] / m["skill_slope_raw"]
    if not 0.65 <= keep < 0.85:
        raise SystemExit(f"training_offer_block: {keep:.2f} of the gradient remains within skill level, not 'about three quarters'. Reword.")
    mo = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"][m["last_year_months"] - 1]
    return f"""<div class="grouphdr" id="training-offer" style="margin-top:36px">Training offered in job ads
      <span class="preview-flag">◔ New · {y0}–{yl}</span></div>
    <p class="secintro" style="margin-top:4px">Employers in the occupations most exposed to AI promise new hires
      training less often. In every year since {y0}, ads in the most exposed fifth of occupations have offered the
      person hired explicit training or an introduction less often than ads in the least exposed fifth: in {yf},
      <b>{hi_[yf]['floor_pct']:.1f}%</b> against {lo[yf]['floor_pct']:.1f}%. Counting broader wording such as skills
      development, the shares are {hi_[yf]['ceiling_pct']:.1f}% against {lo[yf]['ceiling_pct']:.1f}%. US job
      postings show the same ordering (about {m['us_high']:.0f}% against {m['us_low']:.0f}%; Indeed, in the World
      Economic Forum's Future of Jobs Report 2027). Part of the gap is skill level, since skilled jobs seldom advertise
      training, but about three quarters of it remains when occupations are compared within the same skill group,
      mostly in professional and clerical work.</p>
    {note("""An ad is not the training itself: many employers train without saying so in the ad, so the levels are
    understated, and the comparison describes what employers advertise, not what AI causes.""",
    f"""We search every distinct advertisement for explicit offers of training to the person hired ("vi utbildar
    dig", "betald utbildning", "du får en gedigen introduktion" and similar). In {m['precision_pct']}% of 300
    blind-labelled matches the ad really offers training; the search finds about one offer in
    {['', 'one', 'two', 'three', 'four', 'five', 'six'][m['recall_one_in']]}, as employers also use other words. The broader count adds wording such as
    "kompetensutveckling". Exposure is {h(m['exposure'])}. Shares are adjusted for ad length, since longer ads
    mention more of everything. The skill-level check compares occupations within the same SSYK major group and year
    ({m['skill_slope_within']:+.2f} percentage points per ten exposure percentiles, 95% interval {m['skill_ci'][0]:+.2f}
    to {m['skill_ci'][1]:+.2f}, against {m['skill_slope_raw']:+.2f} without it), retail and sales excluded as in the
    US comparison. Years before {y0} are left out because the occupation code is missing in more than one ad in
    seven.""", "How this is counted, and what it cannot show")}
    <div class="dotwrap">{training_offer_svg()}</div>
    <p class="psub" style="margin-top:6px">Share of ads offering the person hired explicit training, %. {yl} covers
      January to {mo} (hollow points).</p>
    {figfooter("training_offer.csv", f"{m['source']} × {m['exposure']} · length-adjusted", svg_name="training_offer.svg",
               next_up="annually, with the JobTech year files")}"""


def occupation_tiers_block():
    """The builder/integrator/user split cut by occupation. A compact table rather than a chart:
    three shares per row that deliberately do not sum to 100, which a stacked bar would hide."""
    t = OCCTIER; m = t["meta"]
    # Same shortening as the charts, and for the same reader: five columns and a 43-character
    # title in the first one leaves the numbers nothing to sit in on a phone. A cell can wrap
    # where an SVG label cannot, so this is a smaller problem than the chart's -- but it is
    # the same problem, and a title attribute keeps the official label one hover away.
    def _cell(name):
        short = shorten(name)
        return (f'<td title="{h(name)}">{h(short)}</td>' if short != name
                else f'<td>{h(name)}</td>')

    body = "".join(
        f'<tr>{_cell(str(r["name"]))}<td>{r["n"]}</td><td>{r["builder"]}%</td>'
        f'<td>{r["integrator"]}%</td><td>{r["user"]}%</td></tr>' for r in t["rows"])
    return f"""<div class="grouphdr" id="occupation-tiers" style="margin-top:30px">Who is the AI for, by occupation
      <span class="preview-flag">◔ Classifier · {h(str(m['year']))}</span></div>
    <p class="secintro" style="margin-top:4px">{h(t['lede'])}</p>
    <table class="minitab"><thead><tr><th>Occupation</th><th>AI ads</th><th>Builds</th>
      <th>Integrates</th><th>Uses</th></tr></thead><tbody>{body}</tbody></table>
    <p class="psub" style="margin-top:6px">{h(t['caveat'])} {h(m['validation'])}.</p>
    {figfooter("occupation_tiers.csv", f"{h(m['source'])} · {h(str(m['year']))}",
               next_up="annually, with the JobTech year files")}"""

def demand_section(tiles, seg):
    """Module 2 — Demand. Headline is the cross-country demand bar; Sweden's live measure is the depth cut."""
    dm = DEMAND; dmt = dm["meta"]
    dxmax = int(max(r["share"] for r in dm["countries"])) + 1  # demand share, tight axis
    return f"""<div class="rule module-sec" id="demand"><div class="wrap"><section>
  <p class="kicker">Module 2 · Demand · what employers ask for</p>
  <h2 class="sec">How much are employers hiring for AI?</h2>
  <p class="secintro">The share of job postings that require AI skills, by country in <b>{h(dmt['year'])}</b>
    ({h(dmt['source'])}), Sweden marked. {h(dmt['note_prev'])} This international series (Lightcast) is a separate
    source from the lab's own Swedish measure below, so their levels are not directly comparable.
    Figures: <a href="{h(dmt['links']['lightcast'])}">Lightcast</a> and the
    <a href="{h(dmt['links']['report_chart'])}">AI Index 2026 country chart</a>, where Sweden appears.
    Method: <a href="{h(dmt['links']['appendix'])}">the report's appendix, written by Lightcast</a>, and
    <a href="{h(dmt['links']['method'])}">Lightcast's methodology note</a>.</p>
  <div class="dotwrap">{barplot(dm['countries'], 0, dxmax, 0, 'share', '.1f')}</div>
  {figfooter("cross_country_demand.csv", f"{dmt['source']}, {dmt['year']} · {dmt['unit']}", "cross_country_demand.svg", next_up="Stanford AI Index 2027 (spring 2027)")}


  <div class="depth" id="ai-in-demand"><p class="dk">Sweden, in depth · our live measure</p>
    {folded(f"""{h(MONITOR['aiindemand_lede'])} We read every open and historical Swedish job ad """
             f"""(JobTech / Platsbanken, 2006 onwards) with a versioned, citable term list, so the level and its """
             f"""{TREND['meta']['multiple']:.0f}-fold rise from the pooled """
             f"""{TREND['meta']['base_years'].replace('-', '\u2013')} base to """
             f"""{TREND['meta']['last_full_year']} are reproducible. [[note]] Employers repost, so the archive holds """
             f"""<b>{RECORD_ADS[:-1]} million</b> records but <b>{DISTINCT_ADS[:-1]} million</b> distinct """
             f"""advertisements; we count each advertisement once. Two corrections since the first release both """
             f"""raised the rise rather than lowered it: repeat postings inflated the denominator, and a handful """
             f"""of early ads matched product names that did not yet exist.""", style="margin:0 0 4px", label="How the advertisements are read, and the two corrections since")}
    {folded(f"""{h(MONITOR['captions']['scope'].split('.', 1)[1].split('.')[0])}.[[note]]"""
             f"""{h('.'.join(MONITOR['captions']['scope'].split('.')[2:]))}""", cls="psub",
             style="margin:8px 0 0", label="What this measures, and what it does not")}
    <div class="tiles">{tiles}</div>
    {mdelta_demand()}
    {figfooter("ai_in_demand_trend.csv", f"JobTech / Platsbanken job ads (CC0), 2006 onwards · {TREND['meta']['definition']} term list · distinct advertisements", svg_name="ai_in_demand_trend.svg", next_up="tier split: built, integrated or simply used")}
    {monthly_block()}
    {livewindow_block()}
    {occupations_block()}
    {outside_it_block()}
    {nordic_panel_block()}
    {occupation_tiers_block()}
    {governance_block()}
    {vocabulary_block()}
    {titles_block()}
    <div class="grouphdr" style="margin-top:26px">Coming next · who is the AI for?
      <span class="preview-flag">◔ {h(MONITOR['segmentation']['flag'])}</span></div>
    <p class="secintro" style="margin-top:4px">{h(MONITOR['segmentation']['intro'])}</p>
    <div class="two" style="grid-template-columns:1fr 1fr 1fr">{seg}</div>
  </div>
  {related_research("demand")}
</section></div></div>"""


def nordic_size_panels():
    """The firm-size cut across the Nordics, as four small multiples on a shared axis.

    Four panels, not one sixteen-row chart. Country crossed with size class is where a Nordic
    version actually gets messy, and stacking every row in one chart makes the within-country
    gradient unreadable while adding nothing. Panels keep the countries comparable because the
    axis does not move, and unlike a toggle they survive print.

    Full width, one per row: barplot sizes its label gutter and value column in fixed pixels
    inside a 640-unit viewBox, so at half width the text collides with the bars. A compact mode
    is the proper fix; until it exists, full width is the correct one.
    """
    xmax = 10 * (int(max(z["adoption"] for c in NORDSZ["countries"] for z in c["sizes"]) // 10) + 1)
    out = []
    for c in NORDSZ["countries"]:
        chart = barplot(c["sizes"], 0, xmax, 0, "adoption", ".1f", what="size classes",
                        cmp_key="prev", series_label=str(NORDSZ["meta"]["year"]),
                        cmp_label=str(NORDSZ["meta"]["prev_year"]))
        mark = ' style="font-weight:700"' if c["is_se"] else ""
        out.append(f'<figure style="margin:0 0 6px"><figcaption class="dk"{mark}>'
                   f'{h(c["name"])} · {c["headline"]:g}%</figcaption>{chart}</figure>')
    return "".join(out)

def adoption_section():
    """Module 3 — Adoption. Cross-country firm AI-adoption (Eurostat), then two depth cuts:
    Sweden by firm size from SCB, and the Nordics by firm size from Eurostat."""
    ad = ADOPT; amt = ad["meta"]
    se = next(r for r in ad["countries"] if r["is_se"])
    swm = SWEAD["meta"]; sm = {r["code"]: r["adoption"] for r in SWEAD["sizes"]}
    swxmax = 10 * (max(r["adoption"] for r in SWEAD["sizes"]) // 10 + 1)    # round up to 10
    xmax = 5 * (int(max(r["adoption"] for r in ad["countries"]) // 5) + 1)  # round up to 5
    # SCB can be a wave ahead of Eurostat (from 5 Nov 2026: SCB 2026, Eurostat 2025), and then
    # the SCB headline is NOT the number on the cross-country bar. The text used to say it was,
    # unconditionally; it now says which source and which year each figure is (17 Nov 2026).
    _same = int(swm["year"]) == int(amt["year"])
    _micro = [r for r in SWEAD["sizes"] if r["code"] not in ("250-", "50-249", "Tot250", "10-49")]
    _micro_lo = min(r["adoption"] for r in _micro) if _micro else None
    if _same:
        _swe_lead = (f"Sweden is among the EU leaders at <b>{se['adoption']:g}%</b> in {h(amt['year'])}, and adoption "
                     f"climbs steeply with the size of the firm")
        _swe_note = (f"The highlighted row is the same number the cross-country bar above shows. Every class "
                     f"is up sharply since {h(swm['prev_year'])}.")
    else:
        _swe_lead = (f"SCB's {h(swm['year'])} wave is out ahead of Eurostat's: <b>{sm['Tot250']}%</b> of Swedish "
                     f"firms with ten or more employees used AI in {h(swm['year'])}, against {se['adoption']:g}% in "
                     f"{h(amt['year'])} on the Eurostat bar above. Adoption climbs steeply with the size of the firm")
        _swe_note = (f"The highlighted row is SCB's {h(swm['year'])} figure; the cross-country bar above is Eurostat's "
                     f"{h(amt['year'])} wave, and Eurostat's {h(swm['year'])} figures follow later. Every class from ten "
                     f"employees up has risen since {h(swm['prev_year'])}. {h(swm.get('series_note') or '')}")
    return f"""<div class="rule module-sec" id="adoption"><div class="wrap"><section>
  <p class="kicker">Module 3 · Adoption · who is actually using it</p>
  <h2 class="sec">How widely has AI actually been adopted?</h2>
  <p class="secintro">Exposure is potential; adoption is what firms have done. Adoption is climbing fast: the EU
    average rose from 8% in 2023 to {h(amt['eu_avg'])}% in {h(amt['year'])}, and exposure and adoption need not
    line up across countries.</p>
  <details class="note"><summary>Three levels, three denominators</summary>
    <p><b>Three levels, three denominators.</b> Firms adopt, workers use AI at work, and the population uses it at
    all. Each is measured on a different population, so the three are never set side by side here. Firms come first below, then workers, then the population. The weakest of
    the three is the worker level: Sweden has no representative public statistic for the share of employed people
    who use AI at work, so what we can show is a professional-union panel, labelled as such.</p>
    <p>The bars are the share of enterprises using at least one AI technology, with the year-on-year change since
    {h(amt['prev_year'])} shown as <b>+pp</b>.</p></details>
  <div class="dotwrap">{barplot(nordic(ad['countries']), amt['eu_avg'], xmax, amt['year'])}</div>
  {figfooter("cross_country_adoption.csv", f"{amt['source']}, {amt['year']} (change vs {amt['prev_year']}) · {amt['unit']}", "cross_country_adoption.svg", next_up="Eurostat 2026 wave (expected around year-end)")}
  <div class="depth"><p class="dk">Sweden, in depth · by firm size</p>
    <p class="secintro" style="margin:0 0 14px">{_swe_lead}, from <b>{sm['10-49']}%</b> of small
      firms to <b>{sm['250-']}%</b> of large ones. <b>The headline ({sm['Tot250']}%) is a figure for firms with ten
      or more employees</b>, and among the smallest firms adoption is far lower ({_micro_lo}%), which is worth knowing
      before it is read as a national rate.</p>
    <details class="note"><summary>Why the headline stops at ten employees</summary>
      <p>Eurostat's population stops at ten employees and it publishes no EU figure for anything smaller. SCB
      surveys firms from no employees upward, so the rows below the 10–49 class are ones almost no other country
      can show (Sweden was one of two countries reporting the 0–9 class to Eurostat for 2025).</p>
      <p>{_swe_note}</p></details>
    {mdelta_swe_adoption()}
    <div class="dotwrap">{barplot(SWEAD['sizes'], sm['Tot250'], swxmax, 0, 'adoption', '.0f', what='firm-size classes', mean_label='Sweden 10+')}</div>
    {figfooter("swe_adoption.csv", f"{swm['source']}, {swm['year']} (change vs {swm['prev_year']}) · {swm['unit']}; reference line is the Swedish 10+ headline, {sm['Tot250']}%", svg_name="swe_adoption.svg", next_up="with SCB's next ICT-in-enterprises wave")}
  </div>
  <div class="depth"><p class="dk">The Nordics, in depth · by firm size</p>
    <p class="secintro" style="margin:0 0 14px">This is the one depth cut that goes Nordic, because Eurostat
      publishes the size classes for every country and back to {h(NORDSZ['meta']['prev_year'])}. Sweden is
      <b>third of the four</b> and grew fastest, from {next(z['prev'] for c in NORDSZ['countries'] if c['is_se'] for z in c['sizes'] if z['code']=='GE10')}%
      to {next(z['adoption'] for c in NORDSZ['countries'] if c['is_se'] for z in c['sizes'] if z['code']=='GE10')}%
      among firms with ten or more employees, against Denmark's rise from
      {next(z['prev'] for c in NORDSZ['countries'] if c['code']=='DK' for z in c['sizes'] if z['code']=='GE10')}%
      to {next(z['adoption'] for c in NORDSZ['countries'] if c['code']=='DK' for z in c['sizes'] if z['code']=='GE10')}%.
      Growing fastest and still behind is the pattern to read here, and it holds in every size class.</p>
    <details class="note"><summary>Why four countries, and why size and not industry</summary>
      <p><b>Iceland has no row in Eurostat's AI table</b>, though it is in the exposure module above. A country
      missing from a source is missing, so it is absent here rather than shown as a gap.</p>
      <p><b>Adoption by industry cannot go Nordic.</b> Eurostat publishes a single all-activities NACE
      aggregate; the industry cut on this site comes from SCB's national release. There is no Nordic equivalent
      unless DST, SSB and Tilastokeskus each publish their own.</p>
      <p>The axis is shared across the four panels, so the countries stay comparable; the highlighted row in each
      is that country's 10+ headline, the same figure the cross-country bar above shows.</p></details>
    {nordic_size_panels()}
    {figfooter("nordic_adoption_size.csv", f"{NORDSZ['meta']['source']}, {NORDSZ['meta']['year']} against {NORDSZ['meta']['prev_year']} · {NORDSZ['meta']['unit']}", next_up="Eurostat 2026 wave (expected around year-end)")}
  </div>
  {akavia_workers_block()}
  {akavia_movement_block()}
  {population_block()}
  {related_research("adoption")}
</section></div></div>"""

def related_research(module):
    """Lab research related to a module. Related, not derived: a paper can date
    while the theme stays live, and only DAIOE is genuinely a derivation."""
    items = RELATED.get(module) or []
    if not items:
        return ""
    lis = "".join(
        f'<li><a href="{i["url"]}">{h(i["title"])}</a> · <span class="rw">{h(i["where"])}</span>'
        f' · {h(i["note"])}</li>' for i in items)
    return (f'<div class="related"><p class="rl">Related research from the lab</p>'
            f'<ul class="tight">{lis}</ul></div>')


def akavia_movement_svg(mv):
    """Two rows: where the same people moved on the scale, and their level before and after.

    Deliberately not a Sankey. The finding is one-directional and almost entirely one-way
    traffic, and a flow diagram would spend most of its ink on ribbons of near-zero width."""
    W, H = 640, 132
    x0, x1 = 205, 556
    X = lambda v: x0 + v / 100 * (x1 - x0)
    seg = [("more", mv["more_often"]["value"], "Uses AI more often"),
           ("same", mv["unchanged"]["value"], "As often as before"),
           ("less", mv["less_often"]["value"], "Less often")]
    p = [f'<svg class="rankchart mvchart" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Within-person change in AI use, {h(mv["period"])}">']
    for t in (0, 25, 50, 75, 100):
        gx = X(t)
        p.append(f'<line class="grid" x1="{gx:.1f}" y1="14" x2="{gx:.1f}" y2="100"/>')
        p.append(f'<text class="tick" x="{gx:.1f}" y="{H-10}" text-anchor="middle">{t}%</text>')
    # Row 1: the movement, stacked, on everyone who answered in both rounds.
    y, hgt, cursor = 22, 26, 0.0
    p.append(f'<text class="dname" x="192" y="{y+17:.1f}" text-anchor="end">Direction of change</text>')
    for cls, v, label in seg:
        w = X(cursor + v) - X(cursor)
        p.append(f'<rect class="mv{cls}" x="{X(cursor):.1f}" y="{y}" width="{max(w, 0.6):.1f}" '
                 f'height="{hgt}" rx="2"><title>{h(label)}: {v}%</title></rect>')
        if v >= 8:
            # White reads on the two saturated segments; the neutral middle is too light for it.
            tone = " dark" if cls == "same" else ""
            p.append(f'<text class="mvlab{tone}" x="{X(cursor) + w / 2:.1f}" y="{y + 17:.1f}" '
                     f'text-anchor="middle">{v}%</text>')
        cursor += v
    # Row 2: the level among those same people, start and end.
    y2 = 80
    a, b = mv["regular_use"]["from"], mv["regular_use"]["to"]
    p.append(f'<text class="dname" x="192" y="{y2+3.5:.1f}" text-anchor="end">Regular use, same people</text>')
    p.append(f'<line class="dbtrack" x1="{X(a):.1f}" y1="{y2:.1f}" x2="{X(b):.1f}" y2="{y2:.1f}"/>')
    p.append(f'<circle class="dblo" cx="{X(a):.1f}" cy="{y2:.1f}" r="4"><title>{h(mv["period"].split(" to ")[0])}: {a}%</title></circle>')
    p.append(f'<circle class="dbhi" cx="{X(b):.1f}" cy="{y2:.1f}" r="5.5"><title>{h(mv["period"].split(" to ")[-1])}: {b}%</title></circle>')
    p.append(f'<text class="dval" x="632" y="{y2+3.5:.1f}" text-anchor="end">{a}→{b}</text>')
    p.append("</svg>")
    return "".join(p)


def akavia_movement_block():
    """The one thing a panel can say and a repeated cross-section cannot.

    Every other number in this module is a level: how many used AI this round, how many the
    round before. A rise is consistent with several different worlds and the levels cannot
    tell them apart. These are the same respondents in both rounds."""
    a = AKAVIA; m = a["meta"]; mv = a.get("movement")
    if not mv:
        return ""
    ac = mv["attrition_check"]
    return f"""<div class="depth"><p class="dk">Sweden, in depth · the same people, twice</p>
    {folded(f"""A rising level can mean new users arriving or existing users using AI more, and the """
             f"""rounds above cannot tell them apart. Following the <b>same {mv['more_often']['n']:,} """
             f"""respondents</b> from {h(mv['period'])} can: of those who used AI <b>never</b> in the first """
             f"""round, <b>{mv['started']['value']}% had started</b> by the second, while only """
             f"""<b>{mv['stopped']['value']}%</b> of the earlier users had stopped. The traffic is almost all """
             f"""one way. [[note]] These are linked respondents who answered the question in both rounds, """
             f"""weighted on {h(mv['weighted_on'])}. Two rounds out of six can be compared this way: the rest """
             f"""ask the question differently, and a change measured across a rewrite is the rewrite. """
             f"""Following people means following the ones who answered twice, so the base is smaller than a """
             f"""round and not identical to it: regular use among them was {ac['linked_regular_from']}% at the """
             f"""start against {ac['full_wave_regular_from']}% in the full round, and """
             f"""{ac['linked_regular_to']}% against {ac['full_wave_regular_to']}% at the end. Close, but the """
             f"""gap is real and the numbers here are not adjusted for it.""",
             style="margin:0 0 14px", label="Which rounds can be followed, and who is in the base")}
    <div class="dotwrap">{akavia_movement_svg(mv)}</div>
    <div class="dblegend mvlegend"><span><i class="more"></i>More often</span>
      <span><i class="same"></i>Unchanged</span><span><i class="less"></i>Less often</span>
      <span><i class="start"></i>{h(mv['period'].split(' to ')[0])}</span>
      <span><i class="end"></i>{h(mv['period'].split(' to ')[-1])}</span></div>
    <p class="psub" style="margin-top:4px">Bars are everyone who answered in both rounds
      ({mv['more_often']['n']:,} people). The two subgroup figures rest on smaller bases:
      {mv['started']['n']:,} who reported never using AI in the first round, {mv['stopped']['n']:,} who
      reported using it.</p>
    {figfooter("akavia_movement.csv", f"{m['source']}, {h(mv['period'])}; own processing. Linked respondents answering in both rounds. {m['population']}", svg_name="akavia_movement.svg", next_up="with the next Akavia panel wave")}
  </div>"""


def akavia_workers_block():
    """Adoption depth, worker side. Firm surveys count employers; this counts people."""
    a = AKAVIA; m = a["meta"]; tr = a["trend"]
    prof = a["by_profession"]; sec = a["by_sector"]
    xmax = 10 * (max(r["adoption"] for r in prof) // 10 + 1)
    cp = tr["clean_pair"]
    thin = min(prof, key=lambda r: r["n"])
    return f"""<div class="depth"><p class="dk">Sweden, in depth · by worker</p>
    {folded(f"""Firm surveys count employers who have started; this counts people. The share of professionals """
             f"""using AI <b>daily or weekly</b> went from <b>{cp['from_value']}%</b> in {h(cp['from'])} to """
             f"""<b>{cp['to_value']}%</b> in {h(cp['to'])}, and the spread by profession is wide: communication """
             f"""professionals are furthest ahead and lawyers furthest behind. [[note]] The two rounds quoted are """
             f"""the only two that asked the question the same way, and it is Akavia's own threshold. Counting any """
             f"""use at all, however occasional, gives {tr['any_use'][-1]}% on the same round. Nearly everyone now """
             f"""works somewhere AI is used at all ({a['org_use']['y2024']}% in 2024, """
             f"""{a['org_use']['y2025']}% in 2025). Central government trails the private sector by """
             f"""{sec[0]['adoption'] - sec[-1]['adoption']}pp. Men {a['by_sex']['men']}%, women """
             f"""{a['by_sex']['women']}%.""", style="margin:0 0 14px", label="Which rounds compare like with like")}
    <div class="dotwrap">{barplot(prof, 0, xmax, 0, 'adoption', '.0f', what='professions')}</div>
    <p class="psub" style="margin-top:4px">Bars are {h(cp['to'])}, with the change measured against
      {h(cp['from'])}, the one earlier round that asked the question identically. Cell sizes differ a great
      deal: {h(thin['name'].lower())} rest on {thin['n']} respondents ({thin['lo']}–{thin['hi']}% interval),
      against {max(r['n'] for r in prof)} for the largest group.</p>
    {figfooter("akavia_ai_use.csv", f"{m['source']}, {m['first_year']}–{m['year']}; own processing. Bars {h(cp['to'])}, change vs {h(cp['from'])}. {m['population']}", svg_name="akavia_ai_use.svg", next_up="with the next Akavia panel wave")}
    {us_rps_line()}
    {akavia_provenance(m)}
  </div>"""


def us_rps_line():
    """One international reference line for the worker-side numbers, at the same level of
    measurement. Deliberately NOT a module and never set beside the firm-adoption bars:
    those count enterprises, these count people, and the comparison a reader makes unaided
    is the wrong one. Data and caveats: data/us_adoption_rps.yaml."""
    u = USRPS; m = u["meta"]; w = u["values"]["work_last_week"]
    # Reordered 12 Aug 2026 (Lydia's review): opening with "there is no representative figure"
    # read as a verdict on the Akavia numbers above rather than as the preface to the US
    # comparison that follows. Say what the Swedish number is first, then bring in the US rate.
    # Rewritten 9 Oct 2026: the old text said Sweden publishes no whole-workforce rate. SCB
    # does (LE0108T83, group "Anställda/Egna företagare", base = all employed, verified from
    # SCB's own counts); it is generated into population_ai.yaml and shown in the population
    # block below. check_claims.py now fails on the old sentence and on any mismatch.
    e = POPAI["employed_work"]["series"][-1]
    return (f'<p class="secintro" style="margin:12px 0 0">The Swedish number above is one '
            f'professional union\'s members. The representative Swedish rate is official: '
            f'<b>{e["pct"]:g}%</b> of all employed people used generative AI for work in the three '
            f'months before the {e["year"]} survey (SCB; see the population figures below). The '
            f'nearest international comparison is American: <b>{w["pct"]:g}%</b> of employed adults '
            f'used generative AI for work in the reference week '
            f'(<a href="{m["url"]}">{h(m["source"])}</a>, {h(m["vintage"])}), a whole-workforce '
            f'rate. A week is a shorter window than three months, so the two are reference points, '
            f'not a ranking. {h(m["caveat"])}</p>')


def _pop_age_rows():
    """Age rows for barplot(), which highlights a row via is_se. No row is highlighted
    here: these are age groups, not countries."""
    return [dict(r, name=r["group"], is_se=False) for r in POPAI["by_age"]]


def employed_work_line():
    """The worker-level rate from the same official survey: the share of ALL employed people
    who used generative AI for work. Generated from LE0108T83 by refresh_population_ai.py,
    which re-verifies on every run that the base is the whole employed group and not genAI
    users. 2024 is not shown: that year the question was a national add-on, not Eurostat's
    module, and its purpose split does not cohere with 2025 and 2026."""
    ew = POPAI["employed_work"]; s = ew["series"]; a, b = s[0], s[-1]
    return folded(
        f"""Among people in work, <b>{b['pct']:g}%</b> used generative AI for work in the three """
        f"""months before the {b['year']} survey (±{b['moe']:g}), up from {a['pct']:g}% in {a['year']} """
        f"""(±{a['moe']:g}). The base is every employed person aged 16 and over, users and """
        f"""non-users alike, so this is a whole-workforce rate. [[note]] <a href="{POPAI['meta']['url']}">"""
        f"""{h(ew['source'])}</a>, group {h(ew['group'])}, work-related purpose; the employed """
        f"""are those whose main activity is working, with no upper age limit, which is why the """
        f"""base differs from the 16–74 figures above. The {s[0]['year'] - 1} wave is left out: """
        f"""that year SCB asked about generative AI on a national add-on, before Eurostat's """
        f"""common module, and its purpose split does not match the later waves.""",
        style="margin:12px 0 0", label="Who is counted, and why the series starts in " + str(a['year']))


def population_block():
    """Adoption depth, population side. Firm surveys count employers and the Akavia panel
    counts one profession; this counts everybody, from official statistics with published
    margins of error -- the strongest instrument in the module."""
    m = POPAI["meta"]; ages = POPAI["by_age"]
    u = USRPS["values"]["any_use"]; um = USRPS["meta"]
    xmax = 10 * (max(r["adoption"] for r in ages) // 10 + 1)
    swing = ages[0]["adoption"] - ages[-1]["adoption"]
    gap_now = m["men"] - m["women"]
    gap_then = m["men_first"] - m["women_first"]
    return f"""<div class="depth"><p class="dk">Sweden, in depth · by person</p>
    {folded(f"""The share of <b>everyone</b> aged 16–74 who has used generative AI at all rose from <b>{m['headline_first']:g}%</b> in {h(m['first_year'])} to <b>{m['headline']:g}%</b> in {h(m['year'])} (±{m['headline_moe']:g}), and age divides it far more than anything else: {ages[0]['adoption']:g}% of {h(ages[0]['group'])}-year-olds against {ages[-1]['adoption']:g}% of {h(ages[-1]['group'])}s, a {swing:g}-point span. [[note]] Broadest of the three levels: at work or outside it, from SCB's population survey, a probability sample with published margins of error, which makes it the firmest number in the module. The gap between men and women
      is narrowing, from {gap_then:g} points in {h(m['first_year'])} to {gap_now:g}
      ({m['men']:g}% against {m['women']:g}%). Figures refer to the {h(m['reference_period'])}.""", style="margin:0 0 14px", label="What the population survey covers, and how firm it is")}
    {mdelta_population()}
    <div class="dotwrap">{barplot(_pop_age_rows(), m['headline'], xmax, 0, 'adoption', '.0f', what='age groups', mean_label='Sweden')}</div>
    {figfooter("population_ai.csv", f"{m['source']}, {m['first_year']}–{m['year']} · {m['unit']}; bars {m['year']}, change vs {m['first_year']}. {m['design']}", svg_name="population_ai.svg", next_up="with SCB's next ICT-use survey wave")}
    {employed_work_line()}
    {folded(f"""The US counterpart at this level is <b>{u['pct']:g}%</b> """
             f"""(<a href="{um['url']}">{h(um['source'])}</a>, {h(um['vintage'])}), which is a reference point """
             f"""rather than a ranking. [[note]] It covers ages 18–64 where SCB covers 16–74, and Swedish """
             f"""65–74-year-olds use generative AI far less ({ages[-1]['adoption']:g}%), which pulls the Swedish """
             f"""figure down relative to a US-style base.""", style="margin:12px 0 0", label="Why this is a reference point and not a ranking")}
  </div>"""


def _break_reason(reason):
    """The config's reason, trimmed to the sentences a reader of the page needs.

    concepts.yaml writes for whoever maintains the pipeline: it names wave ids, dates the
    discovery and says what was checked. The page needs what changed and why it matters, so the
    housekeeping clauses are dropped rather than reworded, and nothing is added.
    """
    import re as _re
    keep = []
    for sentence in _re.split(r"(?<=[.]) +", str(reason)):
        low = sentence.lower()
        if low.startswith(("surfaced", "note this is published", "both declared")):
            continue
        if "concepts.yaml" in low or "data/akavia.yaml" in low:
            continue
        keep.append(sentence.strip())
    return " ".join(keep)[:400]


def akavia_policy_flow_block():
    """The governance half of the panel: the same people, asked again two years later.

    The table above is four levels. A level rising from 30% to 50% is consistent with employers
    adopting policies, with members moving to employers that had one, and with members simply
    finding out. Linked respondents separate those. Every sentence here says KNOWS, because that
    is what the indicator counts: "vet ej" is coded as not-known-to-exist, so a member moving
    from no to yes came to know of a policy, which is not the same claim as an employer
    introducing one and is the only one these data support.
    """
    mg = AKAVIA.get("movement_governance")
    if not mg:
        return ""
    g, l, lv, ac = mg["gained"], mg["lost"], mg["level"], mg["attrition_check"]
    return f"""<div class="depth" style="margin-top:22px"><p class="dk">The same people, on governance</p>
    {folded(f"""Of the <b>{g['n']:,} members who did not know of an AI policy at their workplace</b> in """
             f"""{h(mg['period'].split(' to ')[0])}, <b>{g['value']}% knew of one</b> by """
             f"""{h(mg['period'].split(' to ')[-1])} ({g['lo']}–{g['hi']}%). Of the {l['n']:,} who did know, """
             f"""{l['value']}% no longer did ({l['lo']}–{l['hi']}%). Across all {lv['n']:,} who answered in """
             f"""both rounds the share went {lv['from']}% to {lv['to']}%. [[note]] These count """
             f"""<b>knowing of</b> a policy, not employers having one: a member who answers that they do """
             f"""not know is counted as not knowing of one, so a move from no to yes is a member who came """
             f"""to know, which can mean their employer introduced a policy, that they changed employer, """
             f"""or that they found out about one that already existed. The reverse move can equally mean """
             f"""a job change or a policy nobody has mentioned since. Linked respondents who answered in """
             f"""both rounds, weighted on {h(mg['weighted_on'])}. This base tracks the rounds it comes """
             f"""from closely: {ac['linked_from']}% against {ac['full_wave_from']}% at the start and """
             f"""{ac['linked_to']}% against {ac['full_wave_to']}% at the end.""",
             style="margin:0 0 10px", label="What this counts, and who is in the base")}
    {figfooter("akavia_policy_flow.csv", f"{AKAVIA['meta']['source']}, {h(mg['period'])}; own processing. Linked respondents answering in both rounds. {AKAVIA['meta']['population']}", next_up="with the next Akavia panel wave")}
  </div>"""


def akavia_outcomes_block():
    """Outcomes: governance trailing use, the training gap, and who pays for the tools."""
    a = AKAVIA; m = a["meta"]; g = a["governance"]; tg = a["training"]; sh = a["shadow"]
    used = a["used_for"]
    gap = g["use"][-1] - g["policy"][-1]
    # Mark where a series crosses a change of instrument. The break list is generated by
    # survey-db from the comparability declarations in concepts.yaml; a value on the far side of
    # one is real and is shown, but it is not continuous with the values above it, and a table
    # that says nothing invites exactly the reading the caveat exists to prevent.
    breaks = (g.get("breaks_after") or {})
    notes = (g.get("break_notes") or {})
    first_new = {k: {n["first_on_new_instrument"] for n in v} for k, v in notes.items()}

    def cell(series, label, value):
        mark = "<sup>†</sup>" if label in first_new.get(series, set()) else ""
        cls = ' class="brk"' if mark else ""
        return f"<td{cls}>{value}%{mark}</td>"

    rows = "".join(
        f"<tr><td>{h(l)}</td>{cell('use', l, u)}{cell('policy', l, p)}{cell('strategy', l, s)}</tr>"
        for l, u, p, s in zip(g["labels"], g["use"], g["policy"], g["strategy"]))
    # The note is AUTHORED in data/akavia.yaml, not derived: concepts.yaml writes its reasons
    # for whoever maintains the pipeline, naming wave ids and answer codes, which is not page
    # prose. What is derived is WHERE the break falls, which is the part that must not drift.
    footnotes = "".join(
        f'<p class="brknote">† {h(n.get("page_note") or _break_reason(n["reason"]))}</p>'
        for series, ns in notes.items() for n in ns)
    uf = "".join(f"<li><b>{r['value']}%</b> {h(r['label'].lower())}</li>" for r in used)
    # The governance arrays run a wave behind the headline trend (they stop at May 2025 while
    # `trend` reaches May 2026), so the vintage must come from THIS block's own labels. Taking
    # it from meta['year'] printed a May 2025 observation as "In 2026".
    gy = g["labels"][-1]
    # Same trap, second instance. akavia.yaml carries `universe` for the shadow-AI block but
    # NOT for used_for, so the vintage is lost between the survey-db export (which records
    # "AI users, May 2025") and this page, and meta['year'] filled the gap with 2026. Assert a
    # vintage only when the data file actually carries one; otherwise say nothing.
    # PROPER FIX, upstream: have export_monitor.py carry what_ai_is_used_for's universe into
    # the site feed the way it already does for shadow_ai.
    uv = f", {h(a['used_for_universe'])}" if a.get("used_for_universe") else ""
    return f"""<div class="grouphdr" id="akavia-governance" style="margin-top:36px">Use, governance and who pays</div>
  <p class="secintro" style="margin-top:4px">Among Swedish professional-union members, workplace governance runs
    well behind actual use. In {h(gy)}, {g['use'][-1]}% used AI at work while only {g['policy'][-1]}% knew
    of a policy and {g['strategy'][-1]}% of a strategy, a gap of <b>{gap}pp</b>. The figures say <i>knows of</i>
    rather than <i>has</i>: about a fifth answer that they do not know, which is counted here as not knowing of
    one. Training runs the same way: {tg['wants_last']}% want to develop their AI skills, {tg['offered_last']}%
    have been offered it by an employer, against {tg['wants_first']}% and {tg['offered_first']}% in
    {h(m['first_year'])}.</p>
  <table class="minitab"><thead><tr><th>Wave</th><th>Uses AI</th><th>Knows of a policy</th><th>Knows of a strategy</th></tr></thead><tbody>{rows}</tbody></table>
  {footnotes}
  {akavia_policy_flow_block()}
  <p class="secintro" style="margin-top:14px">What the work actually is, among AI users{uv}:</p>
  <ul class="tight">{uf}</ul>
  {folded(f"""And who provides the tools: <b>{sh['private_account']}%</b> have a private e-mail account """
           f"""connected to a work AI tool, the employer pays for {sh['employer_pays']}% and """
           f"""{sh['self_pays']}% pay themselves. [[note]] Those shares are among workers using """
           f"""<b>standalone</b> AI tools, not among all workers, so they describe a subset and not the """
           f"""workforce.""", style="margin-top:14px", label="Who these percentages are of")}
  {figfooter("akavia_governance.csv", f"{m['source']}, {m['first_year']}–{m['year']}; own processing. {m['population']}", next_up="with the next Akavia panel wave")}
  {akavia_provenance(m)}"""

def squeeze_reading(em, series):
    """Which sentence the data allow: 'widens' (every gap negative, last wider than first),
    'level' (every gap negative, not wider at the end) or 'mixed' (the sign changes).

    History. Until v1.7 the module pooled ad records within each tier and read -3.1 -> -5.3pp,
    "widening", on the 2023 legacy index. On DAIOE g2gen v2025 the pooled gap became +0.3 ->
    -0.6pp. Magnus ruled on 8 Oct 2026: weight occupations by employment; the gap is then about
    -5pp and has not widened (-5.8pp 2020, -4.7pp 2025). The prose is chosen here from the data,
    never typed, so a reading cannot outlive its numbers again."""
    if all(r["gap"] < 0 for r in series):
        return "widens" if em["gap_last"] < em["gap_first"] else "level"
    return "mixed"


def squeeze_gap_pp(x):
    return f"{x:+.1f}".replace("-", "\u2212")


def outcomes_section(explorers):
    """Module 4 — Outcomes. Occupations Explorer + working conditions + entry-level squeeze (all live)."""
    em = ELS["meta"]
    return f"""<div class="rule module-sec" id="outcomes"><div class="wrap"><section>
  <p class="kicker">Module 4 · Outcomes · what happens to jobs and pay</p>
  <h2 class="sec">What does it mean for jobs and job quality?</h2>
  <p class="secintro">Exposure and demand are inputs; outcomes are what happens to workers. Three views: employment
    by occupation, working conditions, and the entry-level "canaries" signal on vacancies.</p>

  <div class="grouphdr" id="occupations-explorer" style="margin-top:26px">Employment by occupation</div>
  <p class="secintro" style="margin-top:4px">Swedish employment by occupation over time (and, soon, by region), with
    <a href="/daioe/">DAIOE</a> AI-exposure overlaid. Built and maintained in-house; yearly and monthly views.</p>
  <div class="explorers">{explorers}</div>

  {empexp_block()}

  {ybx_block()}

  {blsx_block()}

  {working_conditions_block()}

  {akavia_outcomes_block()}

  <div class="grouphdr" style="margin-top:36px">Entry-level openings and AI exposure</div>
  {mdelta_squeeze()}
  {note(
    {"widens": f"""In the most AI-exposed occupations, a smaller share of openings ask for no prior experience than in the
    least-exposed occupations, every year since {h(em['first_year'])}, and the gap has widened from
    {squeeze_gap_pp(em['gap_first'])}pp to <b>{squeeze_gap_pp(em['gap_last'])}pp in {h(em['last_year'])}</b>, with
    occupations weighted by employment. This is consistent with the canaries finding of our Same Storm, Different Boats
    study, but it is not independent evidence for it, and <b>this module counts ad records rather than distinct
    advertisements</b>.""",
     "level": f"""Exposed occupations advertise somewhat fewer entry-level openings. In the most AI-exposed third of
    occupations, {ELS['series'][-1]['high']:.1f}% of openings in {h(em['last_year'])} asked for no prior experience,
    against {ELS['series'][-1]['low']:.1f}% in the least exposed third: a gap of <b>{squeeze_gap_pp(em['gap_last'])}pp</b>,
    with occupations weighted by employment. <b>The gap has not widened</b>: it was {squeeze_gap_pp(em['gap_first'])}pp
    in {h(em['first_year'])}, and widest, {squeeze_gap_pp(em['gap_min'])}pp, in {h(em['gap_min_year'])}. A stable gap
    in levels is not evidence that AI is squeezing entry-level hiring, nor independent evidence for the canaries
    finding of our Same Storm, Different Boats study, and <b>this module counts ad records rather than distinct
    advertisements</b>.""",
     "mixed": f"""With occupations weighted by employment, the share of openings that ask for no prior experience is
    about the same in the most and the least AI-exposed occupations: the gap is {squeeze_gap_pp(em['gap_first'])}pp in
    {h(em['first_year'])} and <b>{squeeze_gap_pp(em['gap_last'])}pp in {h(em['last_year'])}</b>, and it changes sign in
    between. It is not evidence either way on the canaries finding of our Same Storm, Different Boats study, and
    <b>this module counts ad records rather than distinct advertisements</b>."""}[squeeze_reading(em, ELS["series"])],
    f"""Entry-level hiring is more cyclical than experienced
    hiring, the tightening cycle that began in April 2022 fell hardest on exactly these occupations, and this series
    starts in 2020 with no pre-pandemic baseline, so it cannot separate AI from the cycle. Each occupation's own share
    counts in proportion to its employment (SCB, 2024; occupations with at least 50 ad records a year), so a third of
    occupations reads as its typical job, not its typical ad. Until v1.7 the module pooled ad records instead, which let
    a few high-volume occupations near the boundaries between the thirds decide the gap; the widening it showed did
    not hold up (see the method's version history). It counts records because
    it reads totals from the JobTech API, which cannot be deduplicated; elsewhere on this page, counting
    records rather than advertisements manufactured an artefact of about thirty points.
    The Same Storm paper can separate them, because it observes employers and workers\u2019 ages and identifies
    within employers. Descriptive throughout: less-exposed work also skews lower-skill, so part of the level gap is
    structural. The same entry-level pattern appears in the international AI &quot;canaries&quot; literature on young
    workers, though no directly comparable cross-country series exists yet.""",
    "How this is counted, and what it cannot show")}
  <div class="dotwrap">{squeeze_svg(ELS)}</div>
  <div class="dblegend"><span><i class="lo"></i>least-exposed occupations</span><span><i class="hi"></i>most-exposed occupations</span></div>
  {figfooter("entry_level_squeeze.csv", f"{em['source']} × DAIOE {em['daioe_variant']} {em['daioe_version']} · occupations weighted by SCB employment 2024 · ad records, not distinct advertisements (see the note)", svg_name="entry_level_squeeze.svg", next_up="annually, with the JobTech year files")}
  {training_offer_block()}
  {jobquality_block()}
  {wages_block()}
  {related_research("outcomes")}
</section></div></div>"""


WAGE_COLORS = {"high": "var(--c2)", "mid": "var(--c4, #cc79a7)", "low": "var(--c3)"}
WAGE_LABELS = {"high": "most exposed", "mid": "middle", "low": "least exposed"}
SHORT = {"high": "most", "mid": "mid", "low": "least"}



# ── Change lines on the Swedish module headlines (ML, 23 Oct 2026) ──────────────────
# Same rule as the overview arrows (stat_overview): a module gets a line only when its source
# gives the previous period on the SAME definition; the arrow is the direction at the precision
# printed, "≈" when equal; where the source publishes margins of error, the arrow also needs the
# two intervals not to overlap. Modules without such a comparison get nothing. Every number is
# read from the generated data files.
def _md_arrow(new, old, nd=1, moe_new=None, moe_old=None):
    if moe_new is not None and moe_old is not None and abs(new - old) <= moe_new + moe_old:
        return "≈"
    n_, o_ = round(new, nd), round(old, nd)
    return "▲" if n_ > o_ else ("▼" if n_ < o_ else "≈")

def _md_sgn(x, nd=1):
    return f"{x:+.{nd}f}".replace("-", "−")

def mdelta(*parts):
    return ('<p class="mdelta">' + " · ".join(parts) +
            '<span class="mdnote">change on the previous period, same source and definition</span></p>')

def mdelta_demand():
    t = TREND["trend"]; pf = t["provisionalFrom"]; y = t["years"][pf - 1]
    f1, f0 = t["floor_values"][pf - 1], t["floor_values"][pf - 2]
    c1, c0 = t["ceiling_values"][pf - 1], t["ceiling_values"][pf - 2]
    return mdelta(f'{_md_arrow(f1, f0, 2)} floor {f1:.2f}% in {y} against {f0:.2f}% in {y - 1}',
                  f'{_md_arrow(c1, c0, 2)} ceiling {c1:.2f}% against {c0:.2f}%')

def mdelta_population():
    m = POPAI["meta"]
    if "headline_prev" not in m:
        return ""
    a = _md_arrow(m["headline"], m["headline_prev"], 0, m["headline_moe"], m["headline_prev_moe"])
    return mdelta(f'{a} {m["headline"]:g}% (±{m["headline_moe"]:g}) in {m["year"]} against '
                  f'{m["headline_prev"]:g}% (±{m["headline_prev_moe"]:g}) in {m["headline_prev_year"]}')

def mdelta_swe_adoption():
    am = ADOPT["meta"]; se = next(r for r in ADOPT["countries"] if r["is_se"])
    return mdelta(f'{_md_arrow(se["adoption"], se["prev"])} {se["adoption"]:.1f}% of firms with 10+ employees in '
                  f'{am["year"]} against {se["prev"]:.1f}% in {am["prev_year"]} (Eurostat series)')

def mdelta_squeeze():
    s1, s0 = ELS["series"][-1], ELS["series"][-2]
    return mdelta(f'{_md_arrow(s1["gap"], s0["gap"])} gap {_md_sgn(s1["gap"])} pp in {s1["year"]} '
                  f'against {_md_sgn(s0["gap"])} pp in {s0["year"]}')

def mdelta_jobquality():
    s1, s0 = JOBQ["series"][-1], JOBQ["series"][-2]
    return mdelta(f'{_md_arrow(s1["pm_gap"], s0["pm_gap"])} permanent contracts {_md_sgn(s1["pm_gap"])} pp in '
                  f'{s1["year"]} against {_md_sgn(s0["pm_gap"])} pp in {s0["year"]}',
                  f'{_md_arrow(s1["ft_gap"], s0["ft_gap"])} full-time {_md_sgn(s1["ft_gap"])} pp against '
                  f'{_md_sgn(s0["ft_gap"])} pp')

def mdelta_wages():
    c = next(c for c in WAGES["countries"] if c["key"] == "sweden"); s = c["series"]
    g1, g0 = s[-1]["high"] - 100, s[-2]["high"] - 100
    return mdelta(f'{_md_arrow(g1, g0)} most exposed third, Sweden: real median wage {_md_sgn(g1)}% '
                  f'{c["base_year"]}–{str(s[-1]["year"])[2:]} against {_md_sgn(g0)}% to {s[-2]["year"]}')


def empexp_svg(d):
    """Employment growth by AI-exposure bin (Hensvik and Nordström Skans 2019, Figure 1 style):
    one dot per twentieth of exposure, area by employment, and the employment-weighted fitted line."""
    m, bins = d["meta"], d["bins"]
    W, H = 640, 292
    x0, x1, top, bot = 60, 600, 22, 246
    ys = [r["growth_pct"] for r in bins]
    lo = 2 * (int(min(ys) // 2) - 1); hi = 2 * (int(max(ys) // 2) + 1)
    X = lambda p: x0 + p / 100 * (x1 - x0)
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    p = [f'<svg class="rankchart squeeze" viewBox="0 0 {W} {H}" role="img" aria-label="Employment growth '
         f'{m["window"]} by AI-exposure percentile, twenty bins; fitted slope {m["slope"]:.3f} '
         f'(95% interval {m["slope_lo"]:.3f} to {m["slope_hi"]:.3f})">']
    for t in range(lo, hi + 1, 2):
        p.append(f'<line class="grid" x1="{x0}" y1="{Y(t):.1f}" x2="{x1}" y2="{Y(t):.1f}"'
                 + (' style="stroke-width:1.4"' if t == 0 else "") + "/>")
        p.append(f'<text class="tick" x="{x0-6}" y="{Y(t)+3.5:.1f}" text-anchor="end">{t:+d}%</text>'
                 .replace("+0%", "0%").replace("-", "−"))
    for q in (0, 25, 50, 75, 100):
        p.append(f'<text class="tick" x="{X(q):.1f}" y="{bot+16}" text-anchor="middle">{q}</text>')
    p.append(f'<text class="tick" x="{(x0+x1)/2:.0f}" y="{H-8}" text-anchor="middle">AI-exposure percentile '
             f'(DAIOE, generative composite) → more exposed</text>')
    tw = sum(r["employed"] for r in bins)
    mx = sum(r["pctl"] * r["employed"] for r in bins) / tw
    my = sum(r["growth_pct"] * r["employed"] for r in bins) / tw
    a = my - m["slope"] * mx                                   # slope is per unit of percentile/100 in growth units
    f = lambda q: a + m["slope"] * q                          # both in percent: slope x 100 / 100
    p.append(f'<line x1="{X(0):.1f}" y1="{Y(f(0)):.1f}" x2="{X(100):.1f}" y2="{Y(f(100)):.1f}" '
             f'stroke="var(--c2)" stroke-width="2" stroke-dasharray="5 4"/>')
    mxe = max(r["employed"] for r in bins)
    for r in bins:
        p.append(f'<circle cx="{X(r["pctl"]):.1f}" cy="{Y(r["growth_pct"]):.1f}" '
                 f'r="{3 + 5 * (r["employed"] / mxe) ** 0.5:.1f}" fill="var(--c1)" fill-opacity=".8"/>')
    p.append("</svg>")
    return "".join(p)


def _neg(x, nd):
    return f"{x:.{nd}f}".replace("-", "−")


def empexp_block():
    """Outcomes: employment growth across AI exposure (applicability, not displacement). Descriptive."""
    m = EMPEXP["meta"]
    return f"""<div class="grouphdr" id="employment-exposure" style="margin-top:36px">Employment growth by AI exposure</div>
  <p class="secintro" style="margin-top:4px">AI exposure measures how far AI is technically applicable to an
    occupation's tasks. It takes no side on what follows: AI may automate parts of the work, augment it, raise
    productivity a little or a lot, or create new tasks, so exposed occupations can grow or shrink. The chart shows
    what has happened to employment so far. Across {m['n_occ']} occupations, employment growth {h(m['window'])} is
    flat across AI exposure (fitted slope {_neg(m['slope'], 3)}, 95% interval {_neg(m['slope_lo'], 3)} to
    {_neg(m['slope_hi'], 3)}), around an average of {m['mean_growth_pct']:.1f}%. Each dot is a twentieth of
    occupations by exposure, sized by employment. This describes employment counts; it is not an estimate of
    AI's effect.</p>
  <div class="dotwrap">{empexp_svg(EMPEXP)}</div>
  {folded(f"Why the window starts in 2023.[[note]] SCB's occupation coding improved in 2023: employed persons "
          f"without an occupation code fell from about 272,000 to 41,000. Growth over any window crossing 2023 "
          f"would mix real change with recoding. The window lengthens as SCB publishes new years; the "
          f"fastest-rising and fastest-declining occupations will be added with the second clean year.",
          cls="psub", style="margin:8px 0 0", label="Why the window starts in 2023")}
  {figfooter("employment_exposure.csv", f"SCB occupation register (YREG50BAS, SSYK 2012 4-digit), occupations with {m['min_employed']}+ employed, employment-weighted × {m['exposure']}", svg_name="employment_exposure.svg", next_up="SCB occupation register for 2025 (2027)")}
"""


YBX_PANELS = (("Job opportunities", (("large", "Large"), ("medium", "Medium"), ("small", "Small"))),
              ("Demand over the next five years", (("rise", "Rise"), ("unchanged", "Unchanged"), ("fall", "Fall"))))
YBX_ROWS = ("Least exposed fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Most exposed fifth")
# Favourable, neutral, unfavourable: the same three tones in both panels and in the live book's Figur 24.
YBX_SEG = (("var(--c1)", "#ffffff"), ("var(--border-2,#cfd8e1)", "var(--ink,#161d2b)"), ("var(--c2)", "var(--ink,#161d2b)"))
YBX_LABCOL = ("var(--c1)", "var(--muted,#65717f)", "var(--c2)")
# Which occupations drive the uneven rows. Editorial and round-specific, so keyed by round: a new round draws no
# notes until someone has read it (the build does not guess). Panel index, fifth -> lines.
YBX_NOTES = {"2026-2": {(0, 2): ("care work",), (0, 3): ("warehouse,", "retail,", "childcare"),
                        (1, 1): ("machine", "operators"), (1, 4): ("teachers",)}}


def ybx_svg(d):
    """Two panels of 100 per cent stacked bars (ML, 11 Dec 2026): Arbetsförmedlingen's job-opportunity and five-year
    demand levels, as shares of employees, in five equal groups of employees ranked by DAIOE exposure. Direct
    category labels above the first bar replace a legend; every segment of 7 per cent or more carries its value,
    rounded once from the full-precision yaml. Text is 12 px or more at the 640-px width (roast, 11 Dec)."""
    F = d["fifths"]
    notes = YBX_NOTES.get(d["meta"]["round"], {})
    W = 640
    x0, x1 = 168, 540
    X = lambda v: v / 100 * (x1 - x0)
    bh, step = 26, 36
    ph = 44 + 5 * step + 22                       # panel: title, category labels, five bars, gap
    H = 2 * ph
    p = [f'<svg class="rankchart ybx" viewBox="0 0 {W} {H}" role="img" aria-label="Share of employees by '
         f'Arbetsförmedlingen&#39;s assessment of their occupation&#39;s job opportunities and five-year demand, in '
         f'five equal groups of employees ranked by generative-AI exposure, {h(d["meta"]["round_name"])}">']
    for k, (title, cats) in enumerate(YBX_PANELS):
        top = k * ph
        p.append(f'<text x="0" y="{top + 16}" style="font-size:13.5px;font-weight:700;fill:var(--ink,#161d2b)">{h(title)}</text>')
        for i, r in enumerate(F):
            y = top + 44 + i * step
            p.append(f'<text x="{x0 - 10}" y="{y + 11}" text-anchor="end" style="font-size:12.5px;fill:var(--ink-2,#3a4657)">{YBX_ROWS[i]}</text>')
            p.append(f'<text x="{x0 - 10}" y="{y + 25}" text-anchor="end" style="font-size:11px;fill:var(--muted,#65717f)">{r["af_occupations"]} occupations</text>')
            left = 0.0
            for j, (key, lab) in enumerate(cats):
                v = float(r[key])
                fill, ink = YBX_SEG[j]
                if v > 0:
                    p.append(f'<rect x="{x0 + X(left):.1f}" y="{y}" width="{X(v):.1f}" height="{bh}" fill="{fill}" '
                             f'stroke="var(--bg,#ffffff)" stroke-width="1"/>')
                if v >= 7:
                    p.append(f'<text x="{x0 + X(left + v / 2):.1f}" y="{y + bh / 2 + 4.5:.1f}" text-anchor="middle" '
                             f'style="font-size:12.5px;fill:{ink}">{v:.0f}</text>')
                if i == 0:
                    p.append(f'<text x="{x0 + X(left + v / 2):.1f}" y="{top + 37}" text-anchor="middle" '
                             f'style="font-size:12.5px;font-weight:700;fill:{YBX_LABCOL[j]}">{lab}</text>')
                left += v
            for li, line in enumerate(notes.get((k, i + 1), ())):
                n = len(notes[(k, i + 1)])
                p.append(f'<text x="{x1 + 8}" y="{y + bh / 2 + 4.5 + (li - (n - 1) / 2) * 13:.1f}" '
                         f'style="font-size:11.5px;font-style:italic;fill:var(--muted,#65717f)">{h(line)}</text>')
    p.append("</svg>")
    return "".join(p)


def ybx_block():
    """Outcomes: Arbetsförmedlingen's occupation assessments beside AI exposure, per employee (ML, 9 and 11 Dec 2026).
    Every number is read from data/yrkesbarometer_x_daioe.yaml, never typed in, and rounded once, here. Exposure is
    not an effect, and AF's own texts name no AI: the paragraph says both. The header carries the finding (roast)."""
    m = YBX["meta"]
    F = {r["fifth"]: r for r in YBX["fifths"]}
    P = {r["fifth"]: r for r in YBX["prev_fifths"]}
    pc = lambda x: f"{x:.0f}%"
    reg = ", ".join(f'{r["rise_pct"]:.0f}% in {r["round"]}' for r in YBX["regime"])
    return f"""<div class="grouphdr" id="af-assessments" style="margin-top:36px">Most AI-exposed jobs: rated medium, rarely large</div>
  <p class="secintro" style="margin-top:4px">Twice a year Arbetsförmedlingen, the Swedish public employment
    service, rates each occupation's job opportunities and whether demand for it will rise over the next five years.
    Its assessments do not mention AI. In the {h(m['round_name'])} round, {pc(F[5]['large'])} of employees in the most
    exposed fifth work in occupations rated as having large job opportunities, against {pc(F[1]['large'])} in the
    least exposed fifth, and most of them ({pc(F[5]['medium'])}) are in occupations rated medium. The pattern is not a
    smooth slope. The second fifth, led by care work, has the best outlook, and the middle fifth, with warehouse,
    retail and childcare jobs, has the largest share in occupations rated small ({pc(F[3]['small'])}). This compares
    two independent assessments; it is not an estimate of AI's effect.</p>
  <div class="dotwrap">{ybx_svg(YBX)}</div>
  {folded(f"Arbetsförmedlingen states that its rounds cannot be compared over time.[[note]] The share of assessed "
          f"occupations with demand expected to rise shows why: {reg}. Read the differences between groups within "
          f"one round. In {h(m['prev_round_name'])} the job-opportunity pattern was the same: {pc(P[5]['large'])} of "
          f"employees in the most exposed fifth were in occupations rated large, against {pc(P[1]['large'])} in the "
          f"least exposed fifth, with the middle fifth again most often rated small ({pc(P[3]['small'])}). Shortage "
          f"of applicants is not shown, because its gap between exposure groups reversed between "
          f"{h(m['prev_round_name'])} and {h(m['round_name'])}. Each group holds a fifth of all employees on the "
          f"exposure ruler; {m['af_assessed']} of Arbetsförmedlingen's {m['af_occupations']} occupations carry an "
          f"assessment, covering {m['employees_covered']/1e6:.1f} of {m['employees_total']/1e6:.1f} million employees.",
          cls="psub", style="margin:8px 0 0", label="How the assessments move between rounds")}
  {figfooter("yrkesbarometer_x_daioe.csv", f"Arbetsförmedlingen, Yrkesbarometern, round {m['round']} ({m['round_name']}); employees: SCB YREG50BAS 2024; exposure: {m['ruler']}", svg_name="yrkesbarometer_x_daioe.svg", next_up="Yrkesbarometern, next round (June 2027)")}
"""


BLSX_CATS = (("faster", "Faster than average"), ("slower", "Slower"), ("decline", "Decline"))
# Which occupations drive the rows that stand out. Editorial and round-specific, keyed by projection period; a new
# round draws no notes until someone has read its occupation file (checked against occupations_2025_35.csv, 11 Dec).
BLSX_NOTES = {"2025–35": {(0, 4): ("office and", "service clerks"), (0, 5): ("software up,", "secretaries down"),
                         (1, 4): ("customer service,", "office clerks"), (1, 5): ("secretaries, sales", "representatives")}}


def blsx_svg(d):
    """US counterpart to ybx_svg (ML, 11 Dec 2026), same grammar and tones. Panel 1: 100 per cent stacked bars of
    employees by BLS's projected employment change (faster than the all-occupation average, slower but not falling,
    decline), in five equal groups of employees ranked by DAIOE exposure. Panel 2: the share of employees in
    occupations where BLS itself names AI as lowering employment (Table 1.12), one bar per group, values at the bar
    end. Rounded once, here, from the full-precision yaml."""
    F = d["fifths"]
    notes = BLSX_NOTES.get(d["meta"]["period"], {})
    W = 640
    x0, x1 = 168, 520                              # narrower than the Swedish chart: room for the notes
    X = lambda v: v / 100 * (x1 - x0)
    bh, step = 26, 36
    ph = 44 + 5 * step + 22
    ph2 = 30 + 5 * step + 6
    H = ph + ph2
    p = [f'<svg class="rankchart ybx" viewBox="0 0 {W} {H}" role="img" aria-label="Share of US employees by the '
         f'Bureau of Labor Statistics&#39; projected employment change for their occupation, {h(d["meta"]["period"])}, '
         f'and the share in occupations where BLS names AI as lowering employment, in five equal groups of employees '
         f'ranked by generative-AI exposure">']
    p.append(f'<text x="0" y="16" style="font-size:13.5px;font-weight:700;fill:var(--ink,#161d2b)">'
             f'Projected employment change, {h(d["meta"]["period"])}</text>')
    for i, r in enumerate(F):
        y = 44 + i * step
        p.append(f'<text x="{x0 - 10}" y="{y + 11}" text-anchor="end" style="font-size:12.5px;fill:var(--ink-2,#3a4657)">{YBX_ROWS[i]}</text>')
        p.append(f'<text x="{x0 - 10}" y="{y + 25}" text-anchor="end" style="font-size:11px;fill:var(--muted,#65717f)">{r["occupations"]} occupations</text>')
        left = 0.0
        for j, (key, lab) in enumerate(BLSX_CATS):
            v = float(r[key])
            fill, ink = YBX_SEG[j]
            if v > 0:
                p.append(f'<rect x="{x0 + X(left):.1f}" y="{y}" width="{X(v):.1f}" height="{bh}" fill="{fill}" '
                         f'stroke="var(--bg,#ffffff)" stroke-width="1"/>')
            if v >= 7:
                p.append(f'<text x="{x0 + X(left + v / 2):.1f}" y="{y + bh / 2 + 4.5:.1f}" text-anchor="middle" '
                         f'style="font-size:12.5px;fill:{ink}">{v:.0f}</text>')
            if i == 0:                             # outer labels flush to the bar ends, so a thin end segment cannot collide
                lx, anc = ((x0, "start"), (x0 + X(left + v / 2), "middle"), (x1, "end"))[j]
                p.append(f'<text x="{lx:.1f}" y="37" text-anchor="{anc}" '
                         f'style="font-size:12.5px;font-weight:700;fill:{YBX_LABCOL[j]}">{lab}</text>')
            left += v
        for li, line in enumerate(notes.get((0, i + 1), ())):
            n = len(notes[(0, i + 1)])
            p.append(f'<text x="{x1 + 8}" y="{y + bh / 2 + 4.5 + (li - (n - 1) / 2) * 13:.1f}" '
                     f'style="font-size:11.5px;font-style:italic;fill:var(--muted,#65717f)">{h(line)}</text>')
    top = ph
    p.append(f'<text x="0" y="{top + 16}" style="font-size:13.5px;font-weight:700;fill:var(--ink,#161d2b)">'
             f'In occupations where BLS names AI as lowering employment</text>')
    for i, r in enumerate(F):
        y = top + 30 + i * step
        v = float(r["ai_down"])
        p.append(f'<text x="{x0 - 10}" y="{y + bh / 2 + 4.5:.1f}" text-anchor="end" style="font-size:12.5px;fill:var(--ink-2,#3a4657)">{YBX_ROWS[i]}</text>')
        if v > 0:
            p.append(f'<rect x="{x0}" y="{y}" width="{X(v):.1f}" height="{bh}" fill="var(--c2)"/>')
        p.append(f'<text x="{x0 + X(v) + 6:.1f}" y="{y + bh / 2 + 4.5:.1f}" style="font-size:12.5px;fill:var(--ink,#161d2b)">{v:.0f}%</text>')
        for li, line in enumerate(notes.get((1, i + 1), ())):
            n = len(notes[(1, i + 1)])
            p.append(f'<text x="{x0 + X(v) + 44:.1f}" y="{y + bh / 2 + 4.5 + (li - (n - 1) / 2) * 13:.1f}" '
                     f'style="font-size:11.5px;font-style:italic;fill:var(--muted,#65717f)">{h(line)}</text>')
    p.append("</svg>")
    return "".join(p)


def blsx_block():
    """Outcomes, US counterpart to ybx_block (ML, 11 Dec 2026: Sweden and the USA only). Every number is read from
    data/bls_projections_x_daioe.yaml and rounded once, here. Unlike Arbetsförmedlingen, BLS builds AI into some of
    its projections, so the paragraph says the chart is partly BLS's own view of AI. Exposure is not an effect."""
    m = BLSX["meta"]
    F = {r["fifth"]: r for r in BLSX["fifths"]}
    pc = lambda x: f"{x:.0f}%"
    return f"""<div class="grouphdr" id="bls-projections" style="margin-top:36px">United States: exposed office jobs projected to shrink, exposed professional jobs to grow</div>
  <p class="secintro" style="margin-top:4px">Each year the US Bureau of Labor Statistics projects employment ten years
    ahead for some 800 occupations. In its {h(m['period'])} projections, {pc(F[5]['faster'])} of employees in the most
    exposed fifth work in occupations projected to grow faster than the all-occupation average of
    {m['avg_change_pct']:.1f}%, against {pc(F[1]['faster'])} in the least exposed fifth, led by software developers.
    Projected decline is concentrated one step down, in the fourth fifth ({pc(F[4]['decline'])}), where customer
    service representatives and general office clerks are the largest occupations. Unlike Arbetsförmedlingen, BLS
    builds AI into some of its projections: it names AI as lowering employment in {m['ai_down_occupations']}
    occupations, which hold {pc(F[4]['ai_down'])} and {pc(F[5]['ai_down'])} of employees in the two most exposed
    fifths and almost none below. The chart is therefore partly BLS's own view of AI. It compares exposure with a
    projection; it is not an estimate of AI's effect.</p>
  <div class="dotwrap">{blsx_svg(BLSX)}</div>
  {folded(f"How the groups are built.[[note]] Occupations are the {m['covered']} of BLS's {m['line_items']} "
          f"detailed occupations that DAIOE covers in its SOC 2018 version, holding {m['employment_covered_k']/1e3:.1f} "
          f"of {m['employment_total_k']/1e3:.1f} million jobs in 2025. They are ranked by exposure and cut into five "
          f"groups of equal employment, as for Sweden above. 'Faster than average' means projected growth above "
          f"BLS's all-occupation {m['avg_change_pct']:.1f}%; 'slower' means growth from zero up to that average. BLS "
          f"lists AI among the factors behind {m['ai_down_occupations']} occupations' projected fall in their share "
          f"of employment and {m['ai_up_occupations']} occupations' rise. The two countries' charts are side by "
          f"side, not on one scale: Arbetsförmedlingen rates job opportunities and demand, BLS projects employment "
          f"counts.",
          cls="psub", style="margin:8px 0 0", label="How the US groups are built")}
  {figfooter("bls_projections_x_daioe.csv", f"BLS Employment Projections {m['period']} (Tables 1.2 and 1.12); employment 2025; exposure: {m['ruler']}", svg_name="bls_projections_x_daioe.svg", next_up="BLS Employment Projections, next round (September 2027)")}
"""


def wages_svg(c):
    """Three-line indexed wage series (high/mid/low DAIOE-exposure terciles), one country.
    Same visual grammar as squeeze_svg; index base 100 = first year."""
    srs = c["series"]; n = len(srs)
    vals = [r[g] for r in srs for g in ("high", "mid", "low")]
    lo10 = 10 * (int(min(vals)) // 10)
    hi10 = 10 * (int(max(vals)) // 10 + 1)
    W, H = 640, 292
    x0, x1, top, bot = 60, 560, 22, 250
    X = lambda i: x0 + i / (n - 1) * (x1 - x0)
    Y = lambda v: bot - (v - lo10) / (hi10 - lo10) * (bot - top)
    p = [f'<svg class="rankchart squeeze" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label="Median wage by AI-exposure tercile, {c["label"]}, indexed to 100 in {c["base_year"]}">']
    for t in range(lo10, hi10 + 1, 10):
        gy = Y(t)
        p.append(f'<line class="grid" x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}"/>')
        p.append(f'<text class="tick" x="{x0-6}" y="{gy+3.5:.1f}" text-anchor="end">{t}</text>')
    for i, r in enumerate(srs):
        if r["year"] % 2 == 0 or i == n - 1:
            p.append(f'<text class="tick" x="{X(i):.1f}" y="{H-8}" text-anchor="middle">{r["year"]}</text>')
    colors, labels = WAGE_COLORS, WAGE_LABELS
    for g in ("low", "mid", "high"):
        pts = " ".join(f'{X(i):.1f},{Y(r[g]):.1f}' for i, r in enumerate(srs))
        p.append(f'<polyline points="{pts}" fill="none" stroke="{colors[g]}" stroke-width="2.2"/>')
        ey = Y(srs[-1][g])
        p.append(f'<text class="tick" x="{x1+5}" y="{ey:.1f}" '
                 f'fill="{colors[g]}">{srs[-1][g]:.0f}</text>')
        p.append(f'<text class="tick" x="{x1+5}" y="{ey+10:.1f}" '
                 f'fill="{colors[g]}" style="font-size:9px">{SHORT[g]}</text>')
    p.append("</svg>")
    return "".join(p)

def wages_block():
    """Outcomes sub-module: pay by AI-exposure tercile (Sweden + US charts, EU one-liner)."""
    w = WAGES
    charts = ""
    for c in w["countries"]:
        charts += (f'<div><p class="secintro" style="margin:0 0 4px;font-weight:600">{h(c["label"])}</p>'
                   f'<div class="dotwrap">{wages_svg(c)}</div>'
                   f'<p class="psub" style="margin-top:4px">{h(c["source"])}</p></div>')
    cavs = " ".join(f'<li>{cv}</li>' for cv in w["caveats"])
    return f"""<div class="grouphdr" id="wages" style="margin-top:36px">Wages in AI-exposed occupations</div>
  {mdelta_wages()}
  {folded(f'<b>{h(w["headline"].split(".")[0])}.</b>[[note]] {h(".".join(w["headline"].split(".")[1:]).strip())} '
          f'{h(w["intro"])}', style="margin-top:4px",
          label="How the thirds are cut, and the country detail")}
  <div class="two" style="grid-template-columns:1fr 1fr">{charts}</div>
  <div class="dblegend">{"".join(f'<span><i style="background:{WAGE_COLORS[g]}"></i>{WAGE_LABELS[g]} third</span>' for g in ("high", "mid", "low"))}</div>
  <p class="psub">{h(w["eu_line"])}</p>
  <ul style="color:var(--ink-2);font-size:13px;line-height:1.55">{cavs}</ul>
  {figfooter("wages_exposure.csv", "SCB wage structure statistics · BLS OEWS · Eurostat SES × DAIOE generative-AI composite (g2gen) v2025", svg_name="wages_sweden.svg", next_up="SCB and OEWS annual releases (spring 2027)")}
"""

def capability_section():
    """Module 5 (minor) — AI capability: how fast the technology itself moves. External
    series, summarised; capability in work-relevant units feeds DAIOE Track B."""
    # Generated by scripts/refresh_capability.py; monitor.yaml stays the hand-maintained
    # source for the watched facts, and is the fallback if the refresher has never run.
    c = CAPABILITY
    tiles = "".join(
        f'<div class="tile"><div class="stripe"></div><div class="num">{num_html(t["num"])}</div>'
        f'<div class="lab">{h(t["lab"])}</div><div class="foot">{h(t["foot"])}</div></div>'
        for t in c["facts"])
    links = " · ".join(f'<a href="{h(l["url"])}">{h(l["label"])}</a>' for l in c["links"])
    return f"""<div class="rule module-sec" id="capability"><div class="wrap"><section>
  <p class="kicker">Module 5 · Capability · what the technology can do <span class="preview-flag">◔ {h(c["flag"])}</span></p>
  <h2 class="sec">How fast is the technology itself moving?</h2>
  <p class="secintro">{h(c["intro"])}</p>
  <div class="tiles">{tiles}</div>
  <p class="psub" style="margin-top:8px">Sources: {links}. {h(c["caveat"])}</p>
  <p class="secintro" style="margin:22px 0 0"><b>The whole picture on one page.</b>
    A dated infographic with all five modules, generated from this page's own data:
    <a href="/aiel-monitor-onepager.pdf">download the two-page sheet (PDF)</a>, or the
    <a href="/aiel-monitor-onepager-sv.pdf">Swedish edition</a>. The figures on it come from different
    years and survey waves, so each states its own year.</p>
</section></div></div>"""

def stat_overview(lang="en"):
    """Overview-first landing: one door per spine module. Whole picture in ~20s; detail one click down.

    Entries marked role: driver are NOT questions about the labour market, they are the
    technology the four are measured against, and they render as a full-width band rather than
    as another card. Before 4 Aug 2026 capability sat in the grid as a fifth peer, which
    put five cards under a sentence promising four questions."""
    # The Exposure card is typed prose over a generated file: check it, as refresh_trend.py
    # --check does for the tiles (v1.7, 8 Oct 2026: the card said 37% and "among the highest"
    # while the module said 36.5% and third).
    _cm = CROSS["meta"]
    _rank = sorted(CROSS["countries"], key=lambda r: -r["share"])
    _se = next(i for i, r in enumerate(_rank) if r["is_se"])
    _ord = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]
    for o in MONITOR["overview"]:
        if o["k"] != "Exposure":
            continue
        want = [f'{_cm["mean_share"]:.1f}<span>%</span>' == o["num"],
                f'across {_cm["n_countries"]} European countries' in o["lab"],
                f'Sweden {_rank[_se]["share"]:.1f}%, {_ord[_se]} of the {_cm["n_countries"]}' in o["lab"],
                f'{_cm["variant"]} {_cm["daioe_version"]}' in o["foot"],
                f'EU-LFS {_cm["weight_year"]}' in o["foot"]]
        if not all(want):
            raise SystemExit(f"monitor.yaml overview Exposure card disagrees with cross_country.yaml "
                             f"(mean {_cm['mean_share']:.1f}%, Sweden {_rank[_se]['share']:.1f}% {_ord[_se]} of "
                             f"{_cm['n_countries']}, {_cm['variant']} {_cm['daioe_version']}, EU-LFS "
                             f"{_cm['weight_year']}); checks {want}. Retype the card.")
    # Six tiles, three by two (ML, 14 Oct 2026, from the approved design draft): the five
    # overview entries plus a "Demand · Sweden in depth" tile, which is GENERATED from the same
    # trend data the Swedish chart draws (floor and ceiling of the last full year, and the
    # whole-text multiple of 2006-08), never typed. Capability keeps its tag "external series":
    # it measures the technology, not the labour market (Schroeder, 4 Aug 2026).
    # Swedish (lang="sv", the /monitor/sv/ page): the same tiles from the *_sv fields in
    # monitor.yaml overview_more; every number in a Swedish label must also be in the English one.
    sv = lang == "sv"
    L = (lambda a, b: b) if sv else (lambda a, b: a)
    dec = (lambda x: x.replace(".", ",")) if sv else (lambda x: x)
    more = MONITOR["overview_more"]
    t = TREND["trend"]; tm = TREND["meta"]; pf = t["provisionalFrom"]
    _yr, _fl, _ce = t["years"][pf - 1], t["floor_values"][pf - 1], t["ceiling_values"][pf - 1]
    _mult = int(round(float(tm["multiple"]) / 10.0) * 10)
    _base = tm["base_years"].replace("-", "–").replace("2006–2008", "2006–08")
    se_tile = {"k": L("Demand · Sweden in depth", "Efterfrågan · Sverige på djupet"), "tag": "LIVE",
               "num": f'{dec(f"{_fl:.2f}")}–{dec(f"{_ce:.2f}")}<span>%</span>',
               "lab": L(f"of Swedish job ads in {_yr} asked for AI skills, floor to ceiling, on our measure. "
                        f"Ads naming an AI skill: about {_mult} times the {_base} level.",
                        f"av de svenska jobbannonserna {_yr} efterfrågade AI-kompetens, från golv till tak, "
                        f"enligt vårt mått. Annonser som nämner en AI-kompetens: ungefär {_mult} gånger nivån {_base}."),
               "foot": L(f"JobTech / Platsbanken · {DEF_VERSION} · distinct ads · {_yr}",
                         f"JobTech / Platsbanken · {DEF_VERSION} · unika annonser · {_yr}"),
               "anchor": "#demand", "cls": "b", "base": more["Sweden"]["base"]}
    # Change on the previous period (ML, 23 Oct 2026, after the Stanford AI Economic Indicators
    # benchmark, ai-monitor/notes/stanford-indicators-lessons_2026-10-23.md). Mechanical rule, no
    # grading: a card gets an arrow only when its source gives the previous period on the SAME
    # definition; the arrow is the direction of change at the precision shown, "≈" when equal at
    # that precision. Cards with no like-for-like earlier figure get an asterisk and the one-line
    # note under the grid, nothing more. Every number comes from the generated data files.
    def _arr(new, old, nd=1):
        n_, o_ = round(new, nd), round(old, nd)
        return "▲" if n_ > o_ else ("▼" if n_ < o_ else "≈")
    def _pp(new, old, nd=1):
        a_ = _arr(new, old, nd)
        return a_ if a_ == "≈" else f"{a_} {dec(f'{abs(new - old):.{nd}f}')} {L('pp', 'p.e.')}"
    _am = ADOPT["meta"]; _sa = next(r for r in ADOPT["countries"] if r["is_se"])
    _us = next(c for c in WAGES["countries"] if c["key"] == "us")["series"]
    _g1, _g0 = _us[-1]["high"] - _us[-1]["low"], _us[-2]["high"] - _us[-2]["low"]
    _span0 = f'{_us[0]["year"]}–{str(_us[-2]["year"])[2:]}'
    for o in MONITOR["overview"]:
        if o["k"] == "Outcomes" and f"{abs(_g1):.1f}" not in o["num"]:
            raise SystemExit(f"monitor.yaml Outcomes card {o['num']} disagrees with wages.yaml US gap {_g1:.1f}")
    deltas = {
        "Exposure": (f'{_pp(_cm["mean_share"], _cm["mean_share_prev"])} {L("on", "mot")} {_cm["prev_year"]} · '
                     f'{L("Sweden", "Sverige")} {_pp(_rank[_se]["share"], _cm["se_share_prev"])}'),
        "Adoption": (f'{_pp(_am["eu_avg"], _am["eu_avg_prev"])} {L("on", "mot")} {_am["prev_year"]} · '
                     f'{L("Sweden", "Sverige")} {_pp(_sa["adoption"], _sa["prev"])}'),
        "Outcomes": (f'{_pp(_g1, _g0)} {L("on", "mot")} {_span0} '
                     f'({dec(f"{_g0:.1f}").replace("-", "−")} {L("pp", "p.e.")})'),
    }
    _fl0, _ce0 = t["floor_values"][pf - 2], t["ceiling_values"][pf - 2]
    se_tile["delta"] = (f'{_arr(_fl, _fl0, 2)} {L("from", "från")} {dec(f"{_fl0:.2f}")}–{dec(f"{_ce0:.2f}")}% '
                        f'{L("in", "år")} {_yr - 1}')
    nostar = {"Demand", "Capability"}          # no like-for-like earlier figure on record
    import re as _re
    _nums = lambda x: sorted(_re.findall(r"\d+(?:[.,]\d+)?", x.replace(",", ".")))
    order = []
    for o in MONITOR["overview"]:
        mo = more.get(o["k"], {})
        o = {**o, "delta": deltas.get(o["k"]), "star": o["k"] in nostar}
        if sv:
            if _nums(mo["lab_sv"]) != _nums(o["lab"]):
                raise SystemExit(f"monitor.yaml overview_more {o['k']}: the Swedish label's numbers "
                                 f"{_nums(mo['lab_sv'])} differ from the English {_nums(o['lab'])}. Retype it.")
            o = {**o, "k": mo["k_sv"], "tag": mo["tag_sv"], "lab": mo["lab_sv"], "foot": mo["foot_sv"],
                 "num": dec(o["num"])}
        order.append({**o, "base": mo.get("base")})
        if o["anchor"] == "#demand":
            order.append(se_tile)
    pre = "/monitor/" if sv else ""
    cards = ""
    for o in order:
        cls = f' {o["cls"]}' if o["cls"] else ""
        tag = f'<span class="otag">{h(o.get("tag", ""))}</span>' if o.get("tag") else ""
        b = o.get("base")
        basel = (f'<a class="obase" href="{h(b["href"])}">{h(b["label_sv"] if sv else b["label"])}</a>'
                 if b else "")
        # Cards are no longer one big link: each has two doors, the research base and the module.
        cards += (f'<div class="ovcard{cls}"><div class="stripe"></div>'
                  f'<div class="ok"><span>{h(o["k"])}</span>{tag}</div><div class="onum">{o["num"]}{'<sup class="ostar">*</sup>' if o.get("star") else ""}</div>'
                  + (f'<div class="odelta">{h(o["delta"])}</div>' if o.get("delta") else "") +
                  f'<div class="olab">{h(o["lab"])}</div>'
                  f'<div class="ofoot"><span>{h(o["foot"])}</span></div>'
                  f'<div class="odoors"><span class="obasewrap">{L("Research base", "Underlag")}: {basel}</span>'
                  f'<a class="go" href="{pre}{o["anchor"]}">{L("Open →", "Öppna (engelska) →") if sv else "Open →"}</a></div></div>')
    _fz = _frozen_date()
    if sv:
        for en_m, sv_m in [("January","januari"),("February","februari"),("March","mars"),("April","april"),("May","maj"),("June","juni"),("July","juli"),("August","augusti"),("September","september"),("October","oktober"),("November","november"),("December","december")]:
            _fz = _fz.replace(en_m, sv_m)
    strip = (f'<div class="citestrip"><span>{L("Cite", "Citera")}: AI-Econ Lab (2026). <i>AIEL Monitor</i> {DEF_VERSION} '
             f'({L("frozen", "fryst")} {h(_fz)}). '
             f'{L("Every figure also has its own Cite link.", "Varje figur har också en egen citeringslänk.")}</span>'
             f'<span class="citelinks">'
             + (f'<a href="/monitor/brief/sv/">Månadsbrevet</a><a href="/aiel-monitor-onepager-sv.pdf">Hela bilden, 2 sidor (PDF)</a>'
                f'<a href="/monitor/methods/">Metod och validering (engelska)</a><a href="/research/">Forskning</a>'
                if sv else
                f'<a href="/monitor/brief/">Monthly brief</a><a href="/aiel-monitor-onepager.pdf">The whole picture, 2 pages (PDF)</a>'
                f'<a href="/monitor/methods/">Method and validation</a><a href="/research/">Working papers</a>')
             + '</span></div>')
    return f"""<div class="rule" id="overview"><div class="wrap"><section style="padding-top:8px">
  <div class="ovgrid ovgrid3">{cards}</div>
  <p class="ovnote">{L("Arrows: change on the previous period, same source and definition. * No like-for-like earlier figure.",
                       "Pilar: förändring mot föregående period, samma källa och definition. * Ingen jämförbar tidigare siffra.")}</p>
  {strip}
</section></div></div>"""


def subnav():
    """Sticky spine nav under the masthead; scrollspy in app.js marks the active module."""
    items = [("#exposure", "Exposure"), ("#demand", "Demand"),
             ("#adoption", "Adoption"), ("#outcomes", "Outcomes"),
             ("#capability", "Capability")]
    # No "AISCAF" item (ML, 14 Oct 2026): in this row it read as a sixth theme of AI's impact.
    # The cluster section is reached from the hero's "More from the cluster" link instead.
    links = "".join(f'<a href="{a}" data-spy="{a[1:]}">{t}</a>' for a, t in items)
    return f'<nav class="subnav" aria-label="Monitor modules"><div class="wrap">{links}</div></nav>'


def partner_mark(stem, h_px, alt):
    """One partner logo, as the theme-swapped pair of <img> the CSS expects.

    Module level since 2 Sep 2026 because the brief footer needs the same marks as the Monitor
    strip, and two copies of this markup would drift: the trimmed filenames and the
    dark-ink/light-ink class pair are the two things that must not be got wrong (see
    docs/assets/logos/README.md, "Trim the padding, or the mark disappears").

    h_px sizes the WORDMARK, not the image: WASP-HS is 12.5:1 and the trimmed AISCAF mark 3:1,
    so equal image heights make one of them far too small. Callers pass different numbers.
    """
    st = f"height:{h_px}px;width:auto"
    return (f'<img class="logo-dark-ink" src="/assets/logos/{stem}_dark_ink_trim.png" '
            f'alt="{alt}" style="{st}">'
            f'<img class="logo-light-ink" src="/assets/logos/{stem}_light_ink_trim.png" '
            f'alt="{alt}" style="{st}">')


def partner_strip():
    """The "Part of" strip: AISCAF and WASP-HS at the foot of the Monitor.

    Consent is on record: Magnus asked Christofer (WASP-HS) on 28 Aug 2026 whether both marks
    could go on the Monitor, and Hanna Nordin sent the official files on 1 Sep. Julia sent the
    AISCAF files the same week.

    THREE THINGS THIS MARKUP IS DOING, none of them obvious:

    1. TWO FILES PER MARK, swapped by theme in CSS. The AISCAF mark is drawn in #2e2e2e, so on
       the dark palette it is black on near-black and effectively disappears. A single file
       cannot serve both themes.
    2. THE TRIMMED FILES. Julia's PNGs are 561x427 with the ink in the top 185 rows, so 57 per
       cent of the canvas is transparent padding and a CSS height on the untrimmed file renders
       a mark half the size asked for.
    3. SIZED ON THE WORDMARKS, not on image height. WASP-HS is 12.5:1 and the trimmed AISCAF
       mark 3:1; matching image heights makes one of them far too small either way round.

    "Part of" rather than a row of sponsor logos, because that is the true relationship: the lab
    contributes to AISCAF, WASP-HS finances the cluster. Örebro and Ratio are deliberately NOT
    here; they are where the work is done, which is a different thing, and putting all four in
    one row would say there are four sponsors.
    """
    mark = partner_mark
    # NOT "Part of". The lab was initiated in 2019 and AISCAF in September 2025, and the lab
    # is not inside the cluster: Örebro is a node, and the cluster funds part of the team.
    # Strip and hero say "a WASP-HS research cluster" at WASP-HS's request (Christofer,
    # 18 Oct 2026); the funding itself is stated on About (site.yaml) and in the brief line.
    # "Part of" claims the first thing and implies the cluster came first; "contributes to",
    # which the About page used to say, errs the other way and hides the funding entirely.
    # Stating the two facts and the date lets a preposition stop doing work it cannot do.
    return (f'<div class="partner-strip">'
            f'<p class="kicker" style="margin:0 0 12px">Research cluster and funder</p>'
            f'<div style="display:flex;align-items:center;gap:34px;flex-wrap:wrap">'
            f'{mark("aiscaf", 30, "AISCAF")}{mark("wasphs", 15, "WASP-HS")}</div>'
            f'<p class="psub" style="margin:10px 0 0;font-size:12.5px">AI-Econ Lab, since 2019 · '
            f'The lab is based at Örebro University and Ratio. Örebro University is one of the '
            f'three nodes of AISCAF, a WASP-HS research cluster.</p></div>')

def _country_rows():
    """One row per country for the search box: exposure, firm adoption and job-ad demand where
    each source covers the country. Values come from the same files the modules draw."""
    sv_names = {"LU": "Luxemburg", "NL": "Nederländerna", "SE": "Sverige", "BE": "Belgien", "CY": "Cypern",
                "DE": "Tyskland", "DK": "Danmark", "CH": "Schweiz", "LT": "Litauen", "FR": "Frankrike",
                "IE": "Irland", "UK": "Storbritannien", "AT": "Österrike", "FI": "Finland", "NO": "Norge",
                "PL": "Polen", "SI": "Slovenien", "PT": "Portugal", "EE": "Estland", "IS": "Island", "MT": "Malta",
                "CZ": "Tjeckien", "HR": "Kroatien", "LV": "Lettland", "EL": "Grekland", "HU": "Ungern",
                "SK": "Slovakien", "IT": "Italien", "ES": "Spanien", "BG": "Bulgarien", "ME": "Montenegro",
                "RS": "Serbien", "MK": "Nordmakedonien", "BA": "Bosnien och Hercegovina", "RO": "Rumänien",
                "TR": "Turkiet"}
    extra_sv = {"Singapore": "Singapore", "Hong Kong": "Hongkong", "Canada": "Kanada", "UAE": "Förenade Arabemiraten",
                "United States": "USA", "Chile": "Chile", "Australia": "Australien", "Mexico": "Mexiko",
                "New Zealand": "Nya Zeeland"}
    rank = sorted(CROSS["countries"], key=lambda r: -r["share"])
    rows = {}
    for i, r in enumerate(rank):
        rows[r["name"]] = {"en": r["name"], "sv": sv_names.get(r["code"], r["name"]), "code": r["code"],
                           "exp": r["share"], "exp_rank": i + 1, "exp_n": len(rank), "exp_year": r["year"]}
    code_by_name = {v["en"]: v["code"] for v in rows.values()}
    for r in ADOPT["countries"]:
        n = next((k for k, v in rows.items() if v["code"] == r["code"]), None)
        if n:
            rows[n].update(adopt=r["adoption"], adopt_year=r["year"])
    for r in DEMAND["countries"]:
        n = r["name"] if r["name"] in rows else None
        if not n:
            rows[r["name"]] = {"en": r["name"], "sv": extra_sv.get(r["name"], r["name"]), "code": ""}
            n = r["name"]
        rows[n].update(dem=r["share"], dem_year=r["year"])
    return list(rows.values())


def search_box(lang="en"):
    """'Find a country or an occupation' (ML, 14 Oct 2026). Countries answer inline from the
    Monitor's own files; occupations open the DAIOE lookup at that occupation. Regions join when
    the regional series is released (held for the AI Sweden function, data/function.yaml)."""
    sv = lang == "sv"
    L = (lambda a, b: b) if sv else (lambda a, b: a)
    data = json.dumps({"lang": lang, "countries": _country_rows()}, ensure_ascii=False)
    return f"""<form class="monsearch" role="search" id="monsearch" autocomplete="off">
  <label for="monq">{L("Find a country or an occupation", "Sök ett land eller ett yrke")}</label>
  <div class="msrow"><input id="monq" type="search" list="monqlist" spellcheck="false"
      placeholder="{L("e.g. Denmark, nurse, lärare", "t.ex. Danmark, sjuksköterska, teacher")}">
    <button type="submit">{L("Show", "Visa")}</button></div>
  <datalist id="monqlist"></datalist>
  <div class="msout" id="msout" aria-live="polite"></div>
  <script type="application/json" id="monsearch-data">{data.replace("</", "<\\/")}</script>
</form>"""


def monitor_sv():
    """The Swedish Monitor page (/monitor/sv/), 14 Oct 2026: the top of the Monitor in Swedish
    (title, lede, cluster marks, search, the six tiles, citation) with doors to the Swedish brief
    and two-pager. The modules themselves are English for now and say so; a full Swedish Monitor
    needs a frozen glossary and Lydia's proofreading (master plan v7), never run-time translation."""
    m = MONITOR
    mods = [("#exposure", "Exponering"), ("#demand", "Efterfrågan"), ("#adoption", "Användning"),
            ("#outcomes", "Utfall"), ("#capability", "Förmåga")]
    modlinks = "".join(f'<a class="btn ghost" href="/monitor/{a}">{t}</a>' for a, t in mods)
    body = f"""<div class="wrap"><div class="hero" style="padding-bottom:10px"><div class="herogrid herotop">
  <div>
  <div class="eyebrow"><span class="dot"></span> Av forskare, för forskare och samhället</div>
    <h1 class="title">AIEL Monitor</h1>
    <p class="lede" style="max-width:62ch">{h(m['lede_sv'])}</p>
    <div class="herocluster">
      <a class="hcmarks" href="https://www.aiscaf.se/w/ac/" aria-label="AISCAF">{partner_mark("aiscaf", 22, "AISCAF")}</a>
      <a class="hcmarks" href="https://wasp-hs.org" aria-label="WASP-HS">{partner_mark("wasphs", 11, "WASP-HS")}</a>
      <p class="psub">AI-Econ Lab sedan 2019 · Örebro universitet och Ratio · Örebro är en nod i AISCAF, ett
        forskningskluster inom WASP-HS · <a href="/monitor/#cluster">Mer från klustret (engelska) →</a></p>
    </div>
    <p class="langsw"><a href="/monitor/">EN</a> · <a href="/monitor/sv/" aria-current="page">SV</a></p>
  </div>
  {search_box("sv")}
</div></div></div>

{stat_overview("sv")}

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Modulerna i detalj</p>
  <h2 class="sec">Fem moduler, med Sverige på djupet i varje.</h2>
  <p class="secintro">Modulerna med diagram, metod och data finns än så länge bara på engelska. Månadsbrevet och
    sammanfattningen på två sidor finns på svenska.</p>
  <div class="cta-row">{modlinks}</div>
</section></div></div>"""
    return shell("AIEL Monitor · " + SITE['brand']['name'],
                 "AIEL Monitor: vad data och forskning visar om AI och arbete, internationellt och för Sverige på djupet.",
                 "/monitor/sv/", body, lang="sv")


def function_slot():
    """The AI Sweden function's band above the Monitor's title. OFF until the consortium is
    signed (data/function.yaml, enabled: false); returns nothing until then. Built now so it
    is ready on signing day (ML, 14 Oct 2026)."""
    f = FUNCTION
    if not f.get("enabled"):
        return ""
    marks = "".join(partner_mark(m_["stem"], m_["h"], m_["alt"]) for m_ in f.get("marks", []))
    return (f'<div class="fnslot"><div class="fnmarks">{marks}</div>'
            f'<p><b>{h(f["name"])}</b> · {h(f["line"])}</p></div>')


def cluster_section():
    """The AISCAF cluster on the Monitor (14 Oct 2026). Others' work is shown as theirs, with full
    credit and a link to the producer; see the rules at the top of data/cluster.yaml."""
    cards = ""
    for it in CLUSTER["items"]:
        links = " · ".join(f'<a href="{h(l["href"])}">{h(l["label"])} →</a>' for l in it.get("links", []))
        cite = (f'<details class="figcite"><summary>Cite</summary><p>{h(it["cite"])}</p></details>'
                if it.get("cite") else "")
        cards += (f'<div class="prod clcard"><p class="kicker" style="margin:0 0 6px">{h(it["kicker"])}</p>'
                  f'<h3>{h(it["title"])}</h3><p>{h(it["text"])}</p>'
                  f'<p class="mono" style="font-size:12px;margin:8px 0 0">{links}</p>{cite}</div>')
    return f"""<div class="rule" id="cluster"><div class="wrap"><section>
  <p class="kicker">AISCAF · the research cluster</p>
  <h2 class="sec">The Monitor and the cluster around it.</h2>
  <p class="secintro">{h(CLUSTER["intro"])}</p>
  <div class="clgrid">{cards}</div>
  {partner_strip()}
</section></div></div>"""


def monitor():
    m = MONITOR
    tiles = ""
    for t in m["tiles"]:
        cls = f' {t["cls"]}' if t["cls"] else ""
        tiles += (f'<div class="tile{cls}"><div class="stripe"></div><div class="num">{num_html(t["num"])}</div>'
                  f'<div class="lab">{h(t["lab"])}</div><div class="foot">{h(t["foot"])}</div></div>')
    seg = ""
    for c in m["segmentation"]["cards"]:
        seg += (f'<div class="prod"><h3><span style="display:inline-block;width:11px;height:11px;border-radius:3px;'
                f'background:var({c["color"]});margin-right:8px"></span>{h(c["name"])}</h3><p>{h(c["text"])}</p></div>')
    # The caveat prose lives in monitor.yaml and cannot carry an f-string, so it uses the
    # same placeholder convention as the masthead and is substituted here. It states both
    # corpus counts in one sentence, which is exactly the kind of figure that goes stale.
    def _fill(txt):
        return fill_placeholders(txt)
    caveats = "".join(f"<li>{_fill(c)}</li>" for c in m["caveats"])
    explorers = ""
    for e in DAIOE["explorers"]:
        explorers += f"""<div class="explorer">
  <div class="charthead"><div class="charttitle">{h(e['name'])}</div>
    <a class="mono" style="font-size:12px" href="{e['open']}">Open full ↗</a></div>
  <p class="psub" style="margin:2px 0 10px">{h(e['desc'])}</p>
  <div class="embedwrap"><iframe src="{e['embed']}" title="{h(e['name'])}" loading="lazy"
    referrerpolicy="no-referrer" sandbox="allow-scripts allow-same-origin allow-forms allow-popups"></iframe></div>
</div>"""
    body = f"""<div class="wrap"><div class="hero" style="padding-bottom:10px"><div class="herogrid herotop"><div>
  <!-- New top, 14 Oct 2026 (ML approved the design draft "Monitor top: proposed vs now"):
       title, one-paragraph lede, the cluster marks, then the summary tiles directly below,
       so the whole picture is on the first screen. The cross-country hero chart moved out:
       the Exposure tile now carries the international opener, and Module 1 the full chart. -->
  {function_slot()}
  <div class="eyebrow"><span class="dot"></span> By researchers, for researchers and society</div>
    <h1 class="title">{h(m['headline'])}</h1>
    <p class="lede" style="max-width:62ch">{h(m['lede'])}</p>
    <div class="herocluster">
      <a class="hcmarks" href="https://www.aiscaf.se/w/ac/" aria-label="AISCAF">{partner_mark("aiscaf", 22, "AISCAF")}</a>
      <a class="hcmarks" href="https://wasp-hs.org" aria-label="WASP-HS">{partner_mark("wasphs", 11, "WASP-HS")}</a>
      <p class="psub">AI-Econ Lab, since 2019 · Örebro University and Ratio · Örebro is a node of
        AISCAF, a WASP-HS research cluster · <a href="#cluster">More from the cluster ↓</a></p>
    </div>
    <p class="langsw"><a href="/monitor/" aria-current="page">EN</a> · <a href="/monitor/sv/" lang="sv">SV</a></p>
  </div>
  {search_box("en")}
</div></div></div>

{stat_overview()}

<div class="wrap" style="padding-bottom:6px">{sweden_trend_panel("#method")}</div>

{subnav()}

{exposure_section()}

{demand_section(tiles, seg)}

{adoption_section()}

{outcomes_section(explorers)}

{capability_section()}

{cluster_section()}

<div class="rule" id="method"><div class="wrap"><section>
  <p class="kicker">Method · sources, versions and limits</p>
  <h2 class="sec">What we measure, and what we don't yet.</h2>
  <div class="prose" style="margin-top:16px">
    <p>The measure runs on public data with one exception, described below. The Swedish demand series reads every
      open and historical advertisement in Sweden's public job board (Platsbanken), 2006 onwards. An ad counts
      when its text names an AI skill; the stricter floor counts it only when the skill sits in the role's own
      tasks or requirements. The term list behind the measure is versioned and kept current against new AI
      vocabulary, and every chart states which version produced it. Every figure here can be downloaded as data,
      and the advertisements behind the Swedish series are public and openly licensed, so the series can be
      rebuilt from source. The <a href="/monitor/methods/">methods page</a> documents the estimand, the
      lexicon layer by layer with its published sources, the full version history with fingerprints, and the
      validation figures for each freeze; it also states plainly what is not yet published. Exposure, adoption
      and cross-country demand come from DAIOE, Eurostat and the Stanford AI Index.</p>
    <p>The exception is the worker-side layer, which comes from
      <a href="https://www.akavia.se/politik-paverkan/sakomraden/ai-digitalisering/">Akavia</a>, a Swedish
      professional union that surveys its members through a web panel and shares the de-identified results with
      the lab. We publish aggregated figures with attribution and keep the underlying records private; cells
      below 50 respondents are never shown. Akavia does not fund the lab and does not see results before
      publication. The processing, and any error in it, is ours.</p>
    <h3>Nordic coverage, as of September 2026</h3>
    <p>The country charts highlight the Nordics, and how far the Nordic frame reaches differs by
      module, so the state is set out here rather than implied. <b>Exposure</b> covers all five:
      Sweden, Denmark, Norway, Finland and Iceland. <b>Adoption</b> and the firm-size cut cover
      four; Iceland has no row in Eurostat's AI table. <b>Adoption by industry</b> is Sweden only,
      because Eurostat publishes a single all-activities aggregate and the industry breakdown comes
      from SCB's national release. <b>Demand</b>, from job advertisements, and the <b>entry-level
      outcomes</b> from the registers are Sweden only, as is the worker survey. Danish and
      Norwegian advertisement sources are under assessment; a second country enters the demand
      series only when its coverage has been measured, not when access has been arranged.</p>
    <h3>Caveats, in plain sight</h3><ul style="color:var(--ink-2);font-size:14px;line-height:1.6">{caveats}</ul>
    <h3>How to cite</h3>
    <p>The monitor is a citable public good. Every figure has a <b>Cite</b> link under it. Our own series
      (the job-advertisement series and DAIOE) are cited as the Monitor, by version and freeze date. A series
      someone else produces is cited to that producer first (SCB, Eurostat, Akavia, Tillväxtanalys and so on),
      with the Monitor as where it was compiled. Work by others in the AISCAF cluster is cited to its authors.</p>
    <p class="citebox">AI-Econ Lab (2026). AIEL Monitor {DEF_VERSION} (frozen {_frozen_date()}). Örebro University and
      Ratio. https://ai-econlab.com/monitor/. Accessed [date].</p>
  </div>
</section></div></div>"""
    return shell(f"The AI-Econ Lab Monitor · {SITE['brand']['name']}",
                 "A public monitor of AI in the Swedish labour market: demand, use and barriers, on public data.",
                 "/monitor/", body, jsonld=dataset_ld(), need_chart=True)

def about():
    c = SITE["contact"]; bk = SITE["book"]
    eu, ed, eobf = email_bits(c["email"])
    labdesc = "".join(f"<p>{linkify(p)}</p>" for p in SITE["about_paras"])
    clinks = "".join(f'<a href="{l["href"]}">{h(l["label"])}</a> ' for l in c.get("links", []))
    booktitle = f'<a href="{bk["url"]}">{h(bk["title"])}</a>' if bk.get("url") else h(bk["title"])
    booklink = f' <a class="lchip" href="{bk["url"]}">View the book →</a>' if bk.get("url") else ""
    partners = "".join(
        f'<li><b>{h(p["name"])}</b>' +
        (f' (<a href="{p["url"]}">site</a>)' if p.get("url") else "") +
        f' · {h(p["what"])}</li>' for p in SITE.get("data_partners", []))
    sup = SITE.get("support") or {}
    supgroups = ""
    for g in sup.get("groups", []):
        lis = "".join(f"<li>{h(i)}</li>" for i in g["items"])
        supgroups += (f'<div><div class="grouphdr">{h(g["kind"])}</div>'
                      f'<p class="psub" style="margin:0 0 8px">{h(g["note"])}</p>'
                      f'<ul class="tight" style="font-size:13.5px;color:var(--ink-2)">{lis}</ul></div>')
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">About</p><h2 class="sec">An economics-led lab on AI and the future of work</h2></div>
<section style="padding-top:14px"><div class="prose">
  <p>The AI-Econ Lab studies how artificial intelligence is reshaping firms, workers and labour markets across countries,
    particularly for white-collar and service work, combining international comparisons with uncommonly broad
    access to linked register data: deepest in Sweden, reaching Denmark, Portugal and Germany, and expanding.
    Based at Örebro University and the Ratio Institute, we pair peer-reviewed research with open, citable public
    goods (the <a href="/monitor/">AIEL Monitor</a> and the <a href="/daioe/">DAIOE</a> exposure measure), so
    evidence on AI and work reaches policymakers, journalists and the public, not only specialists.</p>
</div></section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">The lab</p><h2 class="sec">Who we are.</h2>
  <div class="prose" style="margin-top:14px">{labdesc}</div>
</section></div></div>

<div class="rule" id="support"><div class="wrap"><section>
  <p class="kicker">Support · as of {h(sup.get("asof", ""))}</p>
  <h2 class="sec">Who funds the work.</h2>
  <p class="secintro">Hosts, grants and data partners are three different things, and we keep them apart.
    An independence claim is only worth as much as the disclosure it follows.</p>
  <div class="two" style="grid-template-columns:repeat(auto-fit,minmax(240px,1fr));margin-top:20px">{supgroups}</div>
  <div class="depth" style="margin-top:26px"><p class="dk">Independence</p>
    <p class="secintro" style="margin:0">{h(sup.get("statement", ""))}</p></div>
</section></div></div>

<div class="rule" id="data-partners"><div class="wrap"><section>
  <p class="kicker">Data partners</p><h2 class="sec">Who shares data with us.</h2>
  <p class="secintro">Several organisations give the lab access to data they collect themselves. None of them
    fund the lab, none of them see our results before publication, and listing them implies no endorsement.
    Where we publish figures from their data we say so on the figure, state what we did to it, and keep the
    underlying records private.</p>
  <div class="prose" style="margin-top:12px"><ul class="tight">{partners}</ul></div>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Book</p>
  <h2 class="sec">{booktitle}.</h2>
  <p class="secintro">{h(bk['author'])} · {h(bk['year'])} · {h(bk['publisher'])}. {h(bk['note'])}{booklink}</p>
</section></div></div>

<div class="rule" id="contact"><div class="wrap"><section>
  <p class="kicker">Contact &amp; visit</p><h2 class="sec">Get in touch.</h2>
  <div class="two" style="grid-template-columns:1fr 1fr;margin-top:18px">
    <div class="prose">
      <p>{h(c['invite'])}</p>
      <p>{clinks}</p>
    </div>
    <div class="card">
      <p style="margin:0 0 8px"><span class="lbl">E-mail</span> <a class="email" data-u="{h(eu)}" data-d="{h(ed)}" data-reveal="keep" href="#contact">{h(eobf)}</a></p>
      <p style="margin:0 0 8px"><span class="lbl">Phone</span> {h(c['phone'])}</p>
      <p style="margin:0"><span class="lbl">Post</span> {h(c['address'])}</p>
    </div>
  </div>
</section></div></div>"""
    # Plain "&" here, not "&amp;". shell() runs the title through h(), so a pre-escaped
    # ampersand was escaped twice and the browser tab read "About &amp; contact".
    return shell(f"About & contact · {SITE['brand']['name']}", SITE["brand"]["description"], "/about/", body)

def brief(lang="en"):
    """Monthly one-page 'AIEL Monitor Brief' (English + Swedish): the month's argument in three
    moves, a question, the chart that answers it, and what the answer cannot show, on a theme that
    rotates through the spine month by month. Same data as the site; print-to-PDF ready.

    The snapshot cards, the vacancy pulse and the lab-news block were removed on 12 Aug 2026
    (see the rebuild note below): the Monitor landing page already carries them, so a brief that
    restated them was three quarters not about its own theme. Confirmed for the September issue
    by ML on 2 Sep 2026. Do not reintroduce them without a decision on record."""
    from datetime import date
    import os as _os
    today = date.today()
    _ov = _os.environ.get("BRIEF_MONTH_OVERRIDE")     # "YYYY-MM" to draft a specific issue (monthly Action)
    if _ov:
        _y, _m = _ov.split("-"); today = date(int(_y), int(_m), 1)
    else:
        # A held issue is not published on its calendar month (brief_calendar.yaml `hold`).
        _held = (load("brief_calendar.yaml").get("hold") or {}).get(f"{today.year}-{today.month:02d}")
        if _held:
            _y, _m = _held["show"].split("-"); today = date(int(_y), int(_m), 1)
    sv = lang == "sv"
    def L(en, se): return se if sv else en
    def svn(x): return str(x).replace(".", ",") if sv else str(x)
    MO = {"en": ["January", "February", "March", "April", "May", "June", "July", "August",
                 "September", "October", "November", "December"],
          "sv": ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti",
                 "september", "oktober", "november", "december"]}
    mname = MO[lang][today.month - 1]; issue = f"{today.year}-{today.month:02d}"
    sub = SITE.get("brief_subscribe", "")

    cc = CROSS; dm = DEMAND; smd = {r["code"]: r["adoption"] for r in SWEAD["sizes"]}
    # Sector cut beside the size cut, read from the generated file for the same reason:
    # a typed figure went stale through two freezes once already.
    secd = {r["code"]: r["adoption"] for r in SWESEC["sectors"]}
    # The September finding, computed rather than asserted. The month used to claim that size
    # matters more than sector, which the same table refutes; the honest and more interesting
    # story is what has happened to the spread since 2021. Rows without a 2021 value (the
    # "other services" group) are excluded from the change arithmetic, not silently treated
    # as zero.
    _sec = [r for r in SWESEC["sectors"] if r["code"] != "TotSNI"]
    _sec_prev = [r for r in _sec if r.get("prev")]
    _hi = max(_sec, key=lambda r: r["adoption"])
    _lo = min(_sec, key=lambda r: r["adoption"])
    _gap_now = _hi["adoption"] - _lo["adoption"]
    _gap_then = _hi["prev"] - _lo["prev"]
    _gap_x = _gap_now / _gap_then
    _ratio_now, _ratio_then = _hi["adoption"] / _lo["adoption"], _hi["prev"] / _lo["prev"]
    _fastest = max(_sec_prev, key=lambda r: r["adoption"] / r["prev"])
    _fast_x = _fastest["adoption"] / _fastest["prev"]
    _hi_x = _hi["adoption"] / _hi["prev"]
    def _nm(r):
        return (r["name_sv"] if sv else r["name_en"]).lower()

    # The coda: our own advertisement series on the same industry rows. Only the groups with
    # enough AI advertisements to estimate are named; five of nine are not, and a chart with
    # nine bars where five are noise would be worse than no chart. Prose, and only the contrast
    # the counts support.
    _dm = {r["code"]: r for r in DEMSEC["sectors"] if r["estimable"]}
    _d_hi = max(_dm.values(), key=lambda r: r["demand"])
    _mfg, _svc = _dm.get("10-33"), _dm.get("69-75, 77-82, 95.1")
    _swap = _mfg["demand"] / _svc["demand"] if _mfg and _svc else None
    _ad = {r["code"]: r["adoption"] for r in SWESEC["sectors"]}
    tr = TREND["trend"]            # our own Swedish series: the floor-to-ceiling range
    n_ctry = cc["meta"]["n_countries"]; dver = cc["meta"]["daioe_version"]
    se_share = next(r["share"] for r in cc["countries"] if r["is_se"])
    # NOT an EU average: the set is 36 EU-LFS countries, seven of them outside the EU.
    ctry_mean = cc["meta"]["mean_share"]
    CAL = load("brief_calendar.yaml")["months"]            # confirmed 12-month theme calendar
    cm = CAL.get(today.month, {"theme": "exposure", "title_en": "AI exposure across Europe",
                               "title_sv": "AI-exponering i Europa"})
    theme = cm["theme"]                                    # which built chart+takeaway to show
    titles = {theme: (cm["title_sv"] if sv else cm["title_en"])}   # displayed monthly theme
    # EU first, Sweden in depth: the house order, and Magnus's steer for this theme. Every
    # figure below is picked from the data rather than typed, and the EU ordering is read
    # separately because it is not identical to the Swedish one.
    b_rows = BARRIERS["rows"]
    b_eu_top = max(b_rows, key=lambda r: r["eu"])
    b_eu_low = min(b_rows, key=lambda r: r["eu"])
    b_cost = next(r for r in b_rows if r["name"].lower().startswith("cost"))
    b_se_top = max(b_rows, key=lambda r: r["share"])
    # Levels moved out of this prose on 12 Aug 2026 and into the chart alone. The share is of ALL
    # enterprises, while since 2023 only firms that considered AI and declined are asked, so a
    # level lifted out of the sentence ("7.8% of firms lack AI skills") is wrong in a way the
    # sentence could not prevent. The RANKING survives both that break and the country
    # comparison, because every reason shares a denominator, so the ranking is what the prose
    # asserts and the chart carries the numbers.
    b_eu_rank = sorted(b_rows, key=lambda r: -r["eu"])
    b_se_rank = sorted(b_rows, key=lambda r: -r["share"])
    b_cost_rank = b_eu_rank.index(b_cost) + 1
    b_n = len(b_rows)
    # "Sweden has the same ordering" was in this paragraph for months and is not true: the two
    # rankings agree at the top, at the bottom and on cost, but the three data and legal reasons
    # in between swap around. Now that the sentence asserts a ranking and nothing else, that
    # matters, so the claim is checked. If a vintage changes the pattern the build stops here
    # and the sentence gets rewritten, rather than quietly asserting something false.
    _agree = [i for i, (a, b) in enumerate(zip(b_eu_rank, b_se_rank)) if a["name"] == b["name"]]
    _mid = {r["name"] for r in b_eu_rank[1:4]} == {r["name"] for r in b_se_rank[1:4]}
    if _agree != [0, 4, 5, 6, 7] or not _mid:
        raise SystemExit(
            "brief: the EU and Swedish barrier rankings no longer agree at the top, the bottom "
            "and on cost with only the three middle reasons swapping.\n"
            f"  EU: {[r['name'] for r in b_eu_rank]}\n"
            f"  SE: {[r['name'] for r in b_se_rank]}\n"
            "  Rewrite the sentence in takeaways['barriers']; do not relax this check.")
    # October's numbers, read from trend.yaml so they cannot drift from the chart beside them.
    _tt = TREND["trend"]
    _ti = len(_tt["years"]) - 1
    _tlast = _tt["years"][_ti]
    _wfl, _wbd = _tt["floor_values"][_ti], _tt["band_values"][_ti]
    _wratio = _wbd / _wfl if _wfl else 0.0
    _i16 = _tt["years"].index(2016)
    _r16 = _tt["band_values"][_i16] / _tt["floor_values"][_i16]
    _i25 = _tt["years"].index(2025)
    _r25 = _tt["band_values"][_i25] / _tt["floor_values"][_i25]
    _b24, _b25 = _tt["band_values"][_tt["years"].index(2024)], _tt["band_values"][_i25]
    _wce = _tt["values"][_ti] + CEIL_BAND_SHARE * _wbd          # the published ceiling
    _wce_ratio = _wbd / _wce if _wce else 0.0
    # Widest measure, every advertisement that mentions AI at all (ML, 29 Sep 2026): the
    # bare-only share plus the share naming a specific AI term; the two groups do not overlap.
    _wtn = _tt["values"][_ti]
    _all = _wtn + _wbd
    _all25 = _tt["values"][_i25] + _tt["band_values"][_i25]
    _bdr = CEIL_BAND_SHARE * _wbd          # bare mentions hand-read as genuine AI roles (in the ceiling)
    _bdg = _wbd - _bdr                     # the grey layer
    _sm_ads = SAMEM["current"]["ads"]
    _sm_ads_sv = f"{_sm_ads:,}".replace(",", "\u00a0")
    _sm_rise_all = int(round((SAMEM["current"]["all"] / SAMEM["previous"]["all"] - 1) * 100, -1))
    _sm_talk_prev = SAMEM["previous"]["talk"]
    _ni = SAMEM["nonict"]            # share of AI demand outside ICT occupations (SSYK 25)
    # The part-year span follows the archive (v1.7, 8 Oct 2026: 2026-Q3 made it January to
    # September; it was typed "January to June"). The same-months file and the trend's part-year
    # point must cover the same months, and the words the text uses must still be true.
    _sm_mo_en, _sm_mo_sv = MO["en"][SAMEM["months"] - 1], MO["sv"][SAMEM["months"] - 1]
    _tcov = TREND["meta"].get("part_coverage", "")
    if SAMEM["year"] != _tlast or (_tcov and not _tcov.endswith(_sm_mo_en)):
        raise SystemExit(f"brief: washing_samemonths.yaml covers {SAMEM['year']} to month {SAMEM['months']}, "
                         f"but the trend's part-year point is {_tlast} ({_tcov}). Rerun "
                         f"refresh_washing_samemonths.py and refresh_trend.py on the same bulk.")
    _talk_x = SAMEM["current"]["talk"] / SAMEM["previous"]["talk"]
    # "nearly doubled" at x1.6-1.9 (Jan-Jun 2026: x1.82), "doubled" at x1.9-2.2 (Jan-Sep: x2.05).
    _dbl_en, _dbl_sv = (("nearly doubled", "nästan fördubblats") if _talk_x < 1.9
                        else ("doubled", "fördubblats"))
    if not (1.6 <= _talk_x < 2.2) or not (_bdg > _wce):
        raise SystemExit(f"brief: '{_dbl_en}' needs AI talk x1.6-2.2 (it is x{_talk_x:.2f}) and "
                         f"'larger than AI demand' needs talk {_bdg:.2f} > ceiling {_wce:.2f}. Reword "
                         f"takeaways['washing'] (EN and SV).")
    # International comparison (ML, 29 Sep 2026: only where Sweden is in the same source, and say
    # how it is measured). 30 Sep 2026, checked against the AI Index 2026 appendix (written by
    # Lightcast) and the Lightcast KB: a posting is an AI job if its text includes one of 300+ AI
    # skills (the generic "Artificial Intelligence" among them), found by a context-aware model with
    # a confidence threshold. No series of ours is its equivalent; see methods benchmark_logic.
    _lc = {r["name"]: r["share"] for r in DEMAND["countries"]}
    _lc_yr = DEMAND["meta"]["year"]
    _lc_i = _tt["years"].index(_lc_yr) if _lc_yr in _tt["years"] else _i25
    _our_lc = _tt["values"][_lc_i] + _tt["band_values"][_lc_i]
    # Same year as Lightcast, and shown as a sum, so a reader can see why "all mentions" (2.4%)
    # exceeds the ceiling (1.2%): the ceiling keeps only the hand-read share of bare mentions.
    # ML, 29 Sep 2026, read 2.21% (bare, 2026) against 2.4% (all mentions, 2025) as a clash.
    _lc_wt, _lc_bd = _tt["values"][_lc_i], _tt["band_values"][_lc_i]
    _lc_ce = _lc_wt + CEIL_BAND_SHARE * _lc_bd
    # Whether the published series already drops recruitment-only mentions (term list v1.6+).
    _v16 = tuple(int(x) for x in DEF_VERSION.lstrip("v").split(".")) >= (1, 6)
    _v16_en = (". In the latest version of our classification such mentions are no longer "
               "counted at all") if _v16 else ""
    _v16_sv = (". I den senaste versionen av vår klassificering räknas sådana omnämnanden inte "
               "längre alls") if _v16 else ""
    _lcs_se, _lcs_us, _lcs_de, _lcs_our, _lcs_wt, _lcs_bd, _lcs_ce = (svn(f"{v:.1f}") for v in
        (_lc["Sweden"], _lc["United States"], _lc["Germany"], _our_lc, _lc_wt, _lc_bd, _lc_ce))
    _lc_fl = _tt["floor_values"][_lc_i]
    _half = round(100 * (1 - CEIL_BAND_SHARE) * _lc_bd / _our_lc)     # share of all mentions that are bare "other"
    # Reads the ladder left to right, one number per step, each a point on the same bar.
    # ML, 29 Sep 2026: drop Lightcast, and make the light-blue/orange split concrete with an
    # example of each. Light blue: the EU-AI-regulation adviser (gold, tier adjacent, a bare "AI"
    # ad). Orange: self-description and recruitment use (measured, data/v16_scan/band_recruit.csv).
    washing_read = L(
        f"So far in {_tlast}, {_all:.1f}% of Swedish job advertisements mention AI in some way, but "
        f"only {_wfl:.1f}% ask for a named AI skill in the job itself, our floor. Our ceiling, "
        f"{_wce:.1f}%, adds AI terms elsewhere in the advertisement and the light-blue slice: bare "
        f"mentions of \u201cAI\u201d that turn out, when read by hand, to be genuine AI roles, about "
        f"one in eight. An example is a specialist advising on EU AI regulation, whose advertisement "
        f"says \u201cAI\u201d but names no technique. The orange slice is the rest, such as an employer "
        f"describing itself as AI-driven. Together the light-blue and orange slices are the "
        f"advertisements that only mention AI, {_wbd:.1f}%, which is the orange line in the chart below.",
        f"Hittills i år nämner {svn(f'{_all:.1f}')} procent av de svenska jobbannonserna AI på något "
        f"sätt, men bara {svn(f'{_wfl:.1f}')} procent efterfrågar en namngiven AI-kompetens i själva "
        f"tjänsten, vårt golv. Vårt tak, {svn(f'{_wce:.1f}')} procent, lägger till AI-termer på andra "
        f"ställen i annonsen och den ljusblå delen: annonser med bara ordet AI som vid manuell läsning "
        f"visar sig gälla en verklig AI-tjänst, ungefär var åttonde. Ett exempel är en specialist som "
        f"ger råd om EU:s AI-regler, vars annons säger \u201dAI\u201d men inte nämner någon teknik. Den "
        f"orange delen är resten, till exempel en arbetsgivare som beskriver sig som AI-driven. "
        f"Tillsammans är den ljusblå och den orange delen de annonser som bara nämner AI, "
        f"{svn(f'{_wbd:.1f}')} procent, vilket är den orange linjen i diagrammet nedan.")

    # November (job quality), read from the two generated files behind the Monitor's views.
    _jq = JOBQ["meta"]
    _nai_sv = f"{_jq['n_ai_last']:,}".replace(",", "\u00a0")   # Swedish thousands separator
    _wc = {c["code"]: c["all"] for c in WORKCOND["conditions"]}
    _wcg = {c["code"]: c for c in WORKCOND["conditions"]}
    _wcm = WORKCOND["meta"]
    def _n(x): return svn(f"{x:.0f}")
    # Rewritten 2 Nov 2026 after a fresh-eyes critique and a novelty check: the work environment
    # leads (new to the Brief); the contract terms are told as a sequel to October's spread of AI
    # demand, with composition taken out by occupation. Every guard below protects one sentence.
    _js = JOBQ["series"]
    if any("ft_within" not in r for r in _js):
        raise SystemExit("brief: job_quality.yaml has no occupation decomposition. Run ai-monitor "
                         "scripts/decompose_job_quality.py, then scripts/refresh_job_quality.py.")
    _j0, _j1 = _js[0], _js[-1]
    _pre = [r for r in _js if r["year"] <= 2022]; _post = [r for r in _js if r["year"] >= 2023]
    _po = [r["pm_other"] for r in _js]
    _ftw = [abs(r["ft_within"]) for r in _post]
    _wo, _mo = _wcg["OlustAEO"]["women"], _wcg["OlustAEO"]["men"]
    if not (_wc["PsykAnst"]["hi"] > _wc["PsykAnst"]["lo"] and _wc["OlustAEO"]["hi"] > _wc["OlustAEO"]["lo"]
            and _wc["KanSEAKopplaBort"]["hi"] > _wc["KanSEAKopplaBort"]["lo"]):
        raise SystemExit("brief: 'more demanding, more say' no longer holds in working_conditions.yaml. "
                         "Rewrite takeaways['jobquality'].")
    if not ((_wo["hi"] - _wo["lo"]) > 1.5 * (_mo["hi"] - _mo["lo"]) > 0):
        raise SystemExit("brief: the influence gap is no longer 'far larger among women'. Reword.")
    if not (_j1["pm_ai"] < _j0["pm_ai"] - 3 and max(_po) - min(_po) < 6):
        raise SystemExit("brief: AI-ad permanent share no longer fell while other ads stayed level. Reword.")
    if not all(r["pm_within"] >= -0.5 for r in _js):
        raise SystemExit("brief: AI-skill ads are no longer 'as often or more often permanent' than ads "
                         "in the same occupation in every year. Reword takeaways['jobquality'].")
    if not (all(r["ft_within"] > 0 for r in _pre) and all(r["ft_within"] < 0 for r in _post)):
        raise SystemExit("brief: the full-time within-occupation gap no longer turns in 2023. Reword.")

    if not (_j0["pm_pred"] - _j1["pm_pred"] >= 0.8 * (_j0["pm_ai"] - _j1["pm_ai"])):
        raise SystemExit("brief: occupation alone no longer explains 'almost all' of the fall in the "
                         "AI-ad permanent share. Reword takeaways['jobquality'].")
    _ko = _wc["KanSEAKopplaBort"]

    # ── December: the year in review (30 Nov 2026). Every figure from data/year_review.yaml,
    # written by scripts/refresh_year_review.py. Each guard protects one sentence: if a new
    # vintage breaks the pattern, the build stops and the sentence is rewritten.
    _ym = YR["meta"]; _yp = YR["population"]; _yf = YR["firms"]["series"]; _ya = YR["ads"]["series"]
    _ga, _gy, _gw = (_yp[k]["series"] for k in ("genai_all", "genai_young", "genai_work"))
    _go = YR["groups"]["office"]
    _os_ = {r["year"]: r for r in _go["series"]}
    _y0, _y1 = _ym["years"][0], _ym["years"][-1]
    _yprev = _ym["years"][-2]
    # Office group rule-based since 4 Dec 2026 (refresh_year_review.py). Its story: clearly below
    # all jobs up to the year before last, then more than doubled, now almost level.
    _base = _yprev - 1
    _flat = [_os_[y]["floor_pct"] for y in _os_ if y <= _base]
    _oy0 = min(_os_)
    _ox = _os_[_y1]["floor_pct"] / _os_[_base]["floor_pct"]
    if not (_os_[_base]["floor_pct"] < _os_[_yprev]["floor_pct"] < _os_[_y1]["floor_pct"]
            and 2.75 <= _ox < 3.25):
        raise SystemExit(f"brief: office share is {_ox:.2f}x its {_base} level, not 'tripled'. "
                         "Reword the lede and takeaways['review'].")
    if not any(r.get("break") for r in _yf):
        raise SystemExit("brief: the firm series no longer crosses SCB's SNI 2025 break; drop the asterisk note.")
    def _p(v, dec=0): return svn(f"{v:.{dec}f}")
    _cov = _ym["part_coverage_sv"] if sv else _ym["part_coverage_en"]
    # The December headline and lede (30 Nov 2026 rebuild). Each phrase below is derived from
    # the data and guarded, so a new vintage that breaks a phrase stops the build.
    _aj = {r["year"]: r for r in YR["ads"]["all_occupations"]}
    _pre = [y for y in _os_ if y <= _base]
    if not all(_os_[y]["floor_pct"] < 0.6 * _aj[y]["floor_pct"] for y in _pre):
        raise SystemExit("brief: office jobs no longer 'clearly below' all jobs before the rise. "
                         "Reword the December lede.")
    if not abs(_aj[_y1]["floor_pct"] - _os_[_y1]["floor_pct"]) <= 0.02:
        raise SystemExit("brief: office jobs are no longer 'level' with all jobs. Reword the lede, "
                         "takeaway and heading.")
    if not 45 <= _ga[-1]["pct"] < 60:
        raise SystemExit("brief: genAI use is no longer about half; reword 'Half of Sweden' headline.")
    _tens = {3: ("three", "tre"), 4: ("four", "fyra"), 5: ("five", "fem"), 6: ("six", "sex")}
    _wt = round(_gw[-1]["pct"] / 10)
    if abs(_gw[-1]["pct"] - 10 * _wt) > 3 or _wt not in _tens:
        raise SystemExit("brief: use at work no longer rounds to 'N in ten'. Reword the lede.")
    _w_en, _w_sv = _tens[_wt]
    if not 1.7 <= _ga[-1]["pct"] / _ga[0]["pct"] < 2:
        raise SystemExit("brief: genAI use no longer 'nearly doubled in two years'. Reword takeaways['review'].")
    # ML, 4 Dec 2026: lead with the highest demand figure (the October ceiling, same months as
    # the washing brief) and its rise, then the long run on the strict floor, each series named.
    # Never one figure for two series (reference_monitor_two_measures).
    if SAMEM["year"] != _y1:
        raise SystemExit("brief: washing_samemonths.yaml is not for the review year; refresh it.")
    _ceil_now = SAMEM["current"]["ceiling"]
    _ceil_rise = int(round((_ceil_now / SAMEM["previous"]["ceiling"] - 1) * 100, -1))
    _tyrs, _tfl = TREND["trend"]["years"], TREND["trend"]["floor_values"]
    if _tyrs[-1] != _y1:
        raise SystemExit("brief: trend.yaml does not end in the review year; refresh it.")
    _fl_x10 = _tfl[-1] / _tfl[_tyrs.index(_y1 - 10)]
    if not 9.5 <= _fl_x10 < 10.5:
        raise SystemExit(f"brief: strict floor is {_fl_x10:.1f}x its level ten years ago, not tenfold. "
                         "Reword setups['review'].")
    # A theme may carry its own headline, which then replaces the series title, and its setup
    # moves up into the standfirst as the lede (December 2026: the finding, not the slot name).
    headlines = {
        "review": L("AI at more and more workplaces, and more and more often on hiring wish lists.",  # ML 4 Dec 2026
                    "AI på allt fler arbetsplatser och allt oftare på önskelistan vid nyrekrytering"),  # Lydia, 4 Dec 2026; "sällan" out (ML)
    }
    _one_in = int(round(100 / _ya[-1]["pct"] / 10) * 10)

    takeaways = {
        "review": L(
            f"In {_go['name_en']}, the share of advertisements whose role asks for a named AI skill was "
            f"between {_p(min(_flat), 2)}% and {_p(max(_flat), 2)}% in {_oy0}–{_base}, clearly below the "
            f"level for all jobs. Since {_base} it has tripled, from "
            f"{_p(_os_[_base]['floor_pct'], 2)}% to {_p(_os_[_y1]['floor_pct'], 2)}%, level with all "
            f"jobs at {_p(_aj[_y1]['floor_pct'], 2)}%.",
            # Swedish wording by Lydia Löthman, 4 Dec 2026.
            f"I de kvalificerade kontorsyrkena låg andelen jobbannonser med explicita krav på AI-kompetens "
            f"mellan {_p(min(_flat), 2)} och {_p(max(_flat), 2)} procent {_oy0}–{_base}, klart under nivån "
            f"för samtliga yrken. Sedan {_base} har andelen tredubblats, från "
            f"{_p(_os_[_base]['floor_pct'], 2)} till {_p(_os_[_y1]['floor_pct'], 2)} procent, och ligger nu "
            f"i nivå med genomsnittet för samtliga yrken på {_p(_aj[_y1]['floor_pct'], 2)} procent."),
        "jobquality": L(
            f"The most AI-exposed third of occupations looks like what work-environment research calls "
            f"active jobs: more demanding and more autonomous. In the most exposed occupations, on average "
            f"{_n(_wc['PsykAnst']['hi'])}% of workers find the work mentally strenuous, against "
            f"{_n(_wc['PsykAnst']['lo'])}% in the least exposed. In the most exposed occupations "
            f"{_n(_ko['hi'])}% cannot switch off from work after hours, against {_n(_ko['lo'])}% in the least "
            f"exposed. At the same time, {_n(_wc['OlustAEO']['hi'])}% of employees in the most exposed "
            f"occupations can influence how their work is done, against {_n(_wc['OlustAEO']['lo'])}% in the "
            f"least exposed. The difference in influence is far larger among women, {_n(_wo['hi'])}% against "
            f"{_n(_wo['lo'])}%, than among men, {_n(_mo['hi'])}% against {_n(_mo['lo'])}%. Last month we "
            f"showed demand for AI skills spreading from ICT into ordinary occupations. That shows in the "
            f"terms too. In {_j0['year']}, {_n(_j0['pm_ai'])}% of AI-skill advertisements offered a permanent "
            f"contract, in {_j1['year']} only {_n(_j1['pm_ai'])}%, while other advertisements stayed between "
            f"{_n(min(_po))}% and {_n(max(_po))}% throughout. It looks like worse terms for AI jobs, but almost "
            f"all of the fall comes from AI-skill advertisements moving into occupations where fixed-term "
            f"contracts are more common. Compared with other advertisements in the same "
            f"occupation, AI-skill advertisements offer a permanent contract at least as often, in every "
            f"year. Full-time work is the exception. Up to 2022 it was slightly more common in AI-skill "
            f"advertisements than in others in the same occupation, but since 2023 it has "
            f"been {_n(min(_ftw))} to {_n(max(_ftw))} percentage points less common.",
            f"Den mest AI-exponerade tredjedelen av yrkena liknar det som arbetsmiljöforskningen kallar "
            f"aktiva arbeten: mer krävande och mer självständiga. Bland dem som arbetar i de mest exponerade "
            f"yrkena upplever i genomsnitt {_n(_wc['PsykAnst']['hi'])} procent arbetet som psykiskt "
            f"ansträngande, mot {_n(_wc['PsykAnst']['lo'])} procent i de minst exponerade. "
            f"I de mest exponerade yrkena kan {_n(_ko['hi'])} procent inte koppla bort jobbet efter "
            f"arbetstid, mot {_n(_ko['lo'])} procent i de minst exponerade. Samtidigt kan "
            f"{_n(_wc['OlustAEO']['hi'])} procent av de anställda i de mest exponerade yrkena påverka hur "
            f"arbetet utförs, mot {_n(_wc['OlustAEO']['lo'])} procent i de minst exponerade. Skillnaden i "
            f"inflytande är mycket större bland kvinnor, {_n(_wo['hi'])} mot {_n(_wo['lo'])} procent, än "
            f"bland män, {_n(_mo['hi'])} mot {_n(_mo['lo'])} procent. Förra månaden visade vi att "
            f"efterfrågan på AI-kompetens har spridit sig från it-yrkena ut i vanliga yrken. Det syns också "
            f"i villkoren. {_j0['year']} erbjöd {_n(_j0['pm_ai'])} procent av AI-annonserna en "
            f"tillsvidareanställning, {_j1['year']} bara {_n(_j1['pm_ai'])} procent, medan övriga annonser "
            f"hela tiden låg mellan {_n(min(_po))} och {_n(max(_po))} procent. Det ser ut som att AI-jobben "
            f"har fått sämre villkor, men nedgången beror nästan helt på att AI-annonserna nu finns i yrken "
            f"där tidsbegränsade anställningar är vanligare. Jämfört med andra annonser i samma yrke "
            f"erbjuder AI-annonserna tillsvidareanställning minst lika ofta, varje år. Heltid är undantaget. "
            f"Fram till 2022 var heltid något vanligare i AI-annonserna än i andra annonser i samma yrke, "
            f"men sedan 2023 är det {_n(min(_ftw))}–{_n(max(_ftw))} procentenheter ovanligare."),
        "exposure": L(
            f"{se_share:.0f}% of Swedish jobs are in the most AI-exposed occupations (the top 25% of occupations by "
            f"DAIOE generative-AI exposure), among the highest of {n_ctry} countries; the mean across "
            f"them is {ctry_mean:.0f}%. The placing depends on where the line is drawn: 3rd at this quarter cut, 4th "
            f"at a 20% cut, a 30% cut or a third. Exposure marks where AI overlaps with the work, not "
            f"displacement.",
            f"{se_share:.0f}% av de svenska jobben finns i de mest AI-exponerade yrkena (den mest exponerade "
            f"fjärdedelen, topp 25% efter DAIOE generativ AI-exponering), bland de högsta av {n_ctry} länder; "
            f"snittet över dem är {ctry_mean:.0f}%. Placeringen beror på var gränsen dras: 3:a vid fjärdedelsgränsen, 4:a "
            f"vid en gräns på 20 procent, 30 procent eller en tredjedel. Exponering visar var AI överlappar med "
            f"arbetet, inte förträngning."),
        "demand": L(
            "Demand continued to rise in 2025 in the countries the AI Index tracks (Sweden 2.8%). The Swedish "
            "live job-ad measure is the pulse shown above.",
            "Efterfrågan fortsatte att öka 2025 i de länder som AI Index följer (Sverige 2,8%). Den "
            "svenska livemätningen av jobbannonser är pulsen ovan."),
        "washing": L(
            # 29 Sep 2026: the numbers moved into the ladder and the paragraph that reads it
            # (washing_read); this line only says what the trend chart shows.
            # Stacked design, 29 Sep 2026. The text reads the chart and spells out how the 2.2%
            # "only mentions AI" splits between the ceiling and the grey AI talk; the legend carries
            # the definitions, so the text does not repeat them.
            # 29 Sep 2026, after three reviews: same months, not part-year against full year; the
            # denominator stated; "larger than AI demand", not a colour. Numbers from SAMEM.
            f"From January to {_sm_mo_en} {_tlast}, {_all:.1f}% of the {_sm_ads:,} advertisements on "
            f"Platsbanken mentioned AI in some way ({_all25:.1f}% over the whole of 2025), a share about "
            f"{_sm_rise_all} per cent higher than in the same months of 2025. We count {_wce:.1f}% as AI "
            f"demand: the floor, {_wfl:.1f}%, and a further {_wce - _wfl:.1f}% up to the ceiling. "
            f"Strictly, we measure AI demand as a range, currently between {_wfl:.1f}% and "
            f"{_wce:.1f}%. In all, {_wbd:.1f}% only mention AI. Read by hand, about one in eight of them "
            f"concern genuine AI roles; those {_bdr:.1f} percentage points are counted in the ceiling, "
            f"and the remaining {_bdg:.1f}% is the AI talk in grey. It has {_dbl_en} since the "
            f"same months of 2025, from {_sm_talk_prev:.1f}%, and is now larger than AI demand. AI "
            f"demand is also spreading beyond ICT jobs: {_ni['ceiling_now']:.0f}% of it is in other "
            f"occupations, against {_ni['ceiling_first']:.0f}% in {_ni['first_year']}, while the floor "
            f"has stayed near {_ni['floor_now']:.0f}%.",
            # Lydia Löthman, 30 Sep 2026: rewritten for clarity, in two steps (demand, then
            # AI talk). "redan" added so the 0,3 is read as part of the 0,9, not on top of it.
            f"Från januari till {_sm_mo_sv} {_tlast} nämnde {svn(f'{_all:.1f}')} procent av de "
            f"{_sm_ads_sv} annonserna på Platsbanken AI på något sätt, jämfört med "
            f"{svn(f'{_all25:.1f}')} procent under hela 2025. Det är en ökning med ungefär "
            f"{_sm_rise_all} procent jämfört med samma månader 2025. Av annonserna innehåller "
            f"{svn(f'{_wfl:.1f}')} procent en tydligt angiven AI-kompetens och utgör därför vårt golv "
            f"för AI-efterfrågan. Ytterligare {svn(f'{_wce - _wfl:.1f}')} procentenheter innehåller "
            f"andra indikationer på AI-efterfrågan och ingår i vårt övre mått. Vi uppskattar därför "
            f"den efterfrågade AI-kompetensen till mellan {svn(f'{_wfl:.1f}')} och "
            f"{svn(f'{_wce:.1f}')} procent av alla annonser. Samtidigt nämner "
            f"{svn(f'{_wbd:.1f}')} procent av annonserna AI utan att ange en specifik AI-kompetens. "
            f"Manuell granskning visar att ungefär var åttonde av dessa ändå avser en faktisk "
            f"AI-tjänst. Dessa, cirka {svn(f'{_bdr:.1f}')} procentenheter, ingår redan i det övre "
            f"måttet. Resterande cirka "
            f"{svn(f'{_bdg:.1f}')} procentenheter klassificerar vi som \u201dAI-prat\u201d. Denna "
            f"andel har {_dbl_sv} från {svn(f'{_sm_talk_prev:.1f}')} procent under samma "
            f"månader 2025 och är nu större än den uppskattade AI-efterfrågan. AI-efterfrågan har "
            f"samtidigt spridits utanför IT-yrkena: {_ni['ceiling_now']:.0f} procent finns nu i andra "
            f"yrken, jämfört med {_ni['ceiling_first']:.0f} procent {_ni['first_year']}, medan "
            f"motsvarande andel för golvet har legat kvar kring {_ni['floor_now']:.0f} procent."),
        "adoption": L(
            f"Adoption climbs steeply with firm size: {smd['10-49']}% among small firms (10–49 employees) "
            f"against {smd['250-']}% among large ones (250+) in {SWEAD['meta']['year']}, and every size class from ten employees up has risen since {SWEAD['meta']['prev_year']}. "
            f"The industries that adopted least are growing "
            f"fastest in proportional terms and falling further behind all the same: "
            f"{_nm(_fastest)} multiplied its adoption by {_fast_x:.1f} since "
            f"{SWESEC['meta']['prev_year']}, against {_hi_x:.1f} for {_nm(_hi)}, and yet the distance "
            f"between highest and lowest industry widened from {_gap_then} to {_gap_now} percentage "
            f"points.",
            f"Användningen ökar markant med företagsstorlek: {smd['10-49']}% bland småföretagen (10–49 anställda) "
            f"mot {smd['250-']}% bland de stora (250+) {SWEAD['meta']['year']}, och varje storleksklass från tio anställda och uppåt har ökat sedan {SWEAD['meta']['prev_year']}. "
            f"De branscher som använde minst AI växer snabbast "
            f"relativt sett och halkar ändå efter: {_nm(_fastest)} har {svn(round(_fast_x,1))}-faldigat "
            f"sin användning sedan {SWESEC['meta']['prev_year']}, mot {svn(round(_hi_x,1))} för "
            f"{_nm(_hi)}, och ändå "
            f"har avståndet mellan högsta och lägsta bransch vuxit från {_gap_then} till {_gap_now} "
            f"procentenheter."),
        "barriers": L(
            f"Across the EU the obstacle enterprises name most often is people, not money: a lack of "
            f"relevant expertise ranks first of {b_n}, cost only {b_cost_rank}th, and \u201cAI is simply not "
            f"useful to us\u201d last. Sweden puts the same reason first and the same one last, with cost in "
            f"the same place; only the data and legal reasons in between swap around. Read the ranking "
            f"rather than the levels, "
            f"because the levels are shares of all enterprises while since 2023 the question is put only to "
            f"firms that considered AI and decided against it, which Eurostat flags as a break; the chart "
            f"carries them for anyone who wants them. These are therefore the obstacles of firms that engaged "
            f"with the question; the larger group never entered it, and the interesting puzzle is "
            f"why most never consider AI at all.",
            f"I EU är hindret företagen oftast nämner kompetens, inte pengar: brist på relevant kompetens "
            f"rankas först av {b_n}, kostnad först på {b_cost_rank}:e plats, och \u201dAI är inte användbart "
            f"för oss\u201d sist. Sverige sätter samma skäl först och samma sist, med kostnad på samma plats; "
            f"bara data- och juridikskälen däremellan byter inbördes ordning. Läs rangordningen snarare "
            f"än nivåerna: nivåerna "
            f"är andelar av samtliga företag samtidigt som frågan sedan 2023 bara ställs till företag som "
            f"övervägt AI och valt bort det, vilket Eurostat flaggar som ett brott. Diagrammet bär nivåerna "
            f"för den som vill ha dem. Det är alltså hindren hos de företag som tagit sig an frågan; den "
            f"större gruppen kom aldrig in i den, och det intressanta pusslet är varför de flesta "
            f"aldrig överväger AI."),
        # Chosen from the data by squeeze_reading(), never typed (v1.7, Magnus 8 Oct 2026:
        # employment-weighted occupations; the old pooled "widening" did not hold up).
        "outcomes": {
            "widens": L(
            f"In the most AI-exposed occupations, entry-level openings are a smaller share of vacancies than in the "
            f"least-exposed, a gap widening from {squeeze_gap_pp(ELS['meta']['gap_first'])}pp in {ELS['meta']['first_year']} "
            f"to {squeeze_gap_pp(ELS['meta']['gap_last'])}pp in {ELS['meta']['last_year']}, with occupations weighted by "
            f"employment. Descriptive: entry-level hiring is also more cyclical, and "
            f"the tightening cycle hit these occupations hardest, so this cannot separate AI from the cycle.",
            f"I de mest AI-exponerade yrkena utgör instegsjobb en mindre andel av annonserna än i de minst exponerade, "
            f"ett gap som vuxit från {svn(squeeze_gap_pp(ELS['meta']['gap_first']))} procentenheter {ELS['meta']['first_year']} "
            f"till {svn(squeeze_gap_pp(ELS['meta']['gap_last']))} procentenheter {ELS['meta']['last_year']}, med yrkena "
            f"viktade efter antal sysselsatta. Beskrivande: instegsjobb är också mer konjunkturkänsliga, "
            f"och räntehöjningarna slog hårdast mot just dessa yrken, så AI går inte att skilja från konjunkturen här."),
            "level": L(
            f"The most AI-exposed occupations advertise somewhat fewer entry-level openings: in "
            f"{ELS['meta']['last_year']}, {ELS['series'][-1]['high']:.1f}% of their openings asked for no prior "
            f"experience, against {ELS['series'][-1]['low']:.1f}% in the least exposed, a gap of "
            f"{squeeze_gap_pp(ELS['meta']['gap_last'])} percentage points with occupations weighted by employment. "
            f"The gap has not widened: it was {squeeze_gap_pp(ELS['meta']['gap_first'])} points in "
            f"{ELS['meta']['first_year']}. Descriptive: less-exposed work also skews lower-skill, and entry-level "
            f"hiring is more cyclical.",
            f"De mest AI-exponerade yrkena annonserar något färre instegsjobb: {ELS['meta']['last_year']} krävde "
            f"{svn(round(ELS['series'][-1]['high'], 1))} procent av deras annonser ingen tidigare erfarenhet, mot "
            f"{svn(round(ELS['series'][-1]['low'], 1))} procent i de minst exponerade, ett gap på "
            f"{svn(squeeze_gap_pp(ELS['meta']['gap_last']))} procentenheter med yrkena viktade efter antal sysselsatta. "
            f"Gapet har inte vuxit: det var {svn(squeeze_gap_pp(ELS['meta']['gap_first']))} procentenheter "
            f"{ELS['meta']['first_year']}. Beskrivande: mindre exponerat arbete är oftare mindre kvalificerat, och "
            f"instegsjobb är mer konjunkturkänsliga."),
            "mixed": L(
            f"With occupations weighted by employment, entry-level openings are about as common in the most AI-exposed "
            f"occupations as in the least exposed: the gap is {squeeze_gap_pp(ELS['meta']['gap_first'])}pp in "
            f"{ELS['meta']['first_year']} and {squeeze_gap_pp(ELS['meta']['gap_last'])}pp in {ELS['meta']['last_year']}. "
            f"Descriptive.",
            f"Med yrkena viktade efter antal sysselsatta är instegsjobb ungefär lika vanliga i de mest som i de minst "
            f"AI-exponerade yrkena: gapet är {svn(squeeze_gap_pp(ELS['meta']['gap_first']))} procentenheter "
            f"{ELS['meta']['first_year']} och {svn(squeeze_gap_pp(ELS['meta']['gap_last']))} procentenheter "
            f"{ELS['meta']['last_year']}. Beskrivande."),
        }[squeeze_reading(ELS['meta'], ELS['series'])],
    }
    srcs = {
        "review": L(f"SCB, ICT use among the population (LE0108T82, T83) and ICT usage in enterprises (NV0116); "
                    f"{_ym['ads_source']}, {min(_aj)}–{_y1}, {_y1} covers {_cov}",
                    f"SCB, Befolkningens it-användning (LE0108T82, T83) och IT-användning i företag (NV0116); "
                    f"JobTech / Platsbanken jobbannonser (Arbetsförmedlingen), CC0, fryst termlista "
                    f"{_ym['ads_definition']}, unika annonser, {min(_aj)}–{_y1}, {_y1} avser {_cov}"),
        "jobquality": L(f"SCB, Arbetsmiljöundersökningen {_wcm['wc_year']}, by occupation (SSYK 2-digit) × DAIOE "
                        f"{_wcm['daioe_variant']} {_wcm['daioe_version']}, least- vs most-exposed third (about "
                        f"{round(max(c['n_occ'] for c in WORKCOND['conditions']) / 3)} occupation groups each), "
                        f"unweighted mean over groups; {_jq['source']}, "
                        f"{_jq['first_year']}–{_jq['last_year']}, {_jq['n_ai_last']:,} AI-skill advertisements in "
                        f"{_jq['last_year']}",
                        f"SCB, Arbetsmiljöundersökningen {_wcm['wc_year']}, per yrke (SSYK 2-siffer) × DAIOE "
                        f"generativ AI-komposit (g2gen) {_wcm['daioe_version']}, minst mot mest exponerade tredjedel "
                        f"(omkring {round(max(c['n_occ'] for c in WORKCOND['conditions']) / 3)} yrkesgrupper vardera), "
                        f"ovägt medel över grupperna; JobTech / Platsbanken jobbannonser (Arbetsförmedlingen), "
                        f"CC0, fryst termlista {_jq['definition']}, unika annonser, {_jq['first_year']}–{_jq['last_year']}, "
                        f"{_nai_sv} AI-annonser {_jq['last_year']}"),
        "exposure": L(f"DAIOE generative-AI composite (g2gen) {dver} × Eurostat EU-LFS {cc['meta']['weight_year']}",
                      f"DAIOE generativ AI-komposit (g2gen) {dver} × Eurostat AKU {cc['meta']['weight_year']}"),
        "demand": f"{dm['meta']['source']}, {dm['meta']['year']}",
        "adoption": L(f"{SWEAD['meta']['source']}, {SWEAD['meta']['year']}",
                      f"SCB, IT-användning i företag (NV0116), {SWEAD['meta']['year']}"),
        "washing": L(f"JobTech / Platsbanken job advertisements, {DEF_LABEL} · distinct advertisements",
                     f"JobTech / Platsbanken jobbannonser, termlista {DEF_VERSION} · unika annonser"),
        "barriers": L(f"{BARRIERS['meta']['source']}, {BARRIERS['meta']['year']}",
                      f"Eurostat, isoc_eb_ain2, {BARRIERS['meta']['year']}"),
        "outcomes": L(f"{ELS['meta']['source']} × DAIOE {ELS['meta']['daioe_variant']} {ELS['meta']['daioe_version']}",
                      f"{ELS['meta']['source']} × DAIOE generativ AI-komposit (g2gen) {ELS['meta']['daioe_version']}"),
    }

    # Where a chart needs one sentence of reading instruction, it goes on the source line
    # rather than into the argument, which is a one-page budget.
    srcnotes = {
        "review": L(
            " * From 2026 SCB codes firms by new industry codes (SNI 2025); firms with ten or more "
            "employees remain comparable. Hollow points are part years (January to September). Professional office jobs are "
            + YR["groups"]["office"]["rule_en"] + ".",
            " * Från 2026 kodar SCB företagen med nya branschkoder (SNI 2025); företag med tio anställda "
            "eller fler går fortfarande att jämföra. Ofyllda punkter avser del av år (januari–september). Kvalificerade kontorsyrken är "
            + YR["groups"]["office"]["rule_sv"] + "."),
        "adoption": L(
            " * No 2021 figure is published for these rows.",
            " * Inget värde för 2021 publiceras för dessa rader."),
        "washing": L(f" {_tlast} covers January to {_sm_mo_en}. The share of genuine AI roles among advertisements "
                     "that only say \u201cAI\u201d (about one in eight) rests on 203 advertisements read by hand.",
                     " Andelen verkliga AI-tjänster (var åttonde) bygger på 203 handlästa annonser."),
    }

    # ── the month's argument ──────────────────────────────────────────────────────────────
    # REBUILT 12 Aug 2026, on Magnus's reading of the August issue. The brief used to open
    # with the four spine numbers and a Sweden-in-international-context paragraph, both of
    # which the Monitor landing page already carries, then give the month's actual theme one
    # paragraph, then close with lab news. Three quarters of it was therefore either the
    # Monitor restated or not about the theme at all. A brief that restates the thing it links
    # to has no reason to exist, so this is now only the month's argument, in three moves:
    # the question, the chart that answers it, and what the answer cannot show. No spine
    # cards, no pulse, no news.
    #
    # `setups` poses the question and `limits` states the honest boundary; `takeaways` above
    # already held the finding. Every figure is read from the data files, never typed in: the
    # demand lede carried v1.1 numbers for two freezes because it was typed, which is the
    # defect this pattern exists to prevent.
    import statistics as _stats
    # Eurostat's Sweden figure, same wave as the EU average and the barrier question it is set
    # against. Not SWEAD's total: SCB can be a wave ahead (2026 vs 2025 from Nov 2026).
    total_se = next(r["adoption"] for r in ADOPT["countries"] if r["is_se"]); eu_adopt = ADOPT["meta"]["eu_avg"]
    dem_med = _stats.median(r["share"] for r in dm["countries"])
    se_dem = next(r["share"] for r in dm["countries"] if r.get("is_se"))
    # The METR task-horizon tile, read from the generated file rather than restated. Matched on
    # the source name at the head of the footnote, the same way the facts loop below matches it.
    metr_h = next((f["num"] for f in CAPABILITY["facts"]
                   if f["foot"].split("·")[0].strip().lower().startswith("metr")), "12–17 h")
    # The tile says "12–17 h" because a tile has no room for a word; prose does.
    metr_en = metr_h.replace(" h", " hours"); metr_sv = metr_h.replace(" h", " timmar")
    epoch_x = CAPABILITY["meta"]["epoch_multiple"]
    # Multiple-response, and asked of ALL enterprises, so the shares cannot be divided between
    # non-adopters. What they DO bound is the share of non-adopters naming any obstacle at all:
    # even if no firm named two, the sum over reasons is the ceiling.
    b_sum = sum(r["share"] for r in BARRIERS["rows"])
    nonad = 100 - total_se
    b_ceiling = b_sum / nonad * 100

    setups = {
        "review": L(
            f"More than half of Swedes aged 16 to 74 have now tried generative AI, and {_w_en} in ten "
            f"employees use it at work. Employers ask for AI skills more and more often: up to "
            f"{_p(_ceil_now, 1)}% of job ads in January–{_sm_mo_en} {_y1}, {_ceil_rise}% more than in the "
            f"same months of {_yprev}. On the strictest measure the share has grown tenfold in ten years. AI "
            f"is a specific skill, not a general one like teamwork, so its share may never be as large.",
            # Swedish wording by Lydia Löthman, 4 Dec 2026.
            f"Mer än hälften av svenskarna mellan 16 och 74 år har nu provat generativ AI och {_w_sv} av "
            f"tio sysselsatta använder teknologin i arbetet. Arbetsgivarna efterfrågar också AI-kompetens "
            f"allt oftare: upp till {_p(_ceil_now, 1)} procent av jobbannonserna under januari–{_sm_mo_sv} "
            f"{_y1}, {_ceil_rise} procent fler än samma månader {_yprev}. Med det striktaste måttet har "
            f"andelen tiodubblats på tio år. AI är en specifik kompetens, inte en allmän som "
            f"samarbetsförmåga, så andelen blir kanske aldrig lika stor."),  # office finding: under the chart only (ML 4 Dec)
        "jobquality": L(
            "Most of the debate on AI and work is about the number of jobs, less about what the jobs "
            "are like. We look at what the jobs are like, both as employees describe them and as "
            "employers offer them in advertisements.",
            "Debatten om AI och arbete handlar mest om antalet jobb, mindre om hur jobben är. Vi tittar "
            "på hur jobben är, både som de anställda beskriver dem och som arbetsgivarna erbjuder dem i "
            "annonser."),
        "exposure": L(
            "Which jobs sit closest to what today's AI can already do? Exposure measures the overlap "
            "between an occupation's tasks and the capabilities of generative AI, occupation by "
            "occupation, then weights it by how many people actually hold those jobs in each country. "
            "It is a map of where AI meets the work.",
            "Vilka jobb ligger närmast det som dagens AI redan klarar? Exponering mäter överlappet "
            "mellan ett yrkes uppgifter och generativ AI:s förmågor, yrke för yrke, och viktas sedan "
            "med hur många som faktiskt har de jobben i varje land. Det är en karta över var AI möter "
            "arbetet."),
        "demand": L(
            "Exposure is what AI could touch. Demand is what employers actually ask for, written down "
            "in their own advertisements, and it is the one series here that moves month by month.",
            "Exponering är vad AI skulle kunna beröra. Efterfrågan är vad arbetsgivarna faktiskt ber "
            "om, skrivet i deras egna annonser, och det är den enda serien här som rör sig månad för "
            "månad."),
        "washing": L(
            # Rewritten 29 Sep 2026 on Yifan's review: the "certainly" fragment and the doubled
            # "increasingly" went, and the premise is stated as an assumption, plainly.
            # ML, 29 Sep 2026: "rests on" claimed more than we know about policy; the debate
            # carries a general expectation, and that is what the sentence now says.
            f"Much of the debate on reskilling carries a general expectation that employers will "
            f"need more and more AI skills. Employers do mention AI more and more, but mentioning AI "
            f"is not the same as asking for an AI skill, and the two have come apart.",
            f"I debatten om omställning finns ofta en allmän förväntan att arbetsgivarna kommer att "
            f"behöva allt mer AI-kompetens. Även om arbetsgivarna nämner AI allt oftare är det inte "
            f"samma sak som att efterfråga AI-kompetens, och de två har börjat glida isär."),
        "adoption": L(
            "Which firms have actually started using AI, and which have not? Adoption is measured by "
            f"a survey of firms. Every industry uses far more AI than it did in {SWESEC['meta']['prev_year']}, "
            f"so the interesting question is no longer who has started but whether the ones that "
            f"started late are catching up.",
            "Vilka företag har faktiskt börjat använda AI, och vilka har inte? Användningen mäts "
            f"genom en enkät till företagen. Varje bransch använder betydligt mer AI än {SWESEC['meta']['prev_year']}, "
            f"så den intressanta frågan är inte längre vilka som har börjat utan om de som började "
            f"sent hinner i kapp."),
        "barriers": L(
            f"Capability is no longer the obvious constraint. Frontier AI agents now finish tasks "
            f"of up to {metr_en} of human-expert work about half the time, and that length has been "
            f"doubling roughly every four months. Experiments on assigned tasks find real gains: "
            f"15% more customer-support issues resolved per hour in one firm (Brynjolfsson, Li and "
            f"Raymond, 2025); 40% less time and 18% higher quality on professional writing (Noy and "
            f"Zhang, 2023); 12% more consulting tasks, 25% faster, but 19% less accurately on a task "
            f"chosen outside the frontier (Dell'Acqua et al., 2026). Those are narrow "
            f"tasks, set by a researcher and marked against a known standard. Reorganising complex "
            f"work inside a going concern is a different problem, and the evidence that AI pays at "
            f"the level of the firm is much thinner. Yet in {ADOPT['meta']['year']} only "
            f"{eu_adopt:.0f}% of EU enterprises used AI, {total_se}% in Sweden. So why does a "
            f"technology that performs this well on assigned tasks see so little use? Eurostat put "
            f"the question to firms across the EU.",
            f"Förmågan är inte längre den självklara begränsningen. Dagens AI-agenter klarar "
            f"uppgifter på upp till {metr_sv} mänskligt expertarbete ungefär hälften av gångerna, "
            f"och den längden har ungefär fördubblats var fjärde månad. Experiment på tilldelade "
            f"uppgifter visar verkliga vinster: 15% fler kundärenden lösta per timme i ett företag "
            f"(Brynjolfsson, Li och Raymond, 2025); 40% kortare tid och 18% högre kvalitet på "
            f"professionellt skrivande (Noy och Zhang, 2023); 12% fler konsultuppgifter, 25% "
            f"snabbare, men 19% mindre träffsäkert på en uppgift vald utanför det AI behärskar "
            f"(Dell'Acqua m.fl., 2026). Det är avgränsade uppgifter, satta av en forskare "
            f"och bedömda mot en känd måttstock. Att organisera om komplext arbete i en pågående "
            f"verksamhet är ett annat problem, och underlaget för att AI lönar sig på företagsnivå "
            f"är betydligt tunnare. Ändå använde bara {svn(round(eu_adopt))}% av EU:s företag AI "
            f"{ADOPT['meta']['year']}, {total_se}% i Sverige. Varför används då en teknik som "
            f"presterar så här bra på tilldelade uppgifter fortfarande så lite? Eurostat ställde "
            f"frågan till företag i hela EU."),
        "outcomes": L(
            "If AI were already reshaping work, it should show up in what happens to jobs and pay. So "
            "far the clearest signal is not in wages but in who gets hired.",
            "Om AI redan formade om arbetet borde det synas i vad som händer med jobb och löner. "
            "Hittills är den tydligaste signalen inte lönerna utan vem som blir anställd."),
    }
    extras = {
        "adoption": L(
            f"Using AI and hiring for it are "
            f"different decisions, and the same industries do not make both. In our own "
            f"advertisement data, manufacturing asks for a named AI skill {_swap:.0f} times as "
            f"often as the other service industries, {_mfg['demand']}% of its advertisements "
            f"against {_svc['demand']}%, even though SCB records the service firms as the heavier "
            f"users, {_ad['69-75, 77-82, 95.1']}% against {_ad['10-33']}%. One possible explanation: "
            f"manufacturing more often builds its own AI tools and must hire for them, while "
            f"service firms use tools that already exist.",
            f"Att använda AI och att anställa för "
            f"det är olika beslut, och det är inte samma branscher som fattar båda. I våra egna "
            f"annonsdata efterfrågar tillverkningsindustrin en namngiven AI-kompetens {svn(round(_swap))} "
            f"gånger så ofta som de övriga tjänsteföretagen, {svn(_mfg['demand'])}% av annonserna "
            f"mot {svn(_svc['demand'])}%, trots att SCB registrerar tjänsteföretagen som de "
            f"flitigare användarna, {_ad['69-75, 77-82, 95.1']}% mot {_ad['10-33']}%. En möjlig "
            f"förklaring är att tillverkningsindustrin oftare bygger egna AI-verktyg och därför "
            f"behöver rekrytera, medan tjänsteföretagen använder redan framtagna verktyg."),
        "barriers": L(
            "Eurostat surveys the business economy, so the public sector is absent from the chart, "
            "and in Sweden that is a large omission. Our report for the Expert Group on Public "
            "Economics found about a quarter of central government authorities and municipalities "
            "using AI against more than sixty per cent of the regions, with AI concentrated in "
            "administrative support rather than core services. The obstacle named there is "
            "competence again, with a detail the business survey cannot give: the gap is among "
            "leaders as much as among employees. Source: a self-selected Akavia member panel of "
            "1,729 public-sector professionals, May 2024, our own processing.",
            "Eurostat undersöker näringslivet, så offentlig sektor saknas i diagrammet, och i "
            "Sverige är det en stor lucka. Vår ESO-rapport fann att omkring en fjärdedel av de "
            "statliga myndigheterna och kommunerna använder AI, mot över sextio procent av "
            "regionerna, och att AI framför allt används i administrativt stöd snarare än i "
            "kärnverksamheten. Hindret som nämns är kompetens även där, med en precisering som "
            "företagsundersökningen inte kan ge: bristen finns hos ledningen lika mycket som hos "
            "medarbetarna. Källa: Akavias självselekterade medlemspanel med 1 729 "
            "offentliganställda, maj 2024, egen bearbetning."),
    }
    # Section headings carry the month's argument rather than naming the slot they sit in.
    # A reader who skims three headings should come away with the finding, not with
    # "question / data / caveat", which is true of every issue and therefore says nothing.
    # Keyed by theme, like setups, takeaways and limits, so the twelve-month calendar cannot
    # drift from them; a theme without an entry falls back to the old generic labels.
    heads = {
        "review": (L("The year in four numbers", "Året i fyra siffror"),
                   L("Professional office jobs caught up", "Kvalificerade kontorsyrken kom ikapp"),
                   L("What to watch in 2027", "Det här följer vi 2027")),
        "jobquality": (L("Are AI-exposed jobs good jobs?", "Är AI-exponerade jobb bra jobb?"),
                       L("More demanding, more say, ordinary terms",
                         "Mer krävande, mer inflytande, vanliga villkor"),
                       L("Occupations, not AI", "Yrkena, inte AI")),
        "barriers": (L("Why so few firms use AI", "Varför så få företag använder AI"),
                     L("Skills, not money", "Kompetens, inte pengar"),
                     L("The ranking travels, the levels do not",
                       "Rangordningen bär, inte nivåerna")),
        "exposure": (L("Which jobs sit closest to AI", "Vilka jobb ligger närmast AI"),
                     L("Sweden is among the most exposed", "Sverige är bland de mest exponerade"),
                     L("Exposure is not displacement", "Exponering är inte förträngning")),
        "demand": (L("What employers actually ask for", "Vad arbetsgivarna faktiskt ber om"),
                   L("Demand is rising and still small",
                     "Efterfrågan stiger och är fortfarande liten"),
                   L("The advertised margin, not demand itself",
                     "Den annonserade marginalen, inte efterfrågan")),
        # Kicker states the finding rather than asking a question (Yifan, 29 Sep 2026, after the
        # BBC/EBU exemplar): the headline carries the result.
        "washing": (L("Employers mention AI far more often than they ask for AI skills",
                      "Arbetsgivarna nämner AI betydligt oftare än de efterfrågar AI-kompetens"),
                    L("Talk grows faster than skill", "AI-pratet växer snabbare än kompetenskraven"),
                    L("A mention is not a job", "Att nämna AI är inte att anställa för AI")),
        "adoption": (L("Are the laggards catching up?", "Hinner eftersläntrarna i kapp?"),
                     L("Catching up, and falling behind", "Hinner i kapp, och halkar efter"),
                     L("Use is not intensity", "Användning är inte omfattning")),
        "outcomes": (L("Where AI would show up first", "Där AI skulle synas först"),
                     L("The signal is in hiring, not pay",
                       "Signalen finns i anställandet, inte lönerna"),
                     L("Descriptive, not causal", "Beskrivande, inte kausalt")),
    }
    h_q, h_find, h_lim = heads.get(theme, (L("The question", "Frågan"),
                                           L("What the data show", "Vad data visar"),
                                           L("What it does not show", "Vad det inte visar")))
    limits = {
        "review": L(
            f"The office group is small "
            f"({_os_[_y1]['floor_n']} advertisements requiring AI in {_y1}). In 2027 we will follow whether office demand keeps "
            f"rising and spreads to more occupations.",
            # Swedish wording by Lydia Löthman, 4 Dec 2026.
            f"Ökningen inom de kvalificerade kontorsyrkena vilar på få annonser ({_os_[_y1]['floor_n']} under "
            f"januari–september {_y1}) och bör tolkas med försiktighet. Under 2027 följer vi om sådana "
            f"kompetenskrav blir allt vanligare inom dessa yrken och om vi ser en liknande utveckling "
            f"inom andra yrkesgrupper."),
        "jobquality": L(
            "Both comparisons are descriptive. The exposed occupations are also more qualified, so much "
            "of the gap in working conditions reflects the kind of work rather than AI, and the 2024 "
            "survey's new method rules out comparison with earlier years. Comparing within occupations "
            "removes differences between occupations but not differences between employers, and advertisements show "
            "the terms offered, not the jobs themselves.",
            "Båda jämförelserna är beskrivande. De exponerade yrkena är också mer kvalificerade, så "
            "mycket av skillnaden i arbetsmiljö speglar vilken sorts arbete det är snarare än AI, och "
            "undersökningen 2024 gjordes med en ny metod som inte går att jämföra med tidigare år. "
            "Jämförelsen inom yrket tar bort skillnader mellan yrken men inte skillnader mellan arbetsgivare, och "
            "annonserna visar villkoren som erbjuds, inte jobben i sig."),
        "exposure": L(
            "Exposure says nothing about whether AI substitutes for a worker or assists one, and the "
            "country ranking shifts with where the cut is drawn.",
            "Exponering säger ingenting om huruvida AI ersätter eller hjälper den som arbetar, och "
            "ländernas ordning ändras med var gränsen dras."),
        "demand": L(
            "This is the advertised margin of demand, not demand itself: not all hiring is advertised, "
            "and a rising line says employers ask for AI skills more often than they did, not that AI "
            "created or removed a job.",
            "Detta är den annonserade delen av efterfrågan, inte efterfrågan i sig: allt anställande "
            "annonseras inte, och en stigande linje betyder att arbetsgivarna oftare efterfrågar "
            "AI-kompetens, inte att AI skapat eller tagit bort ett jobb."),
        "washing": L(
            # Softened 28 Sep 2026 (ML): the advertised measures bound demand from below, and
            # the bare mentions may carry an implicit expectation of AI use.
            # Yifan, 29 Sep 2026: "not hypocrisy" answered a charge nobody made, and "should"
            # instructed the reader. Now descriptive throughout.
            # ML, 29 Sep 2026 (points D and E). A bare mention says SOMETHING, just not what;
            # and some bare mentions are about the hiring itself. Measured before writing it:
            # recruitment-only bare mentions were 1.8% of the band in 2025, 2.6% in 2026-Q1 and
            # 4.8% in 2026-Q2 ("Vi använder AI som stöd i rekryteringsprocessen", Hubert.ai,
            # Tengai), data/v16_scan/band_recruit.csv. From term list v1.6 they are not counted.
            # Yifan, 30 Sep 2026: the old opening ("says something ... though not exactly what")
            # was vague. His points 1-2 applied; point 3 (drop the closing caveat) not, per ML.
            "An advertisement that only mentions AI may do so for various reasons. The employer may be signalling that it is at the forefront, describing "
            "itself, expecting staff to use AI without naming it as a skill, or looking for "
            "applicants who are curious about AI. A small but growing share mention AI only to "
            "describe the hiring itself, such as an AI tool that conducts the first interview. Others "
            "ask applicants not to use AI when applying" + _v16_en + ". Advertisements rarely "
            "list everything a job requires, so even the ceiling captures only the demand that is "
            "written down. How much of the bare mentions reflects "
            "a real need is hard to judge from the advertisements alone.",
            "En annons som bara nämner AI kan göra det av olika skäl. "
            "Arbetsgivaren kan vilja signalera att den ligger i framkant, beskriva sig själv, räkna "
            "med att de anställda använder AI utan att skriva det som ett krav, eller söka personer "
            "som är nyfikna på AI. En liten men växande andel nämner AI bara för att beskriva själva "
            "rekryteringen, till exempel ett AI-verktyg som håller den första intervjun. Andra "
            "ber de sökande att inte använda AI i ansökan" + _v16_sv + ". Annonser räknar dessutom "
            "sällan upp allt ett jobb kräver, så även taket fångar bara uttalad efterfrågan. Hur mycket av de allmänna AI-omnämnandena som "
            "speglar ett verkligt behov är svårt att avgöra med annonserna ensamma."),
        "adoption": L(
            # Shortened on Yifan's review of the September brief: the original ran to five
            # sentences of caveat, three of which were about how to read a gap. This says the
            # two things a reader must not get wrong and stops.
            "These numbers are what firms report in a survey: whether they use AI at all, not "
            "how much they use it. The "
            "job-advertisement data measure something else again: whether firms want to hire for "
            "specific AI skills. The two should be compared with care.",
            "Talen är vad företagen uppger i en enkät: om de använder AI över huvud taget, inte "
            "hur mycket. Annonsdata mäter något "
            "annat: om företagen vill anställa för specifika AI-kompetenser. De två bör jämföras med "
            "försiktighet."),
        "barriers": L(
            f"Read this as how widespread each obstacle is, not as a division of non-adopters "
            f"between causes. Eurostat allows several answers, so the shares do not sum to a total "
            f"and cannot be rebased onto the {nonad:.0f}% of Swedish firms not using AI. The levels "
            f"are not comparable across years, and for Sweden not across the 2023 break. Nor is any "
            f"of this cut by firm size, where the variation sits: in Sweden {smd['10-49']}% of firms "
            f"with 10 to 49 employees use AI against {smd['250-']}% of those with 250 or more. An "
            f"obstacle named is also not a benefit forgone: the survey records what firms say "
            f"stopped them, not whether adopting would have paid.",
            f"Läs detta som hur utbrett varje hinder är, inte som en uppdelning av dem som avstår "
            f"efter orsak. Eurostat tillåter flera svar, så andelarna summerar inte till en helhet "
            f"och kan inte räknas om till de {svn(round(nonad))}% av de svenska företagen som inte "
            f"använder AI. Nivåerna är inte jämförbara mellan år, och för Sverige inte heller över "
            f"brottet 2023. Ingenting är dessutom uppdelat efter företagsstorlek, där variationen "
            f"finns: i Sverige använder {smd['10-49']}% av företagen med 10 till 49 anställda AI mot "
            f"{smd['250-']}% av dem med 250 eller fler. Ett nämnt hinder är inte heller en utebliven "
            f"vinst: undersökningen registrerar vad företagen uppger stoppade dem, inte om det hade "
            f"lönat sig att införa AI."),
        "outcomes": L(
            "The pattern is descriptive, not causal. Entry-level hiring is also more cyclical, and the tightening "
            "cycle hit these occupations hardest, so this cannot separate AI from the cycle.",
            "Mönstret är beskrivande, inte kausalt. Instegsjobb är dessutom mer konjunkturkänsliga, och "
            "räntehöjningarna slog hårdast mot just dessa yrken, så AI går inte att skilja från "
            "konjunkturen här."),
    }

    if theme == "exposure":
        th_chart = barplot(nordic(cc["countries"]), ctry_mean, 10 * (int(max(r["share"] for r in cc["countries"]) // 10) + 1),
                           cc["meta"]["weight_year"], "share", ".0f",
                           mean_label=f'{cc["meta"]["n_countries"]}-country')
    elif theme == "demand":
        th_chart = barplot(dm["countries"], 0, int(max(r["share"] for r in dm["countries"])) + 1, 0, "share", ".1f")
    elif theme == "barriers":
        # The SV edition must not carry English bar labels (the one-pager shipped with the same
        # class of bug); rows with a name_sv swap it in, others fall back to the English name.
        rows_b = ([{**r, "name": r.get("name_sv", r["name"])} for r in BARRIERS["rows"]]
                  if sv else BARRIERS["rows"])
        # Sweden against the EU on the same rows, because the finding now leads with the EU.
        # lang follows the sheet, so a shortened Swedish label is marked "m.m." and not "etc.".
        # The same omission put English bar labels on the Swedish sheet once already; see
        # build_onepager.py::barrier_bars.
        th_chart = barplot(rows_b, 0,
                           int(max(max(r["share"], r["eu"]) for r in BARRIERS["rows"])) + 1, 0,
                           "share", ".1f", what="reasons", cmp_key="eu",
                           series_label=L("Sweden","Sverige"), cmp_label="EU",
                           lang="sv" if sv else "en")
    elif theme == "washing":
        # The ladder explains the numbers; the paragraph under it reads the ladder; the trend
        # chart then shows the gap widening. The takeaway paragraph below says only that.
        # ONE figure with a legend beneath (ML, 29 Sep 2026). washing_ladder() and washing_read
        # are kept in the code but no longer shown.
        th_chart = (washing_stack_svg(TREND["trend"], "sv" if sv else "en")
                    + washing_legend("sv" if sv else "en"))
    elif theme == "adoption":
        # Two charts, not one. The month is about both cuts, and the sector cut is the one that
        # carries the finding: the spread across industries is wider than the spread across size
        # classes, on the same SCB survey and the same year. Sector rows carry name_en/name_sv,
        # so the Swedish sheet swaps the label the same way the barriers branch does; English
        # bar labels on a Swedish sheet have shipped once already.
        _secmax = 10 * (max(r["adoption"] for r in SWESEC["sectors"]) // 10 + 1)
        rows_s = [{**r, "name": (r["name_sv"] if sv else r["name_en"])} for r in SWESEC["sectors"]]
        # The size rows had the same defect and nobody had caught it: the Swedish brief was
        # rendering "250+ employees" and "Headline: 10+" on a Swedish sheet. name_sv added to
        # swe_adoption.yaml on 31 Aug 2026; swap it in here the same way.
        # Lydia's SV proofread, 3 Sep 2026: four bars carry no pp change and the sheet did not
        # say why. SCB publishes no 2021 value for the three micro classes or for the 10+ total
        # (verified against the API, 3 Sep), so the gap is the source's, not ours. Mark those
        # rows and explain the mark on the source line.
        rows_z = [{**r, "name": ((r.get("name_sv") or r["name"]) if sv else r["name"])
                                + ("" if r.get("prev") is not None else "*")}
                  for r in SWEAD["sizes"]]
        th_chart = (
            barplot(rows_z, ADOPT["meta"]["eu_avg"],
                    10 * (max(r["adoption"] for r in SWEAD["sizes"]) // 10 + 1), 0,
                    "adoption", ".0f", what="firm-size classes", lang="sv" if sv else "en")
            + f'<p class="secintro" style="margin:18px 0 6px">'
              + (L("The same survey splits adoption by industry for the same year.", "Samma undersökning delar upp användningen per bransch för samma år.")
                 if SWESEC["meta"]["year"] == SWEAD["meta"]["year"] else
                 L(f"The same survey splits adoption by industry; the industry cut is still {SWESEC['meta']['year']}, because SCB's {SWEAD['meta']['year']} wave uses new industry codes (SNI 2025).",
                   f"Samma undersökning delar upp användningen per bransch; branschuppdelningen gäller fortfarande {SWESEC['meta']['year']}, eftersom SCB:s våg {SWEAD['meta']['year']} använder nya branschkoder (SNI 2025)."))
              + '</p>'
            + barplot(rows_s, 0, _secmax, 0, "adoption", ".0f", what="industries",
                      cmp_key="prev", series_label=str(SWESEC["meta"]["year"]),
                      cmp_label=str(SWESEC["meta"]["prev_year"]), lang="sv" if sv else "en"))
    elif theme == "review":
        th_chart = review_svg(YR, lang="sv" if sv else "en")
    elif theme == "jobquality":
        # Two charts, people first, then the terms in the advertisements (ML, 1 Nov 2026: the
        # November draft carried the entry-level chart under a job-quality title).
        _lg = "sv" if sv else "en"
        th_chart = (
            # Only the three items the text discusses: the technology-attitude gap repeats
            # Arbetsmiljöverket's education gradient and meaningfulness barely differs (2 Nov 2026).
            dumbbell_svg([c for c in WORKCOND["conditions"]
                          if c["code"] in ("PsykAnst", "OlustAEO", "KanSEAKopplaBort")],
                         "all", active=True, lang=_lg)
            + f'<div class="dblegend"><span><i class="lo"></i>{L("least-exposed third of occupations", "minst exponerade tredjedelen av yrkena")}</span>'
              f'<span><i class="hi"></i>{L("most-exposed third", "mest exponerade tredjedelen")}</span></div>'
            + f'<p class="secintro" style="margin:8px 0 4px">'
              f'{L("AI-skill ads minus other ads in the same occupation, percentage points.", "AI-annonser minus andra annonser i samma yrke, procentenheter.")}</p>'
            + jobquality_within_svg(JOBQ, lang=_lg))
    else:
        th_chart = squeeze_svg(ELS)
    th_title = titles[theme]

    en_cur = '' if sv else ' aria-current="page"'
    sv_cur = ' aria-current="page"' if sv else ''
    subscribe = f'<a class="btn ghost" href="{sub}">{L("Subscribe monthly","Prenumerera")}</a>' if sub else ""

    # One optional lab-news item per issue, keyed by "YYYY-MM". The brief's own reporting stays
    # the theme; this slot exists for lab news a reader of the brief should not miss (a dataset
    # release, an acceptance), and stays empty most months so it never becomes a changelog —
    # same discipline as data/news.yaml. Text reviewed by ML before an issue ships (the
    # 2026-09 item on 6 Sep 2026: two Swedish wording fixes, "för fem yrkesklassificeringar"
    # and the "Kom igång" sentence, are his).
    LABNEWS = {
        # December 2026, the year in review: the lab's and the cluster's year in one compact list.
        # Every item is already public in data/news.yaml, data/people.yaml or data/cluster.yaml
        # (ML, 30 Nov 2026: "give a sense of our activities in the lab and cluster"). Cluster
        # items carry full credit (cluster.yaml rule 1).
        "2026-12": {
            # ML 4 Dec 2026: a selection ("some examples"), with links to every paper and report;
            # June (conference) and August (Monitor launch) cut to keep the issue on one page.
            "h_en": "The lab and the cluster in 2026: some examples", "h_sv": "Labbet och klustret 2026: några exempel",
            "en": ('<ul class="bnews">'
                   '<li><b>March.</b> Working papers <a href="https://www.oru.se/globalassets/oru-sv/institutioner/hh/workingpapers/workingpapers2026/wp-2-2026.pdf">&ldquo;Same Storm, Different Boats&rdquo;</a> on generative AI and age in hiring (Lodefalk, Löthman, Koch and Engberg), with an <a href="https://www.dn.se/debatt/ja-ai-hotar-ungas-jobb-men-inte-som-vi-trott/">op-ed in DN</a>, and <a href="https://docs.iza.org/dp18515.pdf">&ldquo;Who Adopts AI?&rdquo;</a> (Pulito, Pytlikova, Schroeder and Lodefalk).</li>'
                   '<li><b>September.</b> <a href="https://doi.org/10.5281/zenodo.21873967">DAIOE</a> became an open, citable dataset; the 2025 vintage followed in October. Yifan Lyu joined the lab as a postdoctoral researcher.</li>'
                   '<li><b>October.</b> <a href="https://doi.org/10.1007/s44206-026-00285-z">&ldquo;Artificial Intelligence for Public Use&rdquo;</a> (Lodefalk, Engberg, Lidskog, Skargren and Tang) published open access in <i>Digital Society</i>.</li>'
                   # ML 4 Dec 2026: follow the authors' own summary (Rapport 2026:17, Sammanfattning; WP abstract 29 Sep).
                   '<li><b>In the cluster.</b> Nordström Skans and Sokolow Romin (Uppsala University) see no broad AI-driven structural change yet. The most AI-exposed firms have raised productivity faster since 2023, while new graduates from AI-exposed programmes have fared worse (Growth Analysis, <a href="https://www.tillvaxtanalys.se/publikationer/rapport/rapportserien/strukturomvandligenochai.129145.html">Rapport 2026:17</a>).</li>'
                   '</ul>'),
            "sv": ('<ul class="bnews">'
                   '<li><b>Mars.</b> Arbetsrapporterna <a href="https://www.oru.se/globalassets/oru-sv/institutioner/hh/workingpapers/workingpapers2026/wp-2-2026.pdf">&rdquo;Same Storm, Different Boats&rdquo;</a> om generativ AI och ålder vid anställning (Lodefalk, Löthman, Koch och Engberg), med en <a href="https://www.dn.se/debatt/ja-ai-hotar-ungas-jobb-men-inte-som-vi-trott/">debattartikel i DN</a>, och <a href="https://docs.iza.org/dp18515.pdf">&rdquo;Who Adopts AI?&rdquo;</a> (Pulito, Pytlikova, Schroeder och Lodefalk).</li>'
                   '<li><b>September.</b> <a href="https://doi.org/10.5281/zenodo.21873967">DAIOE</a> blev ett öppet, citerbart dataset; 2025 års version kom i oktober. Yifan Lyu började som postdoktor i labbet.</li>'
                   '<li><b>Oktober.</b> <a href="https://doi.org/10.1007/s44206-026-00285-z">&rdquo;Artificial Intelligence for Public Use&rdquo;</a> (Lodefalk, Engberg, Lidskog, Skargren och Tang) publicerades öppet i <i>Digital Society</i>.</li>'
                   '<li><b>I klustret.</b> Nordström Skans och Sokolow Romin (Uppsala universitet) ser ännu ingen bred AI-driven strukturomvandling. De mest AI-exponerade företagen har ökat produktiviteten snabbare sedan 2023, medan nyutexaminerade från AI-exponerade utbildningar har fått det sämre (Tillväxtanalys, <a href="https://www.tillvaxtanalys.se/publikationer/rapport/rapportserien/strukturomvandligenochai.129145.html">Rapport 2026:17</a>).</li>'
                   '</ul>'),
        },
        "2026-09": {
            "en": ('<strong>DAIOE is now an open, citable dataset.</strong> The lab&#39;s Dynamic AI '
                   'Occupational Exposure measure (occupation-year AI-exposure scores for 2010–2023 '
                   'with a 2024 refresh, on five occupational classifications including Swedish SSYK) '
                   'is published on <a href="https://doi.org/10.5281/zenodo.21873968">Zenodo with a '
                   'DOI</a> (10.5281/zenodo.21873968), together with all the code that builds the '
                   'measure and the full documentation on '
                   '<a href="https://github.com/Magnus-L/daioe-pipeline">GitHub</a>. Quick starts in '
                   'Python and Stata get a ranked list of occupations in a few lines. This is the '
                   'measure behind several of the Monitor&#39;s exposure indicators; anyone can now '
                   'use, check and cite the same numbers.'),
            "sv": ('<strong>DAIOE är nu ett öppet, citerbart dataset.</strong> Labbets mått Dynamic AI '
                   'Occupational Exposure (AI-exponering per yrke och år 2010–2023 med en '
                   '2024-uppdatering, för fem yrkesklassificeringar inklusive svenska SSYK) är '
                   'publicerat på <a href="https://doi.org/10.5281/zenodo.21873968">Zenodo med DOI</a> '
                   '(10.5281/zenodo.21873968), tillsammans med all kod som bygger måttet och hela '
                   'dokumentationen på <a href="https://github.com/Magnus-L/daioe-pipeline">GitHub</a>. '
                   'Kom igång: en kort intro (Python / Stata) ger snabbt en rankad yrkeslista. Det är '
                   'måttet bakom flera av monitorns exponeringsindikatorer; vem som helst kan nu '
                   'använda, granska och citera samma siffror.'),
        },
    }
    # The cluster, every issue (ML, 14 Oct 2026): the standing line in the footer says the lab
    # contributes to AISCAF and is funded through it; an issue may add one fully credited item.
    _cb = CLUSTER["brief"]
    _ci = _cb["issues"].get(issue, {})
    _clang = "sv" if sv else "en"
    # A run-in lead, not a section heading: a heading cost the two lines that pushed the
    # October issue onto a second page.
    cluster_sec = (f'<section class="bsec bsec--cluster">'
                   f'<p class="bp"><strong>{L("In the AISCAF cluster.","I AISCAF-klustret.")}</strong> '
                   f'{_ci[_clang]}</p></section>') if _ci else ""
    _news = LABNEWS.get(issue)
    _nh = (L(_news["h_en"], _news["h_sv"]) if _news and "h_en" in _news else L("From the lab","Från labbet"))
    _nb = _news["sv" if sv else "en"] if _news else ""
    news_sec = (f'<section class="bsec"><h2 class="bh2">{_nh}</h2>\n'
                + (f'    {_nb}' if _nb.startswith("<ul") else f'    <p class="bp">{_nb}</p>')
                + '</section>') if _news else ""

    # The series standfirst, unless the theme has its own headline and lede.
    _gsub = "" if theme in headlines else f'''<p class="bsub">{(L("A monthly snapshot of AI in the Swedish labour market from the AI-Econ Lab, from public data.", "En månatlig överblick över AI på den svenska arbetsmarknaden från AI-Econ Lab, från öppna data.") if theme in SWEDEN_ONLY_THEMES else L("A monthly snapshot of AI in the labour market from the AI-Econ Lab, covering international trends with Sweden in more depth, from public data.", "En månatlig överblick över AI på arbetsmarknaden från AI-Econ Lab, med internationella trender och Sverige på djupet, från öppna data."))}
        {L("This month","Denna månad")}: {h(th_title)}{"" if th_title.rstrip()[-1:] in "?!." else "."}</p>'''
    # December year-in-review only (ML, 4 Dec 2026): a small tree, upper right, absolutely
    # placed so it takes no width from the lede and cannot push the issue onto a second page.
    # The tree is built from the brief's own parts (ML asked for an improvement, 4 Dec): bars
    # widening downwards like a fir, rounded ends as in the charts, the brief's blue with one bar
    # in the chart's orange as the ornament, and a trunk in the grey of the "all jobs" line.
    _tree_svg = '<svg viewBox="0 -1 40 46" width="100%" height="100%" aria-hidden="true" focusable="false" fill="none" stroke-width="3.0" stroke-linecap="round"><line x1="20" y1="4" x2="20" y2="4" style="stroke:var(--c1)"/><line x1="16" y1="10" x2="24" y2="10" style="stroke:var(--c1)"/><line x1="12.5" y1="16" x2="27.5" y2="16" style="stroke:var(--c1)"/><line x1="9" y1="22" x2="31" y2="22" style="stroke:var(--c2)"/><line x1="5.5" y1="28" x2="34.5" y2="28" style="stroke:var(--c1)"/><line x1="2" y1="34" x2="38" y2="34" style="stroke:var(--c1)"/><line x1="20" y1="39" x2="20" y2="44" style="stroke:var(--ink-3, #8a8f98)"/></svg>'
    # One copy, upper right on screen and in print (the buttons wrap below the headline at the
    # brief's width, so the corner is free in both).
    _season_screen = ""
    # Every December issue, whatever its theme (ML, 4 Dec 2026: "we should have that every december").
    _season_print = f'<span class="bseason">{_tree_svg}</span>' if issue.endswith("-12") else ""
    body = f"""<div class="wrap brief"><article class="briefsheet">
  <header class="bhead">{_season_print}
    <div><p class="kicker">{L("AIEL Monitor · monthly brief","AIEL Monitor · månadsbrev")} · {issue}{(" · " + L("the year in review","året i backspegeln")) if theme in headlines else ""}</p>
      <h1 class="btitle">{h(headlines[theme]) if theme in headlines else L("AI and the labour market","AI och arbetsmarknaden") + ", " + mname + " " + str(today.year)}</h1>
      {f'<p class="bsub blede">{setups[theme]}</p>' if theme in headlines else ""}{_gsub}</div>
    <div class="bactions">{_season_screen}
      <button class="btn primary" id="printbrief" type="button">{L("↓ Download PDF","↓ Ladda ner PDF")}</button>
      {subscribe}
      <span class="blang"><a href="/monitor/brief/"{en_cur}>EN</a> · <a href="/monitor/brief/sv/"{sv_cur}>SV</a></span>
      <a class="bback" href="/monitor/">{L("← the live monitor","← den levande monitorn")}</a></div>
  </header>

  {"" if theme in headlines else f'<section class="bsec"><h2 class="bh2">{h(h_q)}</h2><p class="bp">{setups[theme]}</p></section>'}

  <section class="bsec">{f'<h2 class="bh2">{h(h_q)}</h2>' if theme in headlines else f'<h2 class="bh2">{h(h_find)}</h2>'}
    <div class="bchart">{th_chart.replace('<svg', f'<h2 class="bh2 bh2--inchart">{h(h_find)}</h2><svg', 1) if theme in headlines else th_chart}</div>
    <p class="bp">{takeaways[theme]}</p>
    {f'<p class="bp">{extras[theme]}</p>' if theme in extras else ''}
    <p class="bsrc">{L("Source","Källa")}: {h(srcs[theme])}. {L("Full method at","Fullständig metod på")} ai-econlab.com/monitor/#method.{h(srcnotes.get(theme, ""))}</p></section>

  <section class="bsec bsec--note"><h2 class="bh2">{h(h_lim)}</h2>
    <p class="bp">{limits[theme]}</p></section>

  {cluster_sec}

  {news_sec}

  <footer class="bfooter">
    <!-- ONE block since 14 Oct 2026: the marks, with the issue line and the standing cluster
         line beside them (ML: every brief signals that the lab contributes to AISCAF and is funded
         through it; text in data/cluster.yaml). Two stacked rows cost the line that pushed the
         Swedish October issue onto a second page. -->
    <div class="bpartner">
      <div class="bpartner-marks"><img class="aielmark" src="/assets/logos/aiel_plaque.svg" alt="AI-Econ Lab" style="height:21px;width:auto">{partner_mark("aiscaf", 18, "AISCAF")}{partner_mark("wasphs", 9, "WASP-HS")}</div>
      <span>AIEL Monitor · {issue} · {L("Örebro University and RATIO","Örebro universitet och RATIO")}<br>ai-econlab.com/monitor<br>{_cb["standing"][_clang]}</span>
    </div></footer>
</article></div>"""
    return shell(f"{L('AIEL Monitor Brief','AIEL Monitor-brief')}, {mname} {today.year} · {SITE['brand']['name']}",
                 L(f"A monthly one-page snapshot of AI in the labour market from the AI-Econ Lab: {mname} {today.year}.",
                   f"En månatlig ögonblicksbild av AI på arbetsmarknaden från AI-Econ Lab: {mname} {today.year}."),
                 "/monitor/brief/sv/" if sv else "/monitor/brief/", body)

# ── write ────────────────────────────────────────────────────────────────────
def methods():
    """Public documentation of the Swedish demand definition. Added 4 Aug 2026.

    Exists because the Monitor's method paragraph used to end "available on request" on a
    page selling checkability. The honest inventory in the status block is the point of the
    page: what is published, and what is not yet, each stated plainly. Do not quietly drop
    the pending list once items land, move them to the published list."""
    md = METHODS
    bounds = "".join(f'<div class="prod"><h3>{h(b["k"])}</h3><p>{h(b["what"])}</p></div>'
                     for b in md["bounds"])
    layers = "".join(f'<tr><td><b>{h(l["name"])}</b></td><td class="tnum">{h(l["n"])}</td>'
                     f'<td>{h(l["source"])}</td></tr>' for l in md["lexicon"]["layers"])
    vers = ""
    for v in md["versions"]:
        chg = "".join(f"<li>{h(c)}</li>" for c in v["changes"])
        chip = '<span class="vint" style="margin:0">current</span>' if v.get("current") else ""
        vers += f"""<div class="vblock">
      <div class="vhead"><span class="vname">{h(v["version"])}</span>
        <span class="vmeta">frozen {h(v["frozen"])} · fingerprint <code>{h(v["fingerprint"])}</code></span>{chip}</div>
      <p class="secintro" style="margin:8px 0 0;max-width:80ch">{h(v["summary"])}</p>
      <ul class="reslist" style="margin-top:10px">{chg}</ul>
      <p class="psub" style="margin-top:10px"><b>Validation.</b> {h(v["validation"])}</p>
      <p class="psub" style="margin-top:6px">{h(v["note"])}</p></div>"""
    dsr = "".join(
        f'<tr><td><b>{h(d["name"])}</b></td><td>{h(d["origin"])}</td>'
        f'<td>{h(d["processing"])}</td><td>{h(d["limits"])}</td>'
        f'<td>{h(d["check"])}</td></tr>' for d in (md.get("datasets") or {}).get("rows", []))
    datasets = ("" if not dsr else f"""<div class="rule"><div class="wrap"><section>
  <p class="kicker">Sources, dataset by dataset</p>
  <h2 class="sec">Where each number comes from, and where you check it.</h2>
  <p class="secintro">{h(md["datasets"]["intro"])}</p>
  <div class="tblwrap" style="margin-top:18px"><table class="dtable">
    <thead><tr><th>Dataset</th><th>Origin</th><th>What we do to it</th>
      <th>What it will not bear</th><th>Where you check it</th></tr></thead>
    <tbody>{dsr}</tbody></table></div>
</section></div></div>

""")
    brief = ""
    if md.get("in_brief"):
        items = "".join(f'<p class="secintro" style="margin:8px 0 0"><b>{h(x["label"])}.</b> {h(x["text"])}</p>'
                        for x in md["in_brief"])
        brief = f'<div class="depth" style="margin-bottom:18px"><p class="dk">In brief</p>{items}</div>'
    pub = "".join(f"<li>{h(x)}</li>" for x in md["status"]["published"])
    pend = "".join(f"<li>{h(x)}</li>" for x in md["status"]["pending"])
    refs = "".join(f"<li>{h(r)}</li>" for r in md["references"])
    # BibTeX of the citation above; braces in the template rule out str.format.
    bibtex = ""
    if md.get("cite_bibtex"):
        bib = md["cite_bibtex"].replace("{version}", DEF_VERSION).replace("{fp}", DEF_FP)
        bibtex = (f'<p class="psub" style="margin-top:12px">BibTeX</p>'
                  f'<pre class="citebox" style="white-space:pre;overflow-x:auto">{h(bib)}</pre>')
    body = f"""<div class="wrap"><div class="pagehead">
  <p class="kicker">The AIEL Monitor · methods</p><h2 class="sec">{h(md["headline"])}</h2>
  <p class="secintro">{h(md["lede"])}</p></div></div>

<div class="wrap"><section style="padding-top:4px">
  {brief}
  <div class="depth"><p class="dk">What we are measuring</p>
    <p class="secintro" style="margin:0"><b>{h(md["estimand"]["target"])}</b> {h(md["estimand"]["not"])}</p>
    <p class="secintro" style="margin:10px 0 0">{h(md["estimand"]["naming"])}</p></div>
</section></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">A range, not a point</p>
  <h2 class="sec">Floor, ceiling, and the gap between them.</h2>
  <div class="two" style="grid-template-columns:1fr 1fr 1fr">{bounds}</div>
</section></div></div>

{datasets}<div class="rule"><div class="wrap"><section>
  <p class="kicker">The lexicon</p>
  <h2 class="sec">Where the words come from.</h2>
  <p class="secintro">{h(md["lexicon"]["intro"])}</p>
  <div class="tblwrap" style="margin-top:18px"><table class="dtable">
    <thead><tr><th>Layer</th><th>Size</th><th>Source</th></tr></thead>
    <tbody>{layers}</tbody></table></div>
  <p class="secintro" style="margin-top:18px"><b>Admission discipline.</b> {h(md["lexicon"]["admission"])}</p>
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Version history</p>
  <h2 class="sec">Every published figure names the version that produced it.</h2>
  {vers}
</section></div></div>

<div class="rule"><div class="wrap"><section>
  <p class="kicker">Public checkability</p>
  <h2 class="sec">What is published, and what is not yet.</h2>
  <div class="two">
    <div><div class="grouphdr">Published</div>
      <ul class="reslist">{pub}</ul></div>
    <div><div class="grouphdr">Not yet published</div>
      <ul class="reslist">{pend}</ul></div>
  </div>
  <p class="secintro" style="margin-top:22px"><b>On external benchmarks.</b> {h(md["benchmark_logic"])}
    Sources: <a href="{h(DEMAND['meta']['links']['appendix'])}">AI Index 2026, Appendix, Lightcast section</a>;
    <a href="{h(DEMAND['meta']['links']['method'])}">Lightcast, Job Posting Analytics methodology</a>;
    <a href="{h(DEMAND['meta']['links']['lightcast'])}">Lightcast's page for the 2026 figures</a>.</p>
  <p class="secintro" style="margin-top:14px"><b>Who funds this.</b> The Monitor has no dedicated funder.
    The grants and institutions behind the research it is built from are listed in full on the
    <a href="{md.get("funding_href", "/about/#support")}">support disclosure</a>.</p>
</section></div></div>

<div class="wrap"><section>
  <div class="grouphdr">How to cite</div>
  <p class="citebox">{h(md["cite"].format(version=DEF_VERSION, fp=DEF_FP))}</p>
  {bibtex}
  <div class="grouphdr" style="margin-top:24px">References</div>
  <ul class="reslist">{refs}</ul>
  <p style="margin-top:22px"><a class="mono" style="font-size:12.5px" href="/monitor/">← Back to the Monitor</a></p>
</section></div>"""
    return shell(f"Methods · The AIEL Monitor · {SITE['brand']['name']}",
                 "How the AIEL Monitor measures advertised AI-skill demand: estimand, lexicon sources, "
                 "version history with fingerprints, and validation.",
                 "/monitor/methods/", body)

def redirect(dest):
    """A bare stub for a retired URL that other people's archives still point at.

    The seminar reminder mails carry a link to the series page, and every reminder already
    sitting in a recipient's mailbox points at /seminars, which this site has no route for:
    since the 14 Aug 2026 DNS cutover that path has returned 404. A stub costs one file and
    keeps those links alive. Meta-refresh moves the browser, canonical tells the crawler where
    the content really is, noindex stops the stub competing with the real page in search, and
    the visible link covers anyone whose browser ignores the refresh.
    """
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta http-equiv="refresh" content="0; url={dest}">'
            f'<link rel="canonical" href="{BASE}{dest}">'
            '<meta name="robots" content="noindex,follow">'
            '<title>Moved</title></head>'
            f'<body><p>This page has moved to <a href="{dest}">{dest}</a>.</p></body></html>')


PAGES = {"index.html": home(), "monitor/index.html": monitor(), "daioe/index.html": daioe(),
         "monitor/methods/index.html": methods(),
         "monitor/brief/index.html": brief("en"), "monitor/sv/index.html": monitor_sv(), "monitor/brief/sv/index.html": brief("sv"),
         "research/index.html": research(), "people/index.html": people(),
         "events/index.html": events(), "news/index.html": news(), "about/index.html": about(),
         # Retired route kept alive for the reminder mails already in people's archives.
         # Deliberately absent from sitemap.xml: a redirect stub is not a page to index.
         "seminars/index.html": redirect("/events/"),
         # Printed in the Same Storm R1 manuscript and appendix (EL67898R1) as the latest-version URL.
         "papers/index.html": redirect("/research/")}

def chart_standalone(svg, title=None, source=None):
    """Self-contained SVG for download (inline light-theme styles; no page CSS).

    TITLE AND SOURCE TRAVEL WITH THE FILE. These downloads are what end up in other people's
    slides and papers, detached from the page that explains them, so a figure that leaves here
    unlabelled is a figure that gets attributed to nobody and dated to nothing. The band is
    appended below the plot and the viewBox grown to fit, so no existing geometry moves.
    """
    style = ('<style>:root{--c1:#0072b2;--c2:#d55e00;--c3:#009e73;--c4:#cc79a7;--ink:#161d2b}'  # monthly series draws with var(); the page CSS is not present in a downloaded file
             '.rankchart{font-family:ui-monospace,Menlo,monospace}svg{background:#ffffff}'
             '.grid,.rowguide{stroke:#e7e4dd}.rowguide{opacity:.6}'
             '.meanline{stroke:#8a8a8a;stroke-dasharray:3 3}.meanlab,.tick{fill:#6d6a63;font-size:9px}'
             '.dname{fill:#3f3d39;font-size:10px}.dname.se{fill:#0072b2;font-weight:700}'
             '.dot{fill:#9a9a9a}.dot.se{fill:#0072b2}.bar{fill:#9a9a9a}.bar.se{fill:#0072b2}'
             '.dval{fill:#6d6a63;font-size:9.5px}.dval.se{fill:#0072b2;font-weight:700}'
             '.ddelta{fill:#6d6a63;font-size:8.5px}'
             # trend line
             '.trendarea{fill:#0072b2;opacity:.08}.trendline,.trenddash{fill:none;stroke:#0072b2;stroke-width:2}'
             '.trenddash{stroke-dasharray:4 3}.trenddot{fill:#0072b2}.trendval{fill:#0072b2;font-size:11px;font-weight:700}'
             '.trendcov{fill:#6d6a63;font-size:9px}'
             # entry-level squeeze
             '.sqband{fill:#0072b2;opacity:.10}.sqlo{fill:none;stroke:#009e73;stroke-width:2}'
             '.sqhi{fill:none;stroke:#0072b2;stroke-width:2.6}.sqdot.lo{fill:#009e73}.sqdot.hi{fill:#0072b2}'
             '.sqval{font-size:11px;font-weight:700}.sqval.lo{fill:#009e73}.sqval.hi{fill:#0072b2}'
             # working-conditions dumbbell
             '.dumb{display:block}.dbtrack{stroke:#d9d5cd;stroke-width:3}.dblo{fill:#009e73}.dbhi{fill:#0072b2}</style>')
    style = style.replace('</style>',
                          '.figttl{fill:#161d2b;font-size:12px;font-weight:700}'
                          '.figsrc{fill:#6d6a63;font-size:8.5px}</style>')
    s = svg.replace('<svg class="rankchart', '<svg xmlns="http://www.w3.org/2000/svg" class="rankchart', 1)
    if title or source:
        m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', s)
        if m:
            w, hgt = float(m.group(1)), float(m.group(2))
            band = 20 if title else 0
            band += 13 if source else 0
            parts = []
            y = hgt + 14
            if title:
                parts.append(f'<text class="figttl" x="8" y="{y:.0f}">{h(title)}</text>')
                y += 13
            if source:
                parts.append(f'<text class="figsrc" x="8" y="{y:.0f}">{h(source)}</text>')
            s = s.replace(m.group(0), f'viewBox="0 0 {w:g} {hgt + band:g}"', 1)
            s = s.replace("</svg>", "".join(parts) + "</svg>", 1)
    i = s.index(">") + 1
    return s[:i] + style + s[i:]

def emit_data(out):
    """Item 10: write the CSVs (and the View-A SVG) that the figure footers link to."""
    import csv as _csv
    d = out / "assets" / "data"; d.mkdir(parents=True, exist_ok=True)
    with (d / "cross_country.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["code", "country", "top_tier_share_pct", "daioe_g2gen_score", "emp_coverage_pct", "lfs_year"])
        for r in CROSS["countries"]: w.writerow([r["code"], r["name"], r["share"], r["exposure"], r["coverage"], r["year"]])
    _ccx = 10 * (int(max(r["share"] for r in CROSS["countries"]) // 10) + 1)
    (d / "cross_country.svg").write_text(
        chart_standalone(barplot(CROSS["countries"], CROSS["meta"]["mean_share"], _ccx,
                                 CROSS["meta"]["weight_year"], "share", ".0f",
                                 mean_label=f'{CROSS["meta"]["n_countries"]}-country')), encoding="utf-8")
    with (d / "cross_country_adoption.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["code", "country", "pct_using_ai", "year", "pct_prev_wave", "prev_year"])
        for r in ADOPT["countries"]:
            w.writerow([r["code"], r["name"], r["adoption"], r["year"], r.get("prev", ""), ADOPT["meta"]["prev_year"]])
    _xmax = 5 * (int(max(r["adoption"] for r in ADOPT["countries"]) // 5) + 1)
    (d / "cross_country_adoption.svg").write_text(
        chart_standalone(barplot(ADOPT["countries"], ADOPT["meta"]["eu_avg"], _xmax, ADOPT["meta"]["year"])), encoding="utf-8")
    with (d / "cross_country_demand.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["country", "pct_job_postings_requiring_ai", "year"])
        for r in DEMAND["countries"]: w.writerow([r["name"], r["share"], r["year"]])
    _dxmax = int(max(r["share"] for r in DEMAND["countries"])) + 1
    (d / "cross_country_demand.svg").write_text(
        chart_standalone(barplot(DEMAND["countries"], 0, _dxmax, 0, "share", ".1f")), encoding="utf-8")
    with (d / "vocabulary.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["period", "pct_machine_learning", "pct_early_era", "pct_generative",
                    "pct_generic_ai", "pct_other", "term_matches"])
        for r in VOCAB["series"]:
            w.writerow([r["p"], r["ml"], r["early"], r["genai"], r["generic"], r["other"], r["n"]])
    (d / "vocabulary.svg").write_text(chart_standalone(vocabulary_svg(VOCAB), "What words the AI ads use, by era",
                                                             f'JobTech historical job ads (CC0) · distinct advertisements · {VOCAB["meta"]["first"]}-{VOCAB["meta"]["last"]} · AI-Econ Lab'), encoding="utf-8")
    with (d / "ai_governance.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["year", "governance_ads", "pct_of_ai_ads", "partial_year"])
        for r in GOV["series"]:
            w.writerow([r["year"], r["n"], r["pct_of_ai"], int(bool(r.get("partial")))])
    (d / "ai_governance.svg").write_text(chart_standalone(governance_svg(GOV), "Ads mentioning AI-governance language, Sweden",
                                                                "JobTech historical job ads (CC0) · distinct advertisements · AI-Econ Lab"), encoding="utf-8")
    with (d / "job_quality.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["year", "pct_full_time_ai", "pct_full_time_other", "gap_pp_full_time",
                    "pct_permanent_ai", "pct_permanent_other", "gap_pp_permanent",
                    "pct_regular_ai", "pct_regular_other", "gap_pp_regular", "n_ai_ads"])
        for r in JOBQ["series"]:
            w.writerow([r["year"], r["ft_ai"], r["ft_other"], r["ft_gap"],
                        r["pm_ai"], r["pm_other"], r["pm_gap"],
                        r["rg_ai"], r["rg_other"], r["rg_gap"], r["n_ai"]])
    (d / "job_quality.svg").write_text(chart_standalone(jobquality_svg(JOBQ), "Job quality gap: AI-skill ads minus all others",
                                                             "JobTech historical job ads (CC0) · distinct advertisements · AI-Econ Lab"), encoding="utf-8")
    with (d / "monthly_ai_share.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["year_month", "ads", "ceiling_pct", "ceiling_pct_12m_mean", "ai_any_pct",
                    "ai_any_pct_12m_mean", "floor_pct", "floor_pct_12m_mean"])
        for r in MONTHLY["series"]:
            w.writerow([r["m"], r["ads"], r["ceil"], r["ceil_ma"], r["ai"], r["ai_ma"],
                        r["floor"], r["floor_ma"]])
    (d / "monthly_ai_demand.svg").write_text(chart_standalone(monthly_svg(MONTHLY), "Swedish job ads asking for an AI skill, monthly",
                         f'JobTech historical job ads (CC0) · {MONTHLY["meta"].get("definition", f"frozen {DEF_VERSION}")} · distinct advertisements · {MONTHLY["meta"]["first"]}-{MONTHLY["meta"]["last"]} · AI-Econ Lab'), encoding="utf-8")
    with (d / "working_conditions.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["condition", "gender", "pct_least_exposed_occ", "pct_most_exposed_occ", "daioe", "wc_year"])
        for c in WORKCOND["conditions"]:
            for g in ("all", "women", "men"):
                w.writerow([c["label"], g, c[g]["lo"], c[g]["hi"], WORKCOND["meta"]["daioe_version"], WORKCOND["meta"]["wc_year"]])
    with (d / "akavia_ai_use.csv").open("w", newline="", encoding="utf-8") as f:
        # WAVE LABELS ARE DERIVED, NEVER TYPED. This header read pct_using_ai_2025 /
        # pct_using_ai_2023 while the values under it had been moved to May 2026 and May 2024,
        # so the published download asserted a 2025-vs-2023 comparison -- which is precisely the
        # cross-wording-break comparison the page's own prose disavows. The bars and the
        # comparator move whenever a wave lands; the header did not, because it was a string.
        _ak = AKAVIA["trend"]
        _now, _prev = _ak["clean_pair"]["to"], _ak["clean_pair"]["from"]
        _slug = lambda lab: lab.lower().replace(" ", "_")
        w = _csv.writer(f)
        # comparable_with_previous marks the wording breaks the trend crosses. Without it the
        # five rows read as one series, which is the misreading the caveat exists to prevent
        # and which a downloaded file carries no caveat to prevent.
        w.writerow(["cut", "group", f"pct_using_ai_{_slug(_now)}", f"pct_using_ai_{_slug(_prev)}",
                    "ci_low", "ci_high", "respondents", "comparable_with_previous", "source"])
        for cut, key in (("profession", "by_profession"), ("sector", "by_sector")):
            for r in AKAVIA[key]:
                w.writerow([cut, r["name"], r["adoption"], r["prev"], r["lo"], r["hi"],
                            r["n"], "yes", AKAVIA["meta"]["source"]])
        breaks = set(_ak.get("breaks_after") or [])
        prev_lab = None
        for lab, v in zip(_ak["labels"], _ak["values"]):
            cmp_ = "" if prev_lab is None else ("no" if prev_lab in breaks else "yes")
            w.writerow(["all", lab, v, "", "", "", "", cmp_, AKAVIA["meta"]["source"]])
            prev_lab = lab
    if AKAVIA.get("movement_governance"):
        _mg = AKAVIA["movement_governance"]
        with (d / "akavia_policy_flow.csv").open("w", newline="", encoding="utf-8") as f:
            w = _csv.writer(f)
            w.writerow(["measure", "pct", "ci_low", "ci_high", "respondents", "base",
                        "counts", "period", "weighted_on", "source"])
            for key, base in (
                    ("gained", "linked respondents who did NOT know of a policy in the first round"),
                    ("lost", "linked respondents who DID know of a policy in the first round")):
                r = _mg[key]
                w.writerow([key, r["value"], r["lo"], r["hi"], r["n"], base, _mg["counts"],
                            _mg["period"], _mg["weighted_on"], AKAVIA["meta"]["source"]])
            for key, lab in (("from", "level_start"), ("to", "level_end")):
                w.writerow([lab, _mg["level"][key], "", "", _mg["level"]["n"],
                            "linked respondents answering in both rounds", _mg["counts"],
                            _mg["period"], _mg["weighted_on"], AKAVIA["meta"]["source"]])
            for k, v in _mg["attrition_check"].items():
                w.writerow([f"context_{k}", v, "", "", "",
                            "context: linked subsample against the full round", _mg["counts"],
                            _mg["period"], _mg["weighted_on"], AKAVIA["meta"]["source"]])
    if AKAVIA.get("movement"):
        _mv = AKAVIA["movement"]
        with (d / "akavia_movement.csv").open("w", newline="", encoding="utf-8") as f:
            w = _csv.writer(f)
            # Each measure states its own base: "started" and "stopped" sit on subgroups of the
            # linked sample, not on the round, and a download without that reads as one base.
            w.writerow(["measure", "pct", "respondents", "base", "period", "weighted_on", "source"])
            _base = {"started": "linked respondents who reported never using AI in the first round",
                     "stopped": "linked respondents who reported using AI in the first round"}
            for k in ("started", "stopped", "more_often", "unchanged", "less_often"):
                w.writerow([k, _mv[k]["value"], _mv[k]["n"],
                            _base.get(k, "linked respondents answering in both rounds"),
                            _mv["period"], _mv["weighted_on"], AKAVIA["meta"]["source"]])
            for k, lab in (("from", "regular_use_start"), ("to", "regular_use_end")):
                w.writerow([lab, _mv["regular_use"][k], _mv["more_often"]["n"],
                            "linked respondents answering in both rounds",
                            _mv["period"], _mv["weighted_on"], AKAVIA["meta"]["source"]])
            _ac = _mv["attrition_check"]
            for k, v in _ac.items():
                w.writerow([f"context_{k}", v, "", "context: linked subsample against the full round",
                            _mv["period"], _mv["weighted_on"], AKAVIA["meta"]["source"]])
        (d / "akavia_movement.svg").write_text(
            chart_standalone(akavia_movement_svg(_mv)), encoding="utf-8")
    _akx = 10 * (max(r["adoption"] for r in AKAVIA["by_profession"]) // 10 + 1)
    (d / "akavia_ai_use.svg").write_text(
        chart_standalone(barplot(AKAVIA["by_profession"], 0, _akx, 0, "adoption", ".0f", what="professions")),
        encoding="utf-8")
    with (d / "population_ai.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        pm = POPAI["meta"]
        w.writerow(["group", f"pct_using_genai_{pm['year']}", "moe_pp",
                    f"pct_using_genai_{pm['first_year']}", "unit", "source"])
        w.writerow(["all 16-74", pm["headline"], pm["headline_moe"], pm["headline_first"],
                    pm["unit"], pm["source"]])
        w.writerow(["men 16-74", pm["men"], "", pm["men_first"], pm["unit"], pm["source"]])
        w.writerow(["women 16-74", pm["women"], "", pm["women_first"], pm["unit"], pm["source"]])
        for r in POPAI["by_age"]:
            w.writerow([r["group"], r["adoption"], r["moe"], r["prev"], pm["unit"], pm["source"]])
    _popx = 10 * (max(r["adoption"] for r in POPAI["by_age"]) // 10 + 1)
    (d / "population_ai.svg").write_text(
        chart_standalone(barplot(_pop_age_rows(), POPAI["meta"]["headline"], _popx, 0,
                                 "adoption", ".0f", what="age groups",
                                 mean_label="Sweden")),
        encoding="utf-8")
    with (d / "akavia_governance.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        # The break column travels with the download. A file carries no footnote, and the four
        # rows otherwise read as one series, which is the misreading the page marks.
        w.writerow(["wave", "pct_uses_ai", "pct_knows_of_policy", "pct_knows_of_strategy",
                    "strategy_comparable_with_previous"])
        g = AKAVIA["governance"]
        _sbreaks = set((g.get("breaks_after") or {}).get("strategy") or [])
        _prev = None
        for row in zip(g["labels"], g["use"], g["policy"], g["strategy"]):
            # Blank on the first row: there is no previous wave to be comparable with.
            cmp_ = "" if _prev is None else ("no" if _prev in _sbreaks else "yes")
            w.writerow(list(row) + [cmp_])
            _prev = row[0]
        w.writerow([])
        w.writerow(["indicator", "pct", "universe", ""])
        s = AKAVIA["shadow"]
        for k in ("private_account", "employer_pays", "self_pays"):
            w.writerow([k, s[k], s["universe"], ""])
        for r in AKAVIA["used_for"]:
            w.writerow([f"used_for_{r['label']}", r["value"], "AI users", ""])

    with (d / "daioe_most_least.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["occupation", "daioe_g2gen_score", "group", "daioe_version"])
        for it in DAIOE_EXP["most"]:  w.writerow([it["occ"], it["score"], "most_exposed", f"v{DAIOE_EXP['year']}"])
        for it in DAIOE_EXP["least"]: w.writerow([it["occ"], it["score"], "least_exposed", f"v{DAIOE_EXP['year']}"])
    t = TREND["trend"]
    with (d / "ai_in_demand_trend.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["year", "ceiling_pct", "ceiling_lo95_pct", "ceiling_hi95_pct",
                    "names_ai_skill_pct", "asks_for_ai_in_role_pct", "bare_ai_only_pct", "definition"])
        fv = t.get("floor_values") or [""] * len(t["years"])
        for i, (y, v, fl) in enumerate(zip(t["years"], t["values"], fv)):
            w.writerow([y, t["ceiling_values"][i], t["ceiling_lo"][i], t["ceiling_hi"][i], v, fl,
                        t["band_values"][i],
                        f"{TREND['meta']['definition']} fp {TREND['meta']['def_fp']} · distinct advertisements"
                        f" · ceiling = names + {CEIL_BAND_SHARE} x bare"])
    (d / "ai_in_demand_trend.svg").write_text(chart_standalone(trend_svg(t), "AI demand in Swedish job ads, floor to ceiling, 2006 onwards",
                                                                 f"JobTech / Platsbanken job ads (CC0) · {TREND['meta']['definition']} · distinct advertisements · AI-Econ Lab"), encoding="utf-8")
    with (d / "entry_level_squeeze.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        # Employment-weighted occupations since v1.7 (Magnus, 8 Oct 2026); the column names say so.
        w.writerow(["year", "entry_level_share_least_exposed_pct_empweighted",
                    "entry_level_share_most_exposed_pct_empweighted", "gap_pp"])
        for r in ELS["series"]: w.writerow([r["year"], r["low"], r["high"], r["gap"]])
    (d / "entry_level_squeeze.svg").write_text(chart_standalone(squeeze_svg(ELS), "Entry-level openings by AI-exposure tercile, Sweden",
                                                                    f"JobTech / Platsbanken (CC0) x DAIOE {ELS['meta']['daioe_variant']} {ELS['meta']['daioe_version']} · occupations weighted by SCB employment 2024 · ad records, not distinct advertisements · AI-Econ Lab"), encoding="utf-8")
    (d / "working_conditions.svg").write_text(
        chart_standalone(dumbbell_svg(WORKCOND["conditions"], "all", active=True)), encoding="utf-8")
    with (d / "wages_exposure.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["country", "year", "exposure_tercile", "wage_index_base100"])
        for c in WAGES["countries"]:
            for r in c["series"]:
                for g in ("high", "mid", "low"):
                    w.writerow([c["key"], r["year"], g, r[g]])
    for c in WAGES["countries"]:
        (d / f"wages_{c['key']}.svg").write_text(
            chart_standalone(wages_svg(c), f"Median wage by AI-exposure tercile, {c['label']}",
                             f"{c['source']} · AI-Econ Lab"), encoding="utf-8")
    with (d / "employment_exposure.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["bin", "exposure_percentile_mean", "employment_growth_pct", "employed_base_year"])
        for r in EMPEXP["bins"]: w.writerow([r["bin"], r["pctl"], r["growth_pct"], r["employed"]])
    (d / "employment_exposure.svg").write_text(chart_standalone(empexp_svg(EMPEXP),
        f"Employment growth {EMPEXP['meta']['window']} by AI exposure, Sweden",
        f"SCB YREG50BAS x {EMPEXP['meta']['exposure']} · AI-Econ Lab"), encoding="utf-8")
    with (d / "yrkesbarometer_x_daioe.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["round", "exposure_group", "af_occupations", "employees", "job_opportunities_large_pct",
                    "job_opportunities_medium_pct", "job_opportunities_small_pct", "demand_rise_pct",
                    "demand_unchanged_pct", "demand_fall_pct"])
        for r in YBX["fifths"]:
            w.writerow([YBX["meta"]["round"], YBX_ROWS[r["fifth"] - 1], r["af_occupations"], r["employees"],
                        *(round(r[k], 1) for k in ("large", "medium", "small", "rise", "unchanged", "fall"))])
    (d / "yrkesbarometer_x_daioe.svg").write_text(chart_standalone(ybx_svg(YBX),
        f"Arbetsförmedlingen's assessments by AI exposure (fifths of employees), {YBX['meta']['round_name']}",
        f"Arbetsförmedlingen, Yrkesbarometern {YBX['meta']['round']} x DAIOE · AI-Econ Lab"), encoding="utf-8")
    with (d / "bls_projections_x_daioe.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["period", "exposure_group", "occupations", "employees_thousands", "projected_faster_than_average_pct",
                    "projected_slower_pct", "projected_decline_pct", "bls_names_ai_lowering_pct"])
        for r in BLSX["fifths"]:
            w.writerow([BLSX["meta"]["period"], YBX_ROWS[r["fifth"] - 1], r["occupations"], r["employees_k"],
                        *(round(r[k], 1) for k in ("faster", "slower", "decline", "ai_down"))])
    (d / "bls_projections_x_daioe.svg").write_text(chart_standalone(blsx_svg(BLSX),
        f"BLS employment projections {BLSX['meta']['period']} by AI exposure (fifths of employees), United States",
        f"BLS Employment Projections {BLSX['meta']['period']} x DAIOE · AI-Econ Lab"), encoding="utf-8")
    with (d / "occupation_tiers.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        # occupation is the official title, always in full: a data file has no width to run
        # out of, and a download that quietly abbreviated its key would be worse than useless
        # for joining. occupation_short is what the charts print, given for every row rather
        # than only the long ones, so the column can be used without a fallback.
        w.writerow(["occupation", "occupation_short", "ai_ads", "builds_pct", "integrates_pct",
                    "uses_pct", "year"])
        for r in OCCTIER["rows"]:
            w.writerow([r["name"], shorten(str(r["name"])), r["n"], r["builder"], r["integrator"],
                        r["user"], OCCTIER["meta"]["year"]])
    with (d / "outside_it.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["group", "year", "advertisements", "ads_requiring_ai_in_role", "pct", "partial_year", "definition"])
        for g in ("office", "other", "it"):
            for r in OUTIT["series"][g]:
                w.writerow([g, r["year"], r["ads"], r["floor_n"], r["floor_pct"], r["part"], OUTIT["meta"]["definition"]])
    (d / "outside_it.svg").write_text(chart_standalone(
        outside_it_svg(), title="AI demand outside IT: professional office jobs against other jobs",
        source=f"{OUTIT['meta']['source']} · strict measure (the role requires a named AI skill), % of ads · IT jobs (SSYK 25, 351) left out"),
        encoding="utf-8")
    if SENO:
        with (d / "sweden_norway.csv").open("w", newline="", encoding="utf-8") as f:
            w = _csv.writer(f)
            w.writerow(["country", "period", "advertisements", "strict_pct", "strict_lo", "strict_hi",
                        "whole_text_pct", "whole_text_lo", "whole_text_hi", "it_share_of_strict_pct", "definition"])
            per = f"{SENO['window']['start']}/{SENO['window']['end']}"
            for c in ("sweden", "norway"):
                r = SENO[c]
                w.writerow([c, per, r["n"], r["floor_pct"], *r["floor_ci"], r["whole_pct"], *r["whole_ci"],
                            r["it_share_pct"], DEF_VERSION])
            for r in SENO["norway_monthly"]:
                w.writerow(["norway", r["month"], r["ads"], r["floor_pct"], "", "", r["whole_pct"], "", "", "", DEF_VERSION])
        (d / "sweden_norway.svg").write_text(chart_standalone(
            nordic_panel_svg(), title="AI skills in job ads: Sweden and Norway, same measure, same 60 days",
            source=f"JobTech / Platsbanken (CC0) and NAV arbeidsplassen · {DEF_VERSION} definition · share of ads, %, 95% intervals"),
            encoding="utf-8")
    with (d / "training_offer.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["exposure_fifth", "year", "advertisements", "explicit_offer_pct", "broader_wording_pct", "partial_year"])
        for g in ("low", "high"):
            for r in TRAIN["series"][g]:
                w.writerow([g, r["year"], r["ads"], r["floor_pct"], r["ceiling_pct"], r["part"]])
    (d / "training_offer.svg").write_text(chart_standalone(
        training_offer_svg(), title="Training offered in job ads: least against most AI-exposed occupations",
        source="Platsbanken ads × DAIOE generative AI v2023, fifths of occupations · explicit offers to the hire, % of ads, length-adjusted"),
        encoding="utf-8")
    with (d / "occupations_ai_demand.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        # Full official title, the Swedish title the employment service uses, and the display
        # label the charts print. See the tiers export above for why the full title stays.
        w.writerow(["occupation", "occupation_sv", "occupation_short", "asks_for_ai_in_role_pct",
                    "advertisements", "year", "group"])
        for grp in ("top", "zero"):
            for r in OCCUP[grp]:
                w.writerow([r["name"], r.get("name_sv", ""), shorten(str(r["name"])),
                            r["share"], r["ads"], OCCUP["meta"]["year"], grp])
    _occx = int(max(r["share"] for r in OCCUP["top"])) + 1
    (d / "occupations_ai_demand.svg").write_text(
        chart_standalone(barplot(OCCUP["top"] + OCCUP["zero"], OCCUP["meta"]["national"],
                                 _occx, 0, "share", ".1f",
                                 mean_label="Sweden")), encoding="utf-8")
    with (d / "swe_adoption.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["firm_size", "pct_using_ai", "year", "pct_prev_wave", "prev_year"])
        for r in SWEAD["sizes"]:
            w.writerow([r["name"], r["adoption"], SWEAD["meta"]["year"], r.get("prev", ""), SWEAD["meta"]["prev_year"]])
    with (d / "nordic_adoption_size.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["country", "firm_size", "pct_using_ai", "year", "pct_prev_wave", "prev_year"])
        for c in NORDSZ["countries"]:
            for z in c["sizes"]:
                w.writerow([c["name"], z["name"], z["adoption"], NORDSZ["meta"]["year"],
                            z.get("prev") if z.get("prev") is not None else "",
                            NORDSZ["meta"]["prev_year"]])
    _swxmax = 10 * (max(r["adoption"] for r in SWEAD["sizes"]) // 10 + 1)
    (d / "swe_adoption.svg").write_text(
        chart_standalone(barplot(SWEAD["sizes"], SWEAD["meta"]["total"], _swxmax, 0, "adoption", ".0f",
                                 what="firm-size classes", mean_label="Sweden 10+")), encoding="utf-8")

ONEPAGERS = ("aiel-monitor-onepager.pdf", "aiel-monitor-onepager-sv.pdf")


def strip_tags(t):
    """Plain text from a caveat string: the machine digest carries no markup and no placeholders."""
    t = re.sub(r"<[^>]+>", "", str(t))
    t = fill_placeholders(t)
    return " ".join(t.split())


def emit_llms(out):
    """Write /llms.txt and /llms-full.txt: the Monitor in plain text, for machine readers.

    WHY. People increasingly ask a language model about the Swedish labour market rather than
    a search engine, and a model answers from what it can retrieve. Our pages are server-rendered
    HTML and are retrievable in principle, but a plain-text digest with the numbers, their units
    and their caveats in one place is what actually survives the trip: it removes the chance that
    a model lifts a figure and leaves the qualification behind, which is the failure mode we care
    about most. The convention is llmstxt.org.

    THE POINT IS NOT MARKETING. Every figure here carries its unit, its population and its
    vintage, in the same words as the page, because an uncited 1.06% is worse than nothing. If a
    model is going to quote us, the caveat should be the easiest thing for it to quote too.

    Generated from the same YAML the pages render, so it cannot drift from them.
    """
    v = DEF_LABEL
    lines = [
        "# AI-Econ Lab — the AIEL Monitor",
        "",
        "> An independent, publicly funded monitor of AI and the labour market: international,",
        "> with Sweden in depth, built entirely on public data. Örebro University and RATIO.",
        "",
        "## What this is",
        "",
        "The AIEL Monitor measures how artificial intelligence is showing up in the labour market,",
        "using sources anyone can obtain and code anyone can rerun. It is research, not a product;",
        "there is nothing to buy and no figure here that cannot be checked against its source.",
        "",
        f"Term list: {v}. Cite the version and the date.",
        "",
        "## How to quote the Swedish AI-demand figures without getting them wrong",
        "",
        "There is no single number for how many job advertisements ask for AI, and any source that",
        "gives you one has made a choice it should be telling you about. We publish a RANGE, and",
        "which end you want depends on the question:",
        "",
        "- FLOOR: the advertisement names a specific AI term in the ROLE'S OWN tasks or",
        "  requirements. This is hard AI-skill demand. It is the headline series.",
        "- WHOLE-TEXT: the same term list applied to the entire advertisement, including the",
        "  passage describing the company. Higher, and it counts employer self-description.",
        "- CEILING: every advertisement mentioning AI in any form, corrected by hand-reading a",
        "  sample of the bare-AI band. Bounds AI demand WE CAN DETECT FROM WORDS, not AI demand.",
        "",
        "Comparisons with other trackers usually differ for one of three reasons, not because",
        "either is wrong: whether a bare mention counts, whether the company passage counts, and",
        "what the denominator is (all advertisements, or one sector).",
        "",
        "## Pages",
        "",
        f"- [The Monitor]({BASE}/monitor/): all modules, with the range and its caveats.",
        f"- [Method]({BASE}/monitor/methods/): definitions, lexicon provenance, every freeze.",
        f"- [Monthly brief]({BASE}/monitor/brief/) ([svenska]({BASE}/monitor/brief/sv/)): one",
        "  month, one argument, one page.",
        f"- [DAIOE]({BASE}/daioe/): our occupational AI-exposure measure.",
        f"- [Research]({BASE}/research/) · [People]({BASE}/people/) · [About]({BASE}/about/)",
        "",
        "## Data and code",
        "",
        "Job advertisements: JobTech / Platsbanken (CC0). Firms: Bolagsverket. Adoption and",
        "exposure: Eurostat, SCB, EU-LFS. Every chart has a downloadable CSV on the page it",
        "appears on. Nothing here rests on a licensed source we cannot show you.",
        "",
        "## Contact",
        "",
        f"- Web: {BASE}",
        f"- Contact: {BASE}/about/#contact",
        "",
    ]
    (out / "llms.txt").write_text("\n".join(lines), encoding="utf-8")

    # llms-full.txt: the index above, then the caveats in full. These are the sentences we most
    # want travelling WITH the numbers.
    full = list(lines) + ["", "---", "", "# The caveats, in full", ""]
    rows = METHODS.get("bounds") or []
    if rows:
        full += ["## Floor, ceiling, and why the measure is a range", ""]
        full += [f"- {r['k']}: {strip_tags(r['what'])}" for r in rows] + [""]
    notes = MONITOR.get("caveats") or []
    if notes:
        full += ["## How to read the Swedish advertisement series", ""]
        full += [f"- {strip_tags(n)}" for n in notes] + [""]
    (out / "llms-full.txt").write_text("\n".join(full), encoding="utf-8")


def build():
    # CARRY THE ONE-PAGER PDFS ACROSS THE WIPE. build() deletes OUT and regenerates the sheets
    # at the end through LaTeX, which only exists on Magnus's Mac (build_onepager.py hardcodes
    # /opt/homebrew/bin/tectonic). On the GitHub runner that step fails softly, so the wipe was
    # the whole story: the PDFs vanished from docs/, `git add -A` committed the deletion, and
    # the six links to them from the homepage and the Monitor page went dead. That is precisely
    # what happened on 12 Aug 2026, two days before the launch, having sat latent since the
    # sheets were added on the 10th. Keeping the previous bytes means a machine that cannot
    # rebuild the sheet republishes the last good one instead of removing it.
    carried = {n: (OUT / n).read_bytes() for n in ONEPAGERS if (OUT / n).exists()}
    if OUT.exists(): shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for name, htmlstr in PAGES.items():
        p = OUT / name; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(htmlstr, encoding="utf-8")
    shutil.copytree(ROOT / "assets", OUT / "assets")   # recurses into assets/people/ etc.
    emit_data(OUT)   # item 10: downloadable CSVs + View-A SVG
    # infra
    if SITE["build"].get("emit_cname"):   # only at DNS-flip time; otherwise github.io stays previewable
        (OUT / "CNAME").write_text(SITE["brand"]["domain"] + "\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    # robots.txt names the model crawlers explicitly as well as allowing everything. The bare
    # `User-agent: *` already permits them, so this changes no access; it is a statement that a
    # publicly funded monitor WANTS to be read by the systems people now ask about the labour
    # market, and several crawlers are documented as checking for their own name first.
    (OUT / "robots.txt").write_text(
        "\n".join(["# The AIEL Monitor is public research. Read it, quote it, cite the version and date.",
                    "# Machine-readable digests: /llms.txt (index) and /llms-full.txt (full text).",
                    ""]
                   + [f"User-agent: {ua}\nAllow: /\n"
                      for ua in ("GPTBot", "ChatGPT-User", "OAI-SearchBot", "Claude-Web",
                                 "ClaudeBot", "PerplexityBot", "Googlebot", "Bingbot", "*")]
                   + [f"Sitemap: {BASE}/sitemap.xml", ""]), encoding="utf-8")
    emit_llms(OUT)
    urls = ["/", "/monitor/", "/monitor/sv/", "/monitor/methods/", "/monitor/brief/", "/monitor/brief/sv/",
            "/daioe/", "/research/", "/people/", "/events/", "/news/", "/about/"]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        sm.append(f"<url><loc>{BASE}{u}</loc><changefreq>monthly</changefreq></url>")
    sm.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")
    # The one-pager is regenerated HERE, at the end of the build, because build() starts by
    # deleting OUT: a PDF written before it is silently wiped, which is exactly what happened
    # the first time. Generating it inside the build also means its "sheet generated" date is
    # always the date the site was last built, which is what the download promises. A failure
    # is reported but does not take the site down: a missing PDF is a broken link, a failed
    # build is no site at all.
    try:
        import subprocess
        for args in ([], ["--sv"]):
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_onepager.py")] + args,
                               capture_output=True, text=True)
            if r.returncode == 0:
                print("  " + (r.stdout.strip() or "built"))
                continue
            # build_onepager writes tectonic's OWN diagnostics to stderr, trimmed to the last
            # 3500 characters, and then raises SystemExit("tectonic failed"). Printing only
            # `stderr.splitlines()[-1]` therefore kept the two words and threw away the part
            # that says why. On 24 Aug 2026 the nightly refresh failed here on a runner where
            # `tectonic --version` had just printed 0.17.0 one step earlier, so the engine was
            # plainly present -- and the log held nothing but "tectonic failed", twice. The
            # cause could not be diagnosed from the run at all, only guessed at, which is the
            # opposite of what the line beneath it promises when it says "the message above
            # says why". Print the whole thing; a build log is not the place to be terse.
            print(f"  one-pager ({args[0] if args else '--en'}) FAILED, exit {r.returncode}:")
            for line in ((r.stderr.strip() or r.stdout.strip() or "(no output)").splitlines()):
                print(f"    | {line}")
    except Exception as e:                                    # noqa: BLE001
        print(f"  one-pager NOT built: {e}")
    # Whatever the generator managed, no sheet that existed before this build may be missing
    # after it. A stale sheet is a dated download; a deleted one is a 404 on the front page.
    for name, blob in carried.items():
        if not (OUT / name).exists():
            (OUT / name).write_bytes(blob)
            print(f"  {name}: NOT REGENERATED — kept the previous sheet. The message above "
                  f"says why; it is not necessarily a missing TeX engine, which is what this "
                  f"line used to assert without checking.")

    print(f"Built {len(PAGES)} pages + sitemap/robots/CNAME into {OUT}/")
    print(f"  papers: {paper_count()} · people: {sum(len(g['members']) for g in PEOPLE['groups'])}")

if __name__ == "__main__":
    build()
