"""Find and test an RSS feed for every source in sources/*.csv.

For each source:
  1. use the rss column if given
  2. else read the homepage <link rel="alternate" ...rss/atom...>
  3. else try common feed paths (/feed, /rss, ...)
  4. else fall back to a Google News RSS "site:" search
Writes sources/sources_checked.csv and sources/sources.json, prints a short summary.

Run:  python tools/check_feeds.py
"""
import csv, json, re, sys, html
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, quote_plus

import requests

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
TIMEOUT = 12
COMMON = ["/feed", "/rss", "/rss.xml", "/feed.xml", "/index.xml", "/feeds/all.rss",
          "/arc/outboundfeeds/rss/", "/feed/", "/rss/", "/news/rss.xml"]
# rated country -> its region code; bias is required only when a source is in its home region
RATED = {"US": "us", "GB": "uk", "CA": "ca", "AU": "au", "IN": "in"}
OWNER_TYPES = {"corporate", "conglomerate", "private_equity", "telecom", "billionaire",
               "independent", "nonprofit", "cooperative", "public", "state", "official"}
LINK_RE =re.compile(r"<link[^>]+>", re.I)


def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=TIMEOUT, allow_redirects=True)
        return r.status_code, r.text, r.url
    except Exception as e:  # noqa: BLE001
        return 0, str(e)[:80], url


def count_items(text):
    head = text[:3000].lower()
    if not ("<rss" in head or "<feed" in head or "<rdf" in head or "<?xml" in head):
        return 0
    return len(re.findall(r"<item[\s>]|<entry[\s>]", text, re.I))


def test_feed(url):
    code, text, _ = get(url)
    return count_items(text) if code == 200 else 0


def discover(domain):
    base = "https://" + domain.rstrip("/")
    code, text, final = get(base)
    if code == 200:
        for tag in LINK_RE.findall(text):
            t = tag.lower()
            if "alternate" in t and ("rss" in t or "atom" in t):
                m = re.search(r'href=["\']([^"\']+)', tag, re.I)
                if m:
                    url = urljoin(final, html.unescape(m.group(1)))
                    n = test_feed(url)
                    if n:
                        return url, n
    for p in COMMON:
        url = base + p
        n = test_feed(url)
        if n:
            return url, n
    return None, 0


def gnews(row):
    lang = row["lang"] or "en"
    cc = row["country"] or "US"
    q = quote_plus(f"site:{row['domain']} when:2d")
    return f"https://news.google.com/rss/search?q={q}&hl={lang}-{cc}&gl={cc}&ceid={cc}:{lang}"


def check(row):
    url, n, kind = row.get("rss", "").strip(), 0, "rss"
    if url:
        n = test_feed(url)
    if not n:
        url, n = discover(row["domain"])
    if not n:
        url, kind = gnews(row), "gnews"
        n = test_feed(url)
    row.update(feed_url=url or "", feed_type=kind, items=n,
               status="ok" if n else "dead")
    return row


def slug(domain):
    return re.sub(r"[^a-z0-9]+", "_", domain.lower().replace("www.", "")).strip("_")


def main():
    rows = []
    for f in sorted(SRC.glob("*.csv")):
        if f.name == "sources_checked.csv":
            continue
        with f.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                r["file"] = f.name
                r["id"] = slug(r["domain"])
                rows.append(r)

    # data checks
    seen, problems = set(), []
    for r in rows:
        if r["id"] in seen:
            problems.append(f"duplicate: {r['domain']}")
        seen.add(r["id"])
        r["kind"] = "primary" if r["owner_type"] == "official" else "news"
        home = RATED.get(r["country"])
        if (r["kind"] == "news" and home and home in r["regions"].split(";")
                and r["bias"] == "-"):
            problems.append(f"no bias (rated country): {r['name']}")
        if r["bias"] not in {"FL", "L", "LL", "C", "LR", "R", "FR", "-"}:
            problems.append(f"bad bias {r['bias']}: {r['name']}")
        if r["fact"] not in {"VH", "H", "M", "L", "VL"}:
            problems.append(f"bad fact {r['fact']}: {r['name']}")
        if r["owner_type"] not in OWNER_TYPES:
            problems.append(f"bad owner_type {r['owner_type']}: {r['name']}")

    only = sys.argv[1] if len(sys.argv) > 1 else None
    todo = [r for r in rows if not only or only in r["domain"]]
    with ThreadPoolExecutor(max_workers=20) as ex:
        done = list(ex.map(check, todo))
    for r in done:  # one slow retry for failures (rate limits, timeouts)
        if r["status"] == "dead":
            check(r)

    cols = ["id", "kind", "name", "domain", "country", "regions", "lang", "bias", "fact",
            "owner_type", "owner", "paywall", "feed_type", "feed_url", "items", "status", "file"]
    with (SRC / "sources_checked.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(done)
    live = [{k: r[k] for k in cols if k not in ("items", "status", "file")}
            for r in done if r["status"] == "ok"]
    for r in live:
        r["regions"] = r["regions"].split(";")
        r["paywall"] = r["paywall"] == "Y"
    (SRC / "sources.json").write_text(json.dumps(live, ensure_ascii=False, indent=1),
                                      encoding="utf-8")

    rss = sum(r["feed_type"] == "rss" and r["status"] == "ok" for r in done)
    gn = sum(r["feed_type"] == "gnews" and r["status"] == "ok" for r in done)
    dead = [r["name"] for r in done if r["status"] == "dead"]
    print(f"sources: {len(done)}  rss: {rss}  google-news fallback: {gn}  dead: {len(dead)}")
    for d in dead:
        print("  DEAD", d)
    for p in problems:
        print("  CHECK", p)


if __name__ == "__main__":
    main()
