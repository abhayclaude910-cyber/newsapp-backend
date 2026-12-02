"""Which US state / big area a story is about, so a search for "California" also finds
Warriors, Lakers or San Diego stories.  Plain word lists, no API."""
import re

STATES = ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware",
          "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky",
          "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi",
          "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico",
          "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
          "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont",
          "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming"]

# city / team / landmark -> state
_BY_STATE = {
    "California": "Los Angeles|San Francisco|San Diego|San Jose|Sacramento|Oakland|Fresno|Long Beach|"
                  "Anaheim|Berkeley|Palo Alto|Silicon Valley|Bay Area|Malibu|Pasadena|Santa Monica|"
                  "Santa Barbara|Orange County|Newsom|Warriors|Lakers|Clippers|Kings|Dodgers|Angels|Padres|"
                  "49ers|Niners|Rams|Chargers|Sharks|Ducks|Bruins basketball|UCLA|USC Trojans|Stanford|"
                  "Cal Bears|LAFC|LA Galaxy",
    "Texas": "Houston|Dallas|Austin|San Antonio|Fort Worth|El Paso|Abbott|Cowboys|Texans|Rockets|Mavericks|"
             "Spurs|Astros|Rangers|Stars|Longhorns|Aggies",
    "New York": "Manhattan|Brooklyn|Queens|Bronx|Staten Island|Buffalo|Albany|Hochul|Knicks|Nets|Yankees|Mets|"
                "Jets|Islanders|Bills|Sabres|Wall Street|NYPD",
    "Florida": "Miami|Orlando|Tampa|Jacksonville|Tallahassee|Fort Lauderdale|DeSantis|Dolphins|Buccaneers|"
               "Jaguars|Heat|Magic|Marlins|Rays|Lightning|Panthers|Gators|Seminoles",
    "Illinois": "Chicago|Springfield|Pritzker|Bulls|Bears|Cubs|White Sox|Blackhawks",
    "Massachusetts": "Boston|Cambridge|Harvard|MIT|Celtics|Patriots|Red Sox|Bruins",
    "Washington": "Seattle|Tacoma|Spokane|Seahawks|Mariners|Kraken|Sounders",
    "Pennsylvania": "Philadelphia|Pittsburgh|Harrisburg|Eagles|Steelers|76ers|Sixers|Phillies|Pirates|"
                    "Flyers|Penguins",
    "Georgia": "Atlanta|Savannah|Falcons|Hawks|Braves",
    "Arizona": "Phoenix|Tucson|Scottsdale|Cardinals|Suns|Diamondbacks|Coyotes",
    "Colorado": "Denver|Boulder|Broncos|Nuggets|Rockies|Avalanche",
    "Michigan": "Detroit|Lansing|Ann Arbor|Lions|Pistons|Tigers|Red Wings|Wolverines",
    "Ohio": "Columbus|Cleveland|Cincinnati|Browns|Bengals|Cavaliers|Guardians|Reds|Buckeyes",
    "Nevada": "Las Vegas|Reno|Raiders|Golden Knights",
    "Utah": "Salt Lake City|Jazz",
    "Oregon": "Portland|Trail Blazers|Blazers|Timbers",
    "Minnesota": "Minneapolis|St. Paul|Vikings|Timberwolves|Twins|Wild",
    "Wisconsin": "Milwaukee|Madison|Packers|Bucks|Brewers",
    "Missouri": "St. Louis|Kansas City|Chiefs|Royals",
    "Tennessee": "Nashville|Memphis|Knoxville|Titans|Grizzlies|Predators",
    "Louisiana": "New Orleans|Baton Rouge|Saints|Pelicans",
    "Maryland": "Baltimore|Annapolis|Ravens|Orioles",
    "North Carolina": "Charlotte|Raleigh|Durham|Hornets|Hurricanes",
    "Indiana": "Indianapolis|Colts|Pacers",
    "Oklahoma": "Oklahoma City|Tulsa|Thunder|Sooners",
    "New Jersey": "Newark|Jersey City|Devils",
    "Virginia": "Richmond|Norfolk|Arlington",
    "Hawaii": "Honolulu|Maui",
}
_STATE_RE = re.compile(r"\b(" + "|".join(sorted(STATES, key=len, reverse=True)) + r")\b")
_KEYS = {k: state for state, words in _BY_STATE.items() for k in words.split("|")}
_KEY_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(_KEYS, key=len, reverse=True)) + r")\b")
# common words that are also team names: only trust them next to a league word
_AMBIGUOUS = {"Kings", "Giants", "Angels", "Rams", "Stars", "Heat", "Magic", "Jazz", "Thunder", "Wild", "Reds",
              "Lions", "Tigers", "Eagles", "Cardinals", "Saints", "Titans", "Twins", "Bears", "Hawks", "Nets",
              "Jets", "Bills", "Raiders", "Chiefs", "Royals", "Rangers", "Devils", "Hurricanes", "Panthers",
              "Lightning", "Rockets", "Spurs", "Suns", "Bulls", "Browns", "Guardians", "Pirates", "Penguins",
              "Predators", "Pelicans", "Hornets", "Colts", "Packers", "Bucks", "Vikings", "Dolphins", "Falcons",
              "Ravens", "Orioles", "Mariners", "Kraken", "Avalanche", "Ducks", "Sharks", "Clippers", "Islanders",
              "Thunder", "Grizzlies", "Seahawks", "Broncos", "Steelers", "Patriots", "Cowboys", "Texans",
              "Chargers", "Jaguars", "Buccaneers", "Mavericks", "Nuggets", "Pistons", "Cavaliers", "Celtics",
              "Warriors", "Lakers", "Knicks", "Bruins", "Wolverines", "Sooners", "Aggies", "Longhorns",
              "Gators", "Seminoles", "Buckeyes", "Blazers", "Timbers", "Sounders", "Commanders"}
_LEAGUE_RE = re.compile(r"\b(NBA|NFL|MLB|NHL|MLS|NCAA|basketball|football|baseball|hockey|game|beat|beats|"
                        r"win|wins|loss|lose|loses|season|coach|playoff|playoffs|quarterback|vs\.?|score|"
                        r"points|rout|edge|top|fall|falls|rally)\b", re.I)


def us_states(text):
    """States a headline/summary is about, most mentioned first."""
    found = []
    for m in _STATE_RE.finditer(text):
        found.append(m.group(1))
    league = bool(_LEAGUE_RE.search(text))
    for m in _KEY_RE.finditer(text):
        k = m.group(1)
        if k in _AMBIGUOUS and not league:
            continue
        found.append(_KEYS[k])
    # "Washington" alone is usually the capital, not the state
    if found and all(f == "Washington" for f in found) and not re.search(r"Washington state|Seattle", text):
        found = []
    if not found:
        return []
    top = max(found.count(f) for f in found)
    out = []
    for f in sorted(found, key=found.count, reverse=True):
        if f not in out and found.count(f) == top:     # only the main place, not every passing mention
            out.append(f)
    return out[:2]


def story_states(lead_text, titles):
    """States named in the lead headline/summary, or in at least half of the story's headlines."""
    out = list(us_states(lead_text))
    counts = {}
    for t in titles:
        for st in us_states(t):
            counts[st] = counts.get(st, 0) + 1
    for st, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if n >= max(2, 0.5 * len(titles)) and st not in out:
            out.append(st)
    return out[:2]
