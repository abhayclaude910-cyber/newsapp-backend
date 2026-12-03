"""Turn stories into the JSON files the app reads.

out/meta.json                      run time, counts
out/sources.json                   source table (bias, factuality, owner...)
out/feed/<region>.json             top stories for a region (cards)
out/blindspot/<region>.json        one-sided stories for a region
out/story/<id>.json                full story (all articles + breakdowns)
"""
import json, math, re, shutil, time
from collections import Counter, defaultdict

import numpy as np

from . import config as C
from .cluster import title_words
from .fetch import JUNK_RE
from .places import STATES, story_states
from .store import from_blob

CATEGORIES = {
    "politics": r"elect|vote|senat|congress|parliament|minister|president|government|party|campaign|"
                r"lawmaker|policy|trump|biden|modi|starmer|carney|albanese|democrat|republican|labour|tory",
    "world": r"wars?\b|warfare|ukrain|russia|gaza|israel|iran|china|nato|united nations|\bun\b|summit|troops|missile|"
             r"strike|ceasefire|diplomat|sanction",
    "business": r"market|stock|shares|econom|inflation|bank|trade|tariff|company|profit|earnings|ceo|"
                r"invest|oil price|gdp|jobs report|merger",
    "tech": r"\bai\b|artificial intelligence|tech|software|apple|google|microsoft|nvidia|openai|chip|"
            r"cyber|app\b|startup|robot",
    "science": r"scien|space|nasa|climate|study|research|planet|species|physics",
    "health": r"health|hospital|disease|virus|vaccine|cancer|medic|drug|covid|outbreak",
    "sports": r"football|soccer|cricket|nba|nfl|tennis|olympic|league|cup\b|match|goal|coach|"
              r"championship|f1|grand prix",
    "entertainment": r"film|movie|music|actor|actress|singer|album|oscar|netflix|celebrity|tv show|dies at",
}
CAT_RE = {k: re.compile(rf"\b(?:{v})", re.I) for k, v in CATEGORIES.items()}
# headlines that make bad story titles
WEAK_TITLE = re.compile(r"\?|^(share|watch|live|opinion|letters?|podcast|quiz|why|how|what|"
                        r"\d+ (things|lessons|ways))\b|\b(live updates|explained)\b", re.I)


def load_sources():
    return {s["id"]: s for s in json.loads(C.SOURCES_JSON.read_text(encoding="utf-8"))}


def category(titles):
    text = " ".join(titles)
    scores = {k: len(r.findall(text)) for k, r in CAT_RE.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "general"


def side(bias):
    return "left" if bias in C.LEFT else "right" if bias in C.RIGHT else "center" if bias == "C" else None


def coverage(srcs):
    """bias split over rated, distinct news sources."""
    sides = Counter(side(s["bias"]) for s in srcs if s["kind"] == "news")
    sides.pop(None, None)
    rated = sum(sides.values())
    if rated == 0:
        return None
    pct = {k: round(100 * sides.get(k, 0) / rated) for k in ("left", "center", "right")}
    l, c, r = pct["left"], pct["center"], pct["right"]
    if rated < 3:
        label = None
    elif l >= 60:
        label = "Mostly Left-leaning coverage"
    elif r >= 60:
        label = "Mostly Right-leaning coverage"
    elif c >= 50:
        label = "More Center"
    elif c < 20 and l >= 30 and r >= 30:
        label = "Weaker Center"
    elif abs(l - r) <= 15:
        label = "Balanced"
    else:
        label = "Leans Left" if l > r else "Leans Right"
    blind = None
    if rated >= 4:
        if l <= 10 and r >= 40:
            blind = "left"      # the Left isn't covering this
        elif r <= 10 and l >= 40:
            blind = "right"
    return {"pct": pct, "rated": rated, "label": label, "blindspot": blind}


def pick_lead(arts, srcs_by_id, lang):
    """Headline: news source, story language, not a question/opinion/listicle,
    high factuality, closest to the story centre."""
    rank = {"VH": 3, "H": 2, "M": 1}
    cent = from_blob(arts[0]["centroid"])
    def key(a):
        s = srcs_by_id[a["source_id"]]
        centrality = float(from_blob(a["vec"]) @ cent) if a["vec"] else 0.0
        return (s["kind"] == "news", a["lang"] == lang, not WEAK_TITLE.search(a["title"]),
                rank.get(s["fact"], 0) >= 2, round(centrality, 2), len(a["summary"] or ""))
    return max(arts, key=key)


def story_regions(srcs):
    regs = Counter(r for s in srcs for r in s["regions"])
    countries = {s["country"] for s in srcs}
    out = {r for r, n in regs.items() if n >= 1}
    if len(countries) >= 3 or regs.get("global", 0) >= 2:
        out.add("global")
    return sorted(out)


def coherent(arts):
    """Drop articles that share no key word with the story's common words (fixes old over-merged
    groups such as an India parliament bill inside a US 'House passes Epstein bill' story)."""
    if len(arts) < 4:
        return arts
    sets = [title_words(a["title"]) for a in arts]
    cnt = Counter(w for ws in sets for w in ws)
    core = {w for w, n in cnt.items() if n >= max(2, 0.2 * len(arts))}
    if not core:
        return arts
    keep = [a for a, ws in zip(arts, sets) if ws & core]
    return keep if len(keep) >= 2 else arts


def build(db, sources):
    now = int(time.time())
    rows = db.execute("SELECT a.*, s.updated AS s_updated, s.centroid FROM articles a "
                      "JOIN stories s ON s.id = a.story_id WHERE s.updated > ?",
                      (now - C.FEED_MAX_AGE_H * 3600,)).fetchall()
    by_story = defaultdict(list)
    for r in rows:
        if r["source_id"] in sources and not JUNK_RE.search(r["title"]):
            by_story[r["story_id"]].append(dict(r))

    stories = []
    for sid, arts in by_story.items():
        arts = coherent(arts)
        src_ids = list(dict.fromkeys(a["source_id"] for a in sorted(arts, key=lambda a: a["published"])))
        srcs = [sources[i] for i in src_ids]
        news = [s for s in srcs if s["kind"] == "news"]
        if not news:
            continue          # one source: kept for search only (out/index.json), never in feeds
        lang = Counter(a["lang"] for a in arts).most_common(1)[0][0]
        lead = pick_lead(arts, sources, lang)
        image = lead["image"] or next((a["image"] for a in arts if a["image"]), None)
        cov = coverage(srcs)
        n = len(news)
        first = min(a["published"] for a in arts)
        last = max(a["published"] for a in arts)
        age_h = (now - last) / 3600
        countries = sorted({s["country"] for s in news})
        # fresh updates keep a story up, but an old story slowly gives way to new ones
        decay = math.exp(-age_h / 18) * math.exp(-(now - first) / 3600 / 48)
        score = math.log2(1 + n) * (1 + 0.15 * min(len(countries), 6)) * decay
        reg_n = Counter(r for x in news for r in x["regions"])
        stories.append({
            "id": sid,
            "title": lead["title"],
            "summary": lead["summary"],
            "image": image,
            "category": category([a["title"] for a in arts]),
            "lang": lang,
            "first_seen": first,
            "updated": last,
            "sources": n,
            "primary": len(srcs) - n,
            "countries": countries,
            "coverage": cov,
            "logos": [s["domain"] for s in news[:4]],
            "areas": story_states(f'{lead["title"]} {lead["summary"] or ""}', [a["title"] for a in arts])
                     if "US" in countries else [],
            "regions": story_regions(news),
            "score": round(score, 4),
            # region rank = how many of that region's sources cover it x how local it is
            "_reg_score": {r: math.log2(1 + k) * math.sqrt(k / n) * decay
                           for r, k in reg_n.items()
                           if k >= 2 or k / n >= 0.5},
            "_reg_n": dict(reg_n),
            "_single": n < 2,
            "_arts": arts,
            "_srcs": srcs,
        })
    stories.sort(key=lambda s: -s["score"])
    return stories


def card(s):
    c = {k: v for k, v in s.items() if not k.startswith("_") and k != "regions"}
    c["areas"] = checked_areas(c.get("areas") or [], c.get("place"))
    return c


def checked_areas(areas, place):
    """The AI's place wins over word matching: a story placed outside the US has no US state,
    and one placed in a US state keeps only that state."""
    if not isinstance(place, dict) or not place.get("country"):
        return areas
    if place["country"] != "US":
        return []
    named = [x for x in (place.get("region"), place.get("name")) if x in STATES]
    return named[:1] or areas


def index_card(s):
    """Small card for search: enough to list and match (title, summary, topics, place, areas)."""
    c = card(s)
    c["summary"] = (c.get("summary") or "")[:140]
    for k in ("countries", "primary", "lang", "score_reg"):
        c.pop(k, None)
    c["logos"] = c.get("logos", [])[:3]
    if c.get("coverage"):
        c["coverage"] = {"pct": c["coverage"]["pct"], "label": c["coverage"]["label"]}
    return c


def detail(s, sources):
    arts = sorted(s["_arts"], key=lambda a: -a["published"])
    srcs = s["_srcs"]
    news = [x for x in srcs if x["kind"] == "news"]
    bias7 = defaultdict(list)
    for x in news:
        if x["bias"] != "-":
            bias7[x["bias"]].append(x["id"])
    d = card(s)
    d.update({
        "bias7": {k: bias7.get(k, []) for k in ["FL", "L", "LL", "C", "LR", "R", "FR"]},
        "factuality": dict(Counter(x["fact"] for x in news)),
        "ownership": dict(Counter(x["owner_type"] for x in news)),
        "local_vs_intl": dict(Counter(x["country"] for x in news).most_common(8)),
        "both_sides": (s.get("_sides") or {}).get("both_sides"),       # Pro
        "disagree": (s.get("_sides") or {}).get("disagree", []),       # Pro
        "timeline": s.get("_timeline", []),                            # Pro
        "articles": [{
            "source_id": a["source_id"], "title": a["title"], "summary": a["summary"],
            "link": a["link"], "image": a["image"], "published": a["published"],
            "primary": sources[a["source_id"]]["kind"] == "primary",
        } for a in arts],
    })
    return d


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def select_feeds(stories):
    """region -> feed stories, and 'blind:<region>' -> one-sided stories."""
    feeds = {}
    stories = [s for s in stories if not s["_single"]]
    for reg in C.REGIONS:
        # Global is English-first; regional feeds keep local-language stories
        if reg == "global":
            pool = [s for s in stories if "global" in s["regions"] and s["lang"] == "en"]
        else:   # ranked by how much this region's own media covers it
            pool = sorted((s for s in stories if reg in s["_reg_score"]),
                          key=lambda s: -s["_reg_score"][reg])
        feeds[reg] = pool[: C.FEED_SIZE]
        feeds["blind:" + reg] = [s for s in pool if s["coverage"] and s["coverage"]["blindspot"]][:30]
    return feeds


def write_all(stories, sources, run_stats, feeds, recaps):
    out = C.OUT_DIR
    if out.exists():
        shutil.rmtree(out)
    used = {}
    for key, lst in feeds.items():
        folder, reg = ("blindspot", key[6:]) if key.startswith("blind:") else ("feed", key)
        write_json(out / folder / f"{reg}.json", [card(s) for s in lst])
        used.update((s["id"], s) for s in lst)
    for s in used.values():
        write_json(out / "story" / f"{s['id']}.json", detail(s, sources))
    for reg, rc in recaps.items():
        rc = dict(rc)
        rc["items"] = [dict(i, **card(used[i["id"]])) for i in rc["items"] if i["id"] in used]
        write_json(out / "recap" / f"{reg}.json", rc)
    # search index: the newest/biggest stories of every region, not only the feed ones
    index = list({s["id"]: s for s in list(used.values()) + stories[: C.INDEX_SIZE]}.values())
    for s in index:
        if s["id"] not in used:
            used[s["id"]] = s
            write_json(out / "story" / f"{s['id']}.json", detail(s, sources))
    write_json(out / "index.json", [index_card(s) for s in sorted(index, key=lambda s: -s["updated"])])
    write_json(out / "sources.json", list(sources.values()))
    meta = {"generated": int(time.time()), "stories": len(stories), "written": len(used),
            "recaps": sorted(recaps), **run_stats}
    write_json(out / "meta.json", meta)
    return meta
