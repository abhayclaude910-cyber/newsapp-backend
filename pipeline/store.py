"""SQLite state: articles (with vectors) and stories (with centroids)."""
import sqlite3, time

import numpy as np

from . import config as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(
  id TEXT PRIMARY KEY, source_id TEXT, title TEXT, summary TEXT, link TEXT, image TEXT,
  published INTEGER, fetched INTEGER, lang TEXT, vec BLOB, story_id TEXT, sim REAL);
CREATE INDEX IF NOT EXISTS a_story ON articles(story_id);
CREATE INDEX IF NOT EXISTS a_pub ON articles(published);
CREATE TABLE IF NOT EXISTS stories(
  id TEXT PRIMARY KEY, created INTEGER, updated INTEGER, centroid BLOB, n INTEGER);
"""


def connect():
    C.STATE_DIR.mkdir(exist_ok=True)
    db = sqlite3.connect(C.DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def to_blob(v):
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blob(b):
    return np.frombuffer(b, dtype=np.float32)


def insert_articles(db, arts):
    """Insert new articles; skip known ids and same title from same source. Returns count."""
    now = int(time.time())
    known_titles = {(r[0], r[1].lower()) for r in db.execute(
        "SELECT source_id, title FROM articles WHERE published > ?", (now - 3 * 86400,))}
    n = 0
    for a in arts:
        key = (a["source_id"], a["title"].lower())
        if key in known_titles:
            continue
        cur = db.execute(
            "INSERT OR IGNORE INTO articles(id,source_id,title,summary,link,image,published,fetched,lang)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (a["id"], a["source_id"], a["title"], a["summary"], a["link"], a["image"],
             a["published"], now, a["lang"]))
        if cur.rowcount:
            known_titles.add(key)
            n += 1
    db.commit()
    return n


def prune(db):
    cutoff = int(time.time()) - C.KEEP_DAYS * 86400
    db.execute("DELETE FROM articles WHERE published < ?", (cutoff,))
    db.execute("DELETE FROM stories WHERE updated < ?", (cutoff,))
    db.commit()
