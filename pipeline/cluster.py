"""Group articles about the same event into stories.

Each new article gets a vector (model2vec, CPU, no API cost). It joins the most similar
active story if similarity >= SIM_JOIN, else starts a new story. Then stories whose
centroids are very close are merged."""
import hashlib, re, time
from collections import Counter

import numpy as np

from . import config as C
from .store import from_blob, to_blob

_model = None


def model():
    global _model
    if _model is None:
        from model2vec import StaticModel
        _model = StaticModel.from_pretrained(C.EMBED_MODEL)
    return _model


def norm(m):
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.maximum(n, 1e-9)


def embed_new(db):
    rows = db.execute("SELECT id, title, summary FROM articles WHERE vec IS NULL").fetchall()
    if not rows:
        return 0
    texts = [f"{r['title']}. {(r['summary'] or '')[:200]}" for r in rows]
    vecs = norm(model().encode(texts))
    db.executemany("UPDATE articles SET vec=? WHERE id=?",
                   [(to_blob(v), r["id"]) for v, r in zip(vecs, rows)])
    db.commit()
    return len(rows)


def new_story_id(article_id):
    return hashlib.sha1(f"{article_id}{time.time()}".encode()).hexdigest()[:12]


def assign(db):
    now = int(time.time())
    srows = db.execute("SELECT id, centroid, n, updated FROM stories WHERE updated > ?",
                       (now - C.STORY_ACTIVE_H * 3600,)).fetchall()
    ids = [r["id"] for r in srows]
    cents = [from_blob(r["centroid"]) * r["n"] for r in srows]   # keep sums
    counts = [r["n"] for r in srows]
    updated = [r["updated"] for r in srows]

    # title words per active story: an article only joins a story it shares a real key word with
    words = [Counter() for _ in ids]
    pos = {sid: i for i, sid in enumerate(ids)}
    if ids:
        for sid, t in db.execute("SELECT a.story_id, a.title FROM articles a JOIN stories s ON s.id = a.story_id "
                                 "WHERE s.updated > ?", (now - C.STORY_ACTIVE_H * 3600,)):
            words[pos[sid]].update(title_words(t))

    arts = db.execute("SELECT id, vec, published, title FROM articles WHERE story_id IS NULL "
                      "AND vec IS NOT NULL ORDER BY published").fetchall()
    joined = created = 0
    for a in arts:
        v = from_blob(a["vec"])
        aw = title_words(a["title"])
        best, sim = -1, 0.0
        if cents:
            mat = norm(np.stack(cents))
            sims = mat @ v
            for cand in np.argsort(-sims)[:3]:          # best similar story that also shares a key word
                cs = float(sims[cand])
                if cs < C.SIM_JOIN:
                    break
                if cs >= C.SIM_SURE or aw & set(words[cand]):
                    best, sim = int(cand), cs
                    break
        if best >= 0 and sim >= C.SIM_JOIN:
            cents[best] = cents[best] + v
            counts[best] += 1
            updated[best] = max(updated[best], a["published"])
            sid = ids[best]
            words[best].update(aw)
            joined += 1
        else:
            sid = new_story_id(a["id"])
            ids.append(sid); cents.append(v.copy()); counts.append(1); updated.append(a["published"])
            words.append(Counter(aw))
            sim = 1.0
            created += 1
        db.execute("UPDATE articles SET story_id=?, sim=? WHERE id=?", (sid, sim, a["id"]))

    merged = merge(db, ids, cents, counts, updated)
    for sid, c, n, u in zip(ids, cents, counts, updated):
        if sid is None:
            continue
        db.execute("INSERT INTO stories(id,created,updated,centroid,n) VALUES(?,?,?,?,?) "
                   "ON CONFLICT(id) DO UPDATE SET updated=excluded.updated, "
                   "centroid=excluded.centroid, n=excluded.n",
                   (sid, now, u, to_blob(norm(c)), n))
    db.commit()
    return {"joined": joined, "new_stories": created, "merged": merged}


STOP = set("""about after again against also amid among announce announces around because
before being between could during every first former from have here into just last latest
live more most news over said says report reports should since some still than that their
them then there these they this those three through today under until update updates very
what when where which while will with without would year years your 2025 2026 2027
january february march april june july august september october november december
monday tuesday wednesday thursday friday saturday sunday results week""".split())
# words shared by unrelated stories ("House passes bill..."): they never prove two headlines are one event
GENERIC = set("""bill bills pass passes passed passing house lower upper vote votes voted approve approves
approved sign signs signed congress senate parliament lawmakers government state states national
calls call back big major landmark historic plan plans deal says set sets make makes take takes
amid ahead world global country people public police court judge case law first second third
million billion percent dies dead death killed""".split())


def title_words(t):
    return {w.lower() for w in WORD_RE.findall(t or "")} - STOP - GENERIC
WORD_RE = re.compile(r"[a-zA-ZÀ-ɏ]{4,}|\d{3,}")


def keywords(db, sid, cache):
    """Top title words of a story (frequency over its articles)."""
    if sid not in cache:
        cnt = Counter()
        for (t,) in db.execute("SELECT title FROM articles WHERE story_id=?", (sid,)):
            cnt.update(title_words(t))
        cache[sid] = {w for w, _ in cnt.most_common(15)}
    return cache[sid]


def merge(db, ids, cents, counts, updated):
    """Merge two stories when centroids are very close, or close AND headlines share
    >= 3 key words (stops 'lotto results Monday' + 'lotto results Tuesday' style merges
    from happening on similarity alone)."""
    if len(ids) < 2:
        return 0
    mat = norm(np.stack(cents))
    sims = mat @ mat.T
    np.fill_diagonal(sims, 0)
    merged, cache = 0, {}
    order = np.argsort(-np.array(counts))
    for i in order:
        if ids[i] is None:
            continue
        for j in np.where(sims[i] >= C.SIM_MERGE_MIN)[0]:
            if ids[j] is None or j == i:
                continue
            if sims[i, j] < C.SIM_MERGE and len(
                    keywords(db, ids[i], cache) & keywords(db, ids[j], cache)) < 3:
                continue
            db.execute("UPDATE articles SET story_id=? WHERE story_id=?", (ids[i], ids[j]))
            db.execute("DELETE FROM stories WHERE id=?", (ids[j],))
            cents[i] = cents[i] + cents[j]
            counts[i] += counts[j]
            updated[i] = max(updated[i], updated[j])
            ids[j] = None
            merged += 1
    return merged
