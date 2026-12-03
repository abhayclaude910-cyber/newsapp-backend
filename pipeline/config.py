from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES_JSON = ROOT / "sources" / "sources.json"
SECTIONS_CSV = ROOT / "sources" / "sections.csv"   # extra section feeds of rated outlets
STATE_DIR = ROOT / "state"          # sqlite db kept between runs (R2 later)
DB_PATH = STATE_DIR / "news.db"
OUT_DIR = ROOT / "out"              # files the app reads (uploaded to R2 later)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TIMEOUT = 15
WORKERS = 24

ARTICLE_MAX_AGE_H = 48      # ignore older feed items
KEEP_DAYS = 7               # prune db after this
STORY_ACTIVE_H = 36         # new articles can join stories updated within this window
FEED_MAX_AGE_H = 48         # stories shown in feeds
FEED_SIZE = 150             # stories per region feed
INDEX_SIZE = 6000           # stories in out/index.json (search), one-source stories included

EMBED_MODEL = "minishlab/potion-base-32M"
SIM_JOIN = 0.60             # article -> story centroid
SIM_SURE = 0.80             # above this an article joins even without a shared key word
SIM_MERGE = 0.84            # story <-> story merge on similarity alone
SIM_MERGE_MIN = 0.72        # ...or this close AND >= 3 shared headline key words

GNEWS_CHUNK = 6             # domains per Google News "site:a OR site:b" query
# Google News topic pages + place searches; only articles from rated outlets in sources.json are kept
GN_TOPICS = ["NATION", "BUSINESS", "TECHNOLOGY", "ENTERTAINMENT", "SPORTS", "SCIENCE", "HEALTH"]
GN_TOPIC_COUNTRIES = ["US", "GB", "IN", "AU", "CA"]
GN_PLACES = [("US", "California"), ("US", "Texas"), ("US", "New York"), ("US", "Florida"),
             ("US", "Los Angeles"), ("US", "Chicago"), ("GB", "London"), ("GB", "Scotland"),
             ("IN", "Mumbai"), ("IN", "Delhi"), ("AU", "Sydney"), ("AU", "Melbourne"),
             ("CA", "Toronto"), ("CA", "Ontario")]

# AI switches. Override in state/ai_config.json (later read from Firebase server Remote Config).
AI_DEFAULTS = {
    "enabled": True,
    "providers": ["gemini", "groq"],          # tried in this order; 429 -> next one
    "gemini_model": "gemini-flash-lite-latest",
    "groq_model": "openai/gpt-oss-120b",
    "gemini_rpm": 8,                           # pacing, stays under free per-minute limits
    "groq_rpm": 2,                             # Groq free: 8K tokens/min
    "groq_max_requests": 10,                   # backup only: keeps a run short
    "batch_basic": 8,                          # stories per request
    "batch_sides": 4,
    "max_requests_per_run": 40,                # protects the daily quota
    "sides": True, "sides_min_rated": 6, "sides_top": 60,
    "sides_categories": ["politics", "world", "business", "health", "climate"],
    "recap": True, "recap_hours": 20,
    "recap_regions": ["global", "us", "uk", "ca", "au", "in", "eu", "me", "af", "asia", "latam"],
}

PUSH_DEFAULTS = {
    "enabled": True,
    "max_age_h": 4,                                      # only fresh stories
    "levels_global": {"key": 40, "aware": 20, "all": 10},  # min sources per level
    "levels_region": {"key": 15, "aware": 8, "all": 5},    # counted on that region's sources
    "daily_cap": {"key": 3, "aware": 5, "all": 8},       # per region topic, 24 h
    "skip_categories": ["entertainment", "sports"],      # those go to followed topics only
    "topic_min_sources": 6, "topic_daily_cap": 3,
    # important news goes to EVERY phone (app always subscribes to important_all + important_<region>)
    "important": True,
    "important_max_age_h": 3,
    "important_global_min": 15,          # sources, world-wide events (important_all)
    "important_severe_min": 8,           # SERIOUS (deaths, disasters, attacks): from 8 sources
    "important_major_min": 3,            # MAJOR (hundreds dead, quake 6+, tsunami, invasion, coup, plane crash):
                                         #   from 3 sources, one of them high/very high factuality
    "important_severe_max_age_h": 6,     # MAJOR and SERIOUS may still alert up to 6 h after first report
    "important_region_min": 6,           # region sources, national events (important_<region>)
    "important_holiday_min": 3,          # national / independence day stories
    "important_caps": {"all": 4, "region": 3},   # per 24 h
    "recap_title": "Your daily recap is ready",
    "recap_body": "The 8 stories that mattered most, with every side.",
}

REGIONS = ["global", "us", "uk", "ca", "au", "in", "eu", "me", "af", "asia", "latam"]
LEFT = {"FL", "L", "LL"}
RIGHT = {"LR", "R", "FR"}
