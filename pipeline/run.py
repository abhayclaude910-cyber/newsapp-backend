"""One pipeline run: fetch -> store -> embed -> group -> AI -> write JSON.

python -m pipeline.run               full run
python -m pipeline.run --build-only  no fetching: group/AI/write from the db
python -m pipeline.run --no-ai       skip AI calls (cached AI text is still used)
python -m pipeline.run --push-dry    log pushes instead of sending
"""
import json, sys, time

from . import ai, push
from . import config as C
from .build import build, load_sources, select_feeds, write_all
from .cluster import assign, embed_new
from .fetch import fetch_all
from .store import connect, insert_articles, prune


def main():
    t0 = time.time()
    sources = load_sources()
    db = connect()
    stats = {}
    if "--build-only" not in sys.argv:
        arts, fstats = fetch_all(list(sources.values()))
        stats.update(fstats, new_articles=insert_articles(db, arts), embedded=embed_new(db))
        stats.update(assign(db))
        prune(db)
    stories = build(db, sources)
    feeds = select_feeds(stories)
    if "--no-ai" in sys.argv:
        db.executescript(ai.SCHEMA)
        ai.attach(db, [s for lst in feeds.values() for s in lst], int(time.time()))
    else:
        stats.update(ai.enrich(db, stories, feeds, sources))
    ai.attach(db, stories[: C.INDEX_SIZE], int(time.time()))   # cached AI text for search-only stories
    if "--build-only" not in sys.argv or "--push-dry" in sys.argv:
        stats.update(push.run(db, feeds, stats.get("recaps_made"), dry="--push-dry" in sys.argv))
    stats["seconds"] = round(time.time() - t0, 1)
    print(json.dumps(write_all(stories, sources, stats, feeds, ai.recaps(db)), ensure_ascii=False))


if __name__ == "__main__":
    main()
