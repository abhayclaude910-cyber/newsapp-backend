"""Push notifications through FCM topics (free). No user data: the app subscribes to topics.

Topics the app subscribes to:
  news_<region>_key    "Key issues only"          (app: key)
  news_<region>_aware  "Aware" (< ~8 a day)       (app: key + aware)
  news_<region>_all    "Fully up-to-date"         (app: key + aware + all)
  recap_<region>       daily recap
  t_<topic-slug>       a followed topic (e.g. t_iran-war)
  important_all        big world events (disasters, wars, attacks) - EVERY phone, no setting needed
  important_<region>   national events of that region (incl. national days) - every phone of that region
A story is sent once, to the highest level it reaches. Daily caps per topic keep it calm.
Needs env FIREBASE_SERVICE_ACCOUNT (JSON) + FIREBASE_PROJECT_ID; otherwise it only logs."""
import json, os, re, time

import requests

from . import config as C

SCHEMA = "CREATE TABLE IF NOT EXISTS pushed(key TEXT PRIMARY KEY, topic TEXT, at INTEGER);"
FCM_URL = "https://fcm.googleapis.com/v1/projects/{pid}/messages:send"


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60]


def _token():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    info = json.loads(os.environ["FIREBASE_SERVICE_ACCOUNT"])
    cred = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    cred.refresh(Request())
    return cred.token


class Sender:
    def __init__(self, dry):
        self.dry = dry or not os.environ.get("FIREBASE_SERVICE_ACCOUNT")
        self.pid = os.environ.get("FIREBASE_PROJECT_ID", "")
        self.tok = None if self.dry else _token()
        self.sent, self.log = 0, []

    def send(self, topic, title, body, data):
        self.log.append(f"{topic}: {title[:60]}")
        if self.dry:
            return True
        msg = {"message": {"topic": topic,
                           "notification": {"title": title[:110], "body": body[:180]},
                           "data": {k: str(v) for k, v in data.items()},
                           "android": {"priority": "high",
                                       "notification": {"channel_id": "news"}},
                           "apns": {"payload": {"aps": {"sound": "default"}}}}}
        tag = data.get("story") or data.get("recap")
        if tag:  # the same story sent to two topics (world + region) replaces itself on the phone
            msg["message"]["android"]["notification"]["tag"] = str(tag)
            msg["message"]["apns"]["headers"] = {"apns-collapse-id": str(tag)[:64]}
        r = requests.post(FCM_URL.format(pid=self.pid), json=msg, timeout=20,
                          headers={"Authorization": f"Bearer {self.tok}"})
        ok = r.status_code == 200
        if not ok:
            print("  push failed", r.status_code, r.text[:150])
        self.sent += ok
        return ok


# disasters, war / attacks, emergencies, national days
IMPORTANT_RE = re.compile(
    r"\b(earthquakes?|quake|tsunami|hurricane|typhoon|cyclone|tornado|volcan\w*|eruption|wildfires?|bushfires?|"
    r"floods?|flooding|landslides?|mudslides?|avalanche|heat ?wave|blizzard|storms?|"
    r"wars?|invasion|invades?|air ?strikes?|missiles?|drone strikes?|ceasefire|troops|terror\w*|attacks?|"
    r"explosions?|bomb\w*|mass shooting|coup|martial law|state of emergency|evacuat\w*|death toll|"
    r"plane crash|capsiz\w*|shipwreck|(dozens|hundreds|scores|\d+) (dead|killed)|national day|independence day|republic day|national holiday)\b", re.I)
# the worst events reach every phone with less coverage (important_severe_min)
SEVERE_RE = re.compile(
    r"\b(earthquakes?|quake|tsunami|hurricane|typhoon|cyclone|volcan\w*|eruption|floods?|flooding|landslides?|"
    r"invasion|invades?|air ?strikes?|terror attacks?|mass shooting|coup|martial law|death toll|plane crash|"
    r"(dozens|hundreds|thousands|scores|\d+) (dead|killed|died)|deaths? of (dozens|hundreds|thousands))\b", re.I)
HOLIDAY_RE = re.compile(r"\b(national day|independence day|republic day|national holiday)\b", re.I)


# figures of speech and sports that use the same words
NOT_IMPORTANT_RE = re.compile(
    r"(price|culture|streaming|startup|console|talent|bidding|chip|trade|tech|format|bidding|star|cola|browser) wars?"
    r"|heart attack|panic attack|brainstorm|storm(s|ed)? (back|past|to victory)|attack(ing)? (line|midfielder)"
    r"|seattle storm|fire sale|home invasion", re.I)


def important(st):
    """Judged on the headline only: a summary mentions wars and storms too often in passing."""
    return bool(IMPORTANT_RE.search(st["title"])) and not NOT_IMPORTANT_RE.search(st["title"])


def send_important(db, feeds, out, s, now, done):
    """Breaking world / national events to every phone. Returns the story ids sent."""
    sent = set()
    fresh = lambda st: now - st["first_seen"] <= s["important_max_age_h"] * 3600
    for st in feeds.get("global", []):
        topic, key = "important_all", f"imp:all:{st['id']}"
        need = s["important_severe_min"] if SEVERE_RE.search(st["title"]) else s["important_global_min"]
        if (not fresh(st) or st["sources"] < need or not important(st)
                or key in done or sent_today(db, topic, now) >= s["important_caps"]["all"]):
            continue
        if out.send(topic, st["title"], st["summary"], {"story": st["id"], "region": "global"}):
            mark(db, key, topic, now, out.dry); done.add(key); sent.add(st["id"])
    for reg in C.REGIONS:
        if reg == "global":
            continue
        for st in feeds.get(reg, []):
            topic, key = f"important_{reg}", f"imp:{reg}:{st['id']}"
            n = st["_reg_n"].get(reg, 0)
            need = s["important_holiday_min"] if HOLIDAY_RE.search(st["title"]) else s["important_region_min"]
            if (st["id"] in sent or not fresh(st) or n < need or not important(st)
                    or key in done or sent_today(db, topic, now) >= s["important_caps"]["region"]):
                continue
            if out.send(topic, st["title"], st["summary"], {"story": st["id"], "region": reg}):
                mark(db, key, topic, now, out.dry); done.add(key); sent.add(st["id"])
    return sent


def sent_today(db, topic, now):
    return db.execute("SELECT COUNT(*) FROM pushed WHERE topic=? AND at>?",
                      (topic, now - 86400)).fetchone()[0]


def mark(db, key, topic, now, dry=False):
    if dry:
        return
    db.execute("INSERT OR IGNORE INTO pushed VALUES(?,?,?)", (key, topic, now))


def run(db, feeds, recaps_made, dry=False):
    s = C.PUSH_DEFAULTS
    if not s["enabled"]:
        return {}
    db.executescript(SCHEMA)
    now = int(time.time())
    out = Sender(dry)
    done = {r[0] for r in db.execute("SELECT key FROM pushed WHERE at>?", (now - 3 * 86400,))}

    # important first; those stories are not sent again on the news_ topics
    imp = send_important(db, feeds, out, s, now, done) if s.get("important") else set()
    imp_done = {r[0].split(":")[-1] for r in db.execute(
        "SELECT key FROM pushed WHERE key LIKE 'imp:%' AND at>?", (now - 86400,))}
    for reg in C.REGIONS:
        th = s["levels_global"] if reg == "global" else s["levels_region"]
        for st in feeds.get(reg, []):
            if (st["id"] in imp or st["id"] in imp_done
                    or not st.get("ai") or now - st["first_seen"] > s["max_age_h"] * 3600
                    or st["category"] in s["skip_categories"]):
                continue
            n = st["sources"] if reg == "global" else st["_reg_n"].get(reg, 0)
            for level, min_src in th.items():               # key -> aware -> all
                if n < min_src:
                    continue
                topic, key = f"news_{reg}_{level}", f"{reg}:{st['id']}"
                if key in done or sent_today(db, topic, now) >= s["daily_cap"][level]:
                    break
                if out.send(topic, st["title"], st["summary"], {"story": st["id"], "region": reg}):
                    mark(db, key, topic, now, out.dry); done.add(key)
                break

    # followed topics (global English feed only, to avoid duplicates)
    for st in feeds.get("global", []):
        if not st.get("ai") or st["sources"] < s["topic_min_sources"] \
                or now - st["first_seen"] > s["max_age_h"] * 3600:
            continue
        for t in st.get("topics", [])[:2]:
            topic, key = f"t_{slug(t)}", f"t:{slug(t)}:{st['id']}"
            if key in done or sent_today(db, topic, now) >= s["topic_daily_cap"]:
                continue
            if out.send(topic, st["title"], st["summary"], {"story": st["id"], "topic": t}):
                mark(db, key, topic, now, out.dry); done.add(key)

    for reg in recaps_made or []:
        topic = f"recap_{reg}"
        if out.send(topic, s["recap_title"], s["recap_body"], {"recap": reg}):
            mark(db, f"recap:{reg}:{now // 86400}", topic, now, out.dry)

    db.commit()
    return {"push_sent": out.sent, "push_dry": out.dry, "push_log": out.log[:30]}
