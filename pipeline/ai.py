"""AI layer: three passes, all cached in the db so a story is only sent again when it grows.

basics  (every story that reaches a feed): neutral title, summary, category, topics, place
sides   (stories covered by both Left and Right): explain both sides + where sources disagree
recap   (once a day per region): 8-story daily recap with key points + major omission

Only headlines + short RSS snippets are sent, never full articles. Settings come from
config.AI_DEFAULTS, overridden by state/ai_config.json (later: Firebase server Remote Config)."""
import json, time

from . import config as C
from .llm import LLM

CATS = ["world", "politics", "business", "tech", "science", "health", "sports",
        "entertainment", "climate", "general"]

SYSTEM = ("You are a careful, neutral news editor. Use ONLY the headlines and snippets given. "
          "Never add names, numbers or facts that are not in them. No opinions, no loaded words, "
          "no source names in titles. Reply with JSON only.")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_basic(story_id TEXT PRIMARY KEY, data TEXT, n INTEGER, at INTEGER,
  first_seen INTEGER);
CREATE TABLE IF NOT EXISTS ai_sides(story_id TEXT PRIMARY KEY, data TEXT, n INTEGER, at INTEGER);
CREATE TABLE IF NOT EXISTS ai_recap(region TEXT PRIMARY KEY, data TEXT, at INTEGER);
"""


def settings():
    s = dict(C.AI_DEFAULTS)
    p = C.STATE_DIR / "ai_config.json"
    if p.exists():
        s.update(json.loads(p.read_text(encoding="utf-8")))
    return s


# ---------------------------------------------------------------- input text
def side_of(src):
    b = src["bias"]
    return "LEFT" if b in C.LEFT else "RIGHT" if b in C.RIGHT else "CENTER" if b == "C" else "OTHER"


def headlines(story, sources, limit=12):
    seen, out = set(), []
    for a in sorted(story["_arts"], key=lambda a: -(a["sim"] or 0)):
        if a["source_id"] in seen:
            continue
        seen.add(a["source_id"])
        out.append((a, sources[a["source_id"]]))
        if len(out) >= limit:
            break
    return out


def basic_block(s, sources):
    lines = [f"### id={s['id']} lang={s['lang']} sources={s['sources']}"]
    hs = headlines(s, sources)
    lines += [f"- {a['title']}" for a, _ in hs]
    for a, _ in [x for x in hs if x[0]["summary"]][:3]:
        lines.append(f"snippet: {a['summary'][:260]}")
    return "\n".join(lines)


def sides_block(s, sources):
    groups = {"LEFT": [], "CENTER": [], "RIGHT": []}
    for a, src in headlines(s, sources, limit=40):
        g = side_of(src)
        if g in groups and len(groups[g]) < 5:
            groups[g].append(f"- {a['title']}" + (f" — {a['summary'][:140]}" if a["summary"] else ""))
    body = "\n".join(f"{k}:\n" + "\n".join(v) for k, v in groups.items() if v)
    return f"### id={s['id']}\n{body}"


def recap_block(s, sources):
    lines = [f"### id={s['id']} title={s['title']}", f"summary: {s['summary'][:300]}"]
    for a, src in headlines(s, sources, limit=10):
        if a["summary"]:
            lines.append(f"- [{side_of(src)}] {a['title']} — {a['summary'][:160]}")
    return "\n".join(lines[:9])


# ---------------------------------------------------------------- prompts
BASIC_PROMPT = """For each story below write:
- title: neutral headline in sentence case, max 90 characters, no clickbait, no question marks
- summary: 2-3 factual sentences, max 330 characters
- category: one of {cats}
- topics: 1-3 short tags people would follow, most specific first (e.g. "Iran War", "Warren Buffett", "US Politics")
- place: {{"country": ISO-2 code or null, "region": state/province or null, "name": city or null}} where it happened
Write title and summary in the story's lang. Return {{"stories":[{{"id":..., "title":..., "summary":...,
"category":..., "topics":[...], "place":{{...}}}}]}}

{blocks}"""

SIDES_PROMPT = """Each story lists headlines from LEFT, CENTER and RIGHT leaning outlets.
For each story return:
- both_sides: {{"left": how left-leaning outlets frame it (1-2 sentences), "right": same for right-leaning,
  "common": facts all sides report (1 sentence)}}
- disagree: up to 3 {{"point": short topic, "left": what left-leaning outlets stress,
  "right": what right-leaning outlets stress}}. Only real differences visible in the text;
  return [] if the coverage does not differ.
Return {{"stories":[{{"id":..., "both_sides":{{...}}, "disagree":[...]}}]}}

{blocks}"""

RECAP_PROMPT = """Write today's news recap for the {region} edition from the stories below.
For each story return:
- points: 2-3 items {{"lead": 2-5 word bold lead-in, "text": 1-2 sentences}}
- omission: {{"title": short, "text": 1-2 sentences}} for a relevant fact that appears in only a
  few of the snippets and most coverage left out, or null if there is none
Return {{"stories":[{{"id":..., "points":[...], "omission":...}}]}}

{blocks}"""


def chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]


def _safe(fn, what, default):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        print(f"  AI {what} failed: {type(e).__name__}: {e}"[:300])
        return default


def by_id(result):
    """{id: item} from {"stories": [...]}; also takes a bare list (models sometimes drop the wrapper)."""
    if isinstance(result, dict):
        items = result.get("stories", [])
    elif isinstance(result, list):
        items = result
    else:
        items = []
    return {str(x.get("id")): x for x in items if isinstance(x, dict)}


# ---------------------------------------------------------------- passes
def run_basics(db, llm, s, todo, sources, now):
    done = 0
    for batch in chunks(todo, s["batch_basic"]):
        if llm.requests >= s["max_requests_per_run"]:
            break
        res = by_id(llm.json(SYSTEM, BASIC_PROMPT.format(
            cats=", ".join(CATS), blocks="\n\n".join(basic_block(x, sources) for x in batch))))
        for x in batch:
            r = res.get(x["id"])
            if not r or not r.get("title"):
                continue
            data = {"title": str(r["title"])[:120], "summary": str(r.get("summary", ""))[:420],
                    "category": r.get("category") if r.get("category") in CATS else x["category"],
                    "topics": [str(t)[:40] for t in (r.get("topics") or [])][:3],
                    "place": r.get("place") if isinstance(r.get("place"), dict) else None}
            db.execute("INSERT OR REPLACE INTO ai_basic VALUES(?,?,?,?,?)",
                       (x["id"], json.dumps(data, ensure_ascii=False), x["sources"], now, x["first_seen"]))
            done += 1
        db.commit()
    return done


def run_sides(db, llm, s, todo, sources, now):
    done = 0
    for batch in chunks(todo, s["batch_sides"]):
        if llm.requests >= s["max_requests_per_run"]:
            break
        res = by_id(llm.json(SYSTEM, SIDES_PROMPT.format(
            blocks="\n\n".join(sides_block(x, sources) for x in batch))))
        for x in batch:
            r = res.get(x["id"])
            if not r or not isinstance(r.get("both_sides"), dict):
                continue
            data = {"both_sides": r["both_sides"],
                    "disagree": [d for d in (r.get("disagree") or []) if isinstance(d, dict)][:3]}
            db.execute("INSERT OR REPLACE INTO ai_sides VALUES(?,?,?,?)",
                       (x["id"], json.dumps(data, ensure_ascii=False), x["coverage"]["rated"], now))
            done += 1
        db.commit()
    return done


def run_recap(db, llm, s, feeds, sources, now):
    made = []
    last = {r[0]: r[1] for r in db.execute("SELECT region, at FROM ai_recap")}
    for reg in s["recap_regions"]:
        if llm.requests >= s["max_requests_per_run"]:
            break
        if now - last.get(reg, 0) < s["recap_hours"] * 3600:
            continue
        top = [x for x in feeds.get(reg, []) if now - x["updated"] < 30 * 3600][:8]
        if len(top) < 5:
            continue
        res = by_id(llm.json(SYSTEM, RECAP_PROMPT.format(
            region=reg, blocks="\n\n".join(recap_block(x, sources) for x in top))))
        items = []
        for x in top:
            r = res.get(x["id"])
            if r and r.get("points"):
                items.append({"id": x["id"], "points": r["points"][:3],
                              "omission": r.get("omission") if isinstance(r.get("omission"), dict) else None})
        if len(items) >= 5:
            db.execute("INSERT OR REPLACE INTO ai_recap VALUES(?,?,?)",
                       (reg, json.dumps({"generated": now, "items": items}, ensure_ascii=False), now))
            db.commit()
            made.append(reg)
    return made


# ---------------------------------------------------------------- entry
def enrich(db, stories, feeds, sources):
    """Fill AI fields on story dicts (in place). Returns usage stats."""
    s = settings()
    db.executescript(SCHEMA)
    now = int(time.time())
    stats = {"ai_enabled": s["enabled"]}
    used = {x["id"]: x for lst in feeds.values() for x in lst}
    ranked = sorted(used.values(), key=lambda x: -x["score"])

    if s["enabled"]:
        llm = LLM(s)
        have = {r[0]: (r[1], r[2]) for r in db.execute("SELECT story_id, n, at FROM ai_basic")}
        todo = [x for x in ranked if x["id"] not in have or (
            x["sources"] >= max(have[x["id"]][0] * 1.5, have[x["id"]][0] + 3)
            and now - have[x["id"]][1] > 2 * 3600)]
        # one bad AI answer must never stop a run (the feeds still have to be published)
        if s.get("basics", True):
            stats["basics_new"] = _safe(lambda: run_basics(db, llm, s, todo, sources, now), "basics", 0)

        if s["recap"]:
            stats["recaps_made"] = _safe(lambda: run_recap(db, llm, s, feeds, sources, now), "recap", [])

        if s["sides"]:
            have = {r[0]: r[1] for r in db.execute("SELECT story_id, n FROM ai_sides")}
            cands = [x for x in ranked if x["coverage"] and x["coverage"]["rated"] >= s["sides_min_rated"]
                     and x["category"] in s["sides_categories"]
                     and x["coverage"]["pct"]["left"] > 0 and x["coverage"]["pct"]["right"] > 0][: s["sides_top"]]
            todo = [x for x in cands if x["id"] not in have
                    or x["coverage"]["rated"] >= have[x["id"]] * 1.5]
            stats["sides_new"] = _safe(lambda: run_sides(db, llm, s, todo, sources, now), "sides", 0)
        stats["ai_usage"] = llm.usage

    attach(db, list(used.values()), now)
    return stats


def attach(db, stories, now):
    import numpy as np
    from .store import from_blob
    cents = {r[0]: from_blob(r[1]) for r in db.execute(
        "SELECT id, centroid FROM stories WHERE updated > ?", (now - 7 * 86400,))}
    basics = {r[0]: json.loads(r[1]) for r in db.execute("SELECT story_id, data FROM ai_basic")}
    sides = {r[0]: json.loads(r[1]) for r in db.execute("SELECT story_id, data FROM ai_sides")}
    # timeline: older stories (7 days) sharing a topic
    by_topic = {}
    for sid, first, data in db.execute("SELECT story_id, first_seen, data FROM ai_basic "
                                       "WHERE first_seen > ?", (now - 7 * 86400,)):
        d = json.loads(data)
        for t in d.get("topics", []):
            by_topic.setdefault(t.lower(), []).append((first, sid, d["title"]))
    for x in stories:
        b = basics.get(x["id"])
        if b:
            x["title"], x["category"] = b["title"], b["category"]
            if b["summary"]:
                x["summary"] = b["summary"]
            x["topics"], x["place"] = b["topics"], b["place"]
            x["ai"] = True
            tl = {}
            for t in b["topics"]:
                for first, sid, title in by_topic.get(t.lower(), []):
                    if (sid != x["id"] and first < x["first_seen"] and sid in cents
                            and x["id"] in cents and float(cents[sid] @ cents[x["id"]]) >= 0.45):
                        tl[sid] = {"id": sid, "title": title, "first_seen": first}
            x["_timeline"] = sorted(tl.values(), key=lambda e: -e["first_seen"])[:6]
        if x["id"] in sides:
            x["_sides"] = sides[x["id"]]


def recaps(db):
    try:
        return {r[0]: json.loads(r[1]) for r in db.execute("SELECT region, data FROM ai_recap")}
    except Exception:  # noqa: BLE001  (table not created yet)
        return {}
