#!/usr/bin/env python3
"""
Somaliland – UAE – Israel Relations Scraper
-------------------------------------------
Collects news from RSS feeds (Google News queries + regional outlets),
keeps items that touch at least two of the three actors (or Berbera /
recognition keywords), tags each item by dyad, event type and a
cooperation/conflict score, and merges results into ../data/events.json.

Usage:
    pip install feedparser
    python scraper.py                 # fetch live feeds
    python scraper.py --fixture f.xml # parse a local RSS file (testing)

Runs daily on GitHub Actions (see .github/workflows/scrape.yml).
"""
import argparse, hashlib, json, os, re, sys, time
from datetime import datetime, timezone
from urllib.parse import quote_plus

try:
    import feedparser
except ImportError:
    sys.exit("Install feedparser first:  pip install feedparser")

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data", "events.json")

# ---------------------------------------------------------------- sources
GN = "https://news.google.com/rss/search?hl=en&gl=US&ceid=US:en&q="
QUERIES = [
    "Somaliland Israel", "Somaliland UAE", "Somaliland Emirates",
    "Berbera port", "Berbera base", "Somaliland recognition",
    "Somaliland Abraham Accords", "Hargeisa Abu Dhabi", "Hargeisa Israel",
    "DP World Berbera", "Israel UAE Red Sea", "Somalia UAE agreements",
]
FEEDS = [GN + quote_plus(q) for q in QUERIES] + [
    "https://www.hiiraan.com/rss/news.xml",
    "https://www.garoweonline.com/en/rss",
    "https://www.timesofisrael.com/feed/",
    "https://www.middleeasteye.net/rss",
    "https://www.aljazeera.com/xml/rss/all.xml",
    "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml",
]

# ---------------------------------------------------------------- tagging
ACTORS = {
    "SL":  r"somaliland|hargeisa|hargeysa|berbera|cirro|abdirahman (mohamed )?abdullahi|irro",
    "UAE": r"\buae\b|emirat|abu dhabi|dubai|dp world|\bmbz\b|bin zayed",
    "IL":  r"israel|netanyahu|sa'?ar|jerusalem|tel aviv|\bidf\b|mossad|lotem",
}
OTHERS = {
    "Somalia(FGS)": r"mogadishu|\bsomalia\b|somalia's|hassan sheikh|\bfgs\b|somali (president|government|deputy|prime|pm|cabinet|minister|parliament|foreign|federal|senate|mps?)\b",
    "Djibouti": r"djibouti",
    "Arab League/OIC": r"arab league|\boic\b|organi[sz]ation of islamic|\bgcc\b|gulf cooperation|arab,? (and )?islamic|arab states|muslim(-majority)? (world|nations|countries|states)",
    "International": r"world leaders|international community|security council|\bun\b|united nations|african (regional|states|nations)|\d+ (countries|states|nations)",
    "China": r"china|chinese|beijing",
    "Iran": r"\biran",
    "Ethiopia": r"ethiopia|abiy",
    "Houthis": r"houthi|ansar allah",
    "USA": r"\bu\.?s\.?\b|united states|washington|trump|pentagon|africom",
    "Turkey": r"turk(ey|iye|iye)|ankara|erdogan",
    "Egypt": r"egypt|cairo|sisi",
    "Saudi": r"saudi|riyadh",
    "AU/IGAD": r"african union|\bau\b|igad",
}
TYPES = {
    "recognition": r"recogni[sz]|recognition|sovereign|abraham accords|statehood|independence",
    "diplomatic":  r"embassy|ambassador|visit|summit|talks|delegation|liaison|minister",
    "military":    r"military|base|airfield|runway|drone|troops|naval|defen[cs]e|security|satellite",
    "economic":    r"port|invest|trade|corridor|dp world|solar|airport|concession|aid|loan|export",
    "condemnation":r"condemn|reject|protest|violat|unlawful|cancel|expel|annul|sanction",
    "threat":      r"threat|attack|strike|missile|warn|target",
}
# crude cooperation(+)/conflict(-) lexicon, Goldstein-style
COOP = {r"agree|sign|partnership|cooperat|invest|open(s|ed)? embassy|recogni[sz]e[sd]?\b|welcome|support": 2,
        r"visit|talks|meet": 1}
CONF = {r"condemn|reject|violat|unlawful|protest": -2,
        r"cancel|expel|sever|annul|suspend": -3,
        r"threaten|attack|strike|missile|targets?\b": -4}

PRESSURE = {"Somalia(FGS)", "AU/IGAD", "Egypt", "Turkey", "Saudi", "Houthis",
            "Djibouti", "Arab League/OIC", "International", "China", "Iran"}

def find(patterns, text):
    return [k for k, p in patterns.items() if re.search(p, text, re.I)]

def score(text):
    s = 0
    for p, w in {**COOP, **CONF}.items():
        if re.search(p, text, re.I):
            s += w
    return max(-10, min(10, s))

def dyads(actors):
    out = []
    pairs = [("SL", "UAE"), ("SL", "IL"), ("UAE", "IL")]
    for a, b in pairs:
        if a in actors and b in actors:
            out.append(f"{a}-{b}")
    if len(actors) == 3:
        out.append("TRI")
    return out

def parse_date(e):
    for k in ("published_parsed", "updated_parsed"):
        t = e.get(k)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc).date().isoformat()
    return datetime.now(timezone.utc).date().isoformat()

def process(entry):
    title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
    summary = re.sub("<[^>]+>", " ", entry.get("summary", ""))
    text = f"{title} {summary}"
    actors = find(ACTORS, text)
    # keep if ≥2 of the three actors, or Somaliland + a relevant type
    if len(actors) < 2 and not ("SL" in actors and find({"r": TYPES["recognition"]}, text)):
        return None
    others = find(OTHERS, text)
    types = find(TYPES, text) or ["other"]
    sc = score(text)
    # Condemnations and threats from outside the triangle (Mogadishu, AU, Arab League,
    # Houthis, Djibouti, China...) are pressure ON the triangle, not hostility BETWEEN
    # Somaliland, the UAE and Israel: record them, don't let them lower the index.
    if sc < 0 and set(others) & PRESSURE:
        types.append("external-pressure"); sc = 0
    link = entry.get("link", "")
    src = (entry.get("source") or {}).get("title") or re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", link)
    return {
        "id": hashlib.sha1((title.lower() + link).encode()).hexdigest()[:12],
        "date": parse_date(entry),
        "title": title,
        "source": src,
        "url": link,
        "actors": actors,
        "others": others,
        "dyads": dyads(actors) or ["SL-only"],
        "types": types,
        "score": sc,
        "origin": "scraped",
    }

def norm_title(t):
    t = re.sub(r"\s+[-|–]\s+[^-|–]{2,60}$", "", t)          # drop " - Outlet" suffix
    return set(w for w in re.findall(r"[a-z']+", t.lower()) if len(w) > 3)

def is_dup(ev, recent):
    w = norm_title(ev["title"])
    for r in recent:
        if abs((datetime.fromisoformat(r["date"]) - datetime.fromisoformat(ev["date"])).days) > 3:
            continue
        rw = norm_title(r["title"])
        if w and rw and len(w & rw) / len(w | rw) >= 0.55:
            return True
    return False

def rescore(db):
    """Re-tag stored scraped events with the current rules (titles only)."""
    for e in db["events"]:
        if e.get("origin") != "scraped":
            continue
        new = process({"title": e["title"], "link": e["url"], "summary": "",
                       "source": {"title": e["source"]}})
        if new:
            for k in ("actors", "others", "dyads", "types", "score"):
                e[k] = new[k]
    return db

def load_existing():
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            return json.load(f)
    return {"updated": None, "events": []}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="local RSS/Atom file to parse instead of live feeds")
    ap.add_argument("--max-age-days", type=int, default=400)
    ap.add_argument("--rescore", action="store_true", help="re-tag stored events with current rules and drop near-duplicates")
    args = ap.parse_args()

    feeds = [args.fixture] if args.fixture else FEEDS
    db = load_existing()
    if args.rescore:
        db = rescore(db)
        kept = []
        for e in sorted(db["events"], key=lambda e: e["date"]):
            if e.get("origin") == "scraped" and is_dup(e, [k for k in kept[-300:]]):
                continue
            kept.append(e)
        print(f"rescored; removed {len(db['events']) - len(kept)} near-duplicates")
        db["events"] = kept
        feeds = []
    seen = {e["id"] for e in db["events"]}
    titles = {e["title"].lower()[:80] for e in db["events"]}
    new = 0
    for url in feeds:
        try:
            d = feedparser.parse(url, agent="Mozilla/5.0 (relations-scraper)")
        except Exception as ex:  # keep going on a bad feed
            print(f"! {url}: {ex}", file=sys.stderr)
            continue
        for e in d.entries:
            ev = process(e)
            if not ev or ev["id"] in seen or ev["title"].lower()[:80] in titles:
                continue
            if is_dup(ev, db["events"][-400:] + [x for x in db["events"] if x.get("origin") == "scraped"][:400]):
                continue
            age = (datetime.now(timezone.utc).date() - datetime.fromisoformat(ev["date"]).date()).days
            if age > args.max_age_days:
                continue
            db["events"].append(ev); seen.add(ev["id"]); titles.add(ev["title"].lower()[:80]); new += 1
        if not args.fixture:
            time.sleep(1)

    db["events"].sort(key=lambda e: e["date"], reverse=True)
    db["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    print(f"{new} new events · {len(db['events'])} total → {os.path.relpath(OUT)}")

if __name__ == "__main__":
    main()
