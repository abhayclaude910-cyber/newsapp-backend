"""Fetch articles from every source.

RSS sources: one request each.  Google News sources: batched "site:a OR site:b" queries
so ~180 sources cost ~35 requests instead of 180 (avoids rate limits)."""
import calendar, email.utils, hashlib, html, re, time
from collections import defaultdict
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urlparse

import feedparser, requests

from . import config as C

TAG_RE = re.compile(r"<[^>]+>")
IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)", re.I)
WS_RE = re.compile(r"\s+")
# feed items that are not news stories
JUNK_RE = re.compile(r"^(video|watch|listen|podcast|quiz|crossword|horoscope|sudoku|wordle)\b[.:|-]?|"
                     r"news bulletin|newsletter|live updates?:?$|today's paper|in pictures:? (the )?week|"
                     r"puzzle|daily digest", re.I)


def clean(text, limit=400):
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    return WS_RE.sub(" ", text).strip()[:limit]


def host(url):
    h = urlparse(url if "//" in url else "https://" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


LONG_DATE_RE = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4}),? (\d{1,2}:\d{2})\s*(?:GMT)?\s*([+-])(\d{1,2}):?(\d{2})")


def entry_time(e):
    """Publish time, never in the future (a zone-less local time can read hours ahead)."""
    return min(_entry_time(e), int(time.time()))


def _entry_time(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    if t:
        return calendar.timegm(t)
    raw = e.get("published") or e.get("updated") or ""
    # dates feedparser can't read, e.g. "Thu, 03 Dec 2026 12:15:00" (no zone: taken as UTC)
    # or "Friday, October 30, 2026, 08:53 GMT +5:30"; an unread date must not make old news look new
    try:
        d = email.utils.parsedate_to_datetime(raw)
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    except (TypeError, ValueError, IndexError):
        pass
    m = LONG_DATE_RE.search(raw)
    if m:
        d = datetime.strptime(f"{m[1]} {m[2]}", "%B %d, %Y %H:%M").replace(tzinfo=timezone.utc)
        off = (int(m[4]) * 60 + int(m[5])) * (1 if m[3] == "+" else -1)
        return int(d.timestamp()) - off * 60
    return int(time.time())


def entry_image(e):
    for key in ("media_content", "media_thumbnail"):
        for m in e.get(key) or []:
            if m.get("url"):
                return m["url"]
    for enc in e.get("enclosures") or []:
        if str(enc.get("type", "")).startswith("image") and enc.get("href"):
            return enc["href"]
    raw = e.get("summary", "") + "".join(c.get("value", "") for c in e.get("content") or [])
    m = IMG_RE.search(raw)
    return m.group(1) if m else None


def get_feed(url):
    try:
        r = requests.get(url, headers={"User-Agent": C.UA}, timeout=C.TIMEOUT)
        if r.status_code != 200:
            return None
        return feedparser.parse(r.content)
    except Exception:  # noqa: BLE001
        return None


def make_article(src, e, title=None):
    link = e.get("link") or ""
    title = clean(title or e.get("title"), 300)
    if not link or not title or JUNK_RE.search(title):
        return None
    return {
        "id": hashlib.sha1(link.encode()).hexdigest()[:16],
        "source_id": src["id"],
        "title": title,
        "summary": clean(e.get("summary") or e.get("description")),
        "link": link,
        "image": entry_image(e),
        "published": entry_time(e),
        "lang": src.get("lang", "en"),
    }


def fetch_rss(src):
    feed = get_feed(src["feed_url"])
    if not feed:
        return src["id"], []
    out = [make_article(src, e) for e in feed.entries[:60]]
    return src["id"], [a for a in out if a]


def gnews_url(domains, lang, cc):
    q = " OR ".join(f"site:{d}" for d in domains) + " when:1d"
    return (f"https://news.google.com/rss/search?q={quote_plus(q)}"
            f"&hl={lang}-{cc}&gl={cc}&ceid={cc}:{lang}")


def _gn_entries(feed, by_host):
    """Google News entries -> articles, keeping only publishers we have rated (matched by <source url>)."""
    out = []
    for e in feed.entries:
        src_href = host((e.get("source") or {}).get("href", ""))
        if not src_href:
            continue
        src = by_host.get(src_href) or next(
            (s for h, s in by_host.items() if h.startswith(src_href) or src_href.endswith(h)), None)
        if not src:
            continue
        title = e.get("title", "")
        stitle = (e.get("source") or {}).get("title", "")
        if stitle and title.endswith(" - " + stitle):
            title = title[: -len(stitle) - 3]
        e = dict(e)
        e["summary"] = ""                     # GN summary is only the headline again
        a = make_article(src, e, title)
        if a:
            out.append(a)
    return out


def fetch_gnews_group(job):
    """job = (lang, cc, [sources]) -> articles mapped back to their source by <source url>."""
    lang, cc, srcs = job
    feed = get_feed(gnews_url([s["domain"] for s in srcs], lang, cc))
    if not feed:
        return [s["id"] for s in srcs], []
    return [s["id"] for s in srcs], _gn_entries(feed, {host(s["domain"]): s for s in srcs})


def load_sections():
    """sources/sections.csv: extra section feeds (sports, entertainment, local...) of rated outlets."""
    if not C.SECTIONS_CSV.exists():
        return []
    rows = []
    for line in C.SECTIONS_CSV.read_text(encoding="utf-8").splitlines()[1:]:
        sid, _, url = line.strip().partition(",")
        if sid and url:
            rows.append((sid, url.strip()))
    return rows


def extra_jobs(sources):
    """Google News topic + place feeds: whatever rated outlets publish there (sports, showbiz, local)."""
    jobs = [f"https://news.google.com/rss/headlines/section/topic/{t}?hl=en-{cc}&gl={cc}&ceid={cc}:en"
            for cc in C.GN_TOPIC_COUNTRIES for t in C.GN_TOPICS]
    for cc, q in C.GN_PLACES:
        jobs.append(f"https://news.google.com/rss/search?q={quote_plus(q + ' when:1d')}"
                    f"&hl=en-{cc}&gl={cc}&ceid={cc}:en")
    return jobs


def fetch_all(sources):
    rss = [s for s in sources if s["feed_type"] == "rss"]
    by_id = {s["id"]: s for s in sources}
    rss += [dict(by_id[sid], feed_url=url) for sid, url in load_sections() if sid in by_id]
    gn = [s for s in sources if s["feed_type"] == "gnews"]
    groups = defaultdict(list)
    for s in gn:
        groups[(s.get("lang") or "en", s.get("country") or "US")].append(s)
    jobs = []
    for (lang, cc), lst in groups.items():
        for i in range(0, len(lst), C.GNEWS_CHUNK):
            jobs.append((lang, cc, lst[i:i + C.GNEWS_CHUNK]))

    articles, ok_src = [], set()
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for sid, arts in ex.map(fetch_rss, rss):
            if arts:
                ok_src.add(sid)
            articles += arts
    with ThreadPoolExecutor(4) as ex:      # gentle on Google
        for _ids, arts in ex.map(fetch_gnews_group, jobs):
            ok_src.update(a["source_id"] for a in arts)
            articles += arts
    # Google News returns at most 100 items per query, so big outlets crowd small ones out of a
    # group: ask again one outlet at a time for every Google News source that came back empty.
    retry = [(s.get("lang") or "en", s.get("country") or "US", [s]) for s in gn if s["id"] not in ok_src]
    with ThreadPoolExecutor(4) as ex:
        for _ids, arts in ex.map(fetch_gnews_group, retry):
            ok_src.update(a["source_id"] for a in arts)
            articles += arts
    jobs += retry

    by_host = {host(s["domain"]): s for s in sources if s.get("domain")}
    extra = extra_jobs(sources)
    with ThreadPoolExecutor(4) as ex:
        for feed in ex.map(get_feed, extra):
            if feed:
                arts = _gn_entries(feed, by_host)
                ok_src.update(a["source_id"] for a in arts)
                articles += arts

    articles = list({a["id"]: a for a in articles}.values())
    cutoff = time.time() - C.ARTICLE_MAX_AGE_H * 3600
    fresh = [a for a in articles if a["published"] >= cutoff]
    stats = {"rss_sources": len(rss), "gnews_queries": len(jobs) + len(extra),
             "sources_with_items": len(ok_src), "articles": len(fresh)}
    return fresh, stats
