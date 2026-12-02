"""One-off: move source CSVs to the 7-step bias, 5-step factuality and new owner types.
Factuality: H->H, M->M, L->L, then the lists below are lifted to VH or dropped to VL.
Bias: the lists below become FL / FR.  Owner type: by owner name keywords."""
import csv
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "sources"

FAR_LEFT = {"Jacobin", "Common Dreams", "Truthout", "The Canary", "Morning Star", "Democracy Now"}
FAR_RIGHT = {"Breitbart", "The Gateway Pundit", "One America News", "The Epoch Times", "Rebel News",
             "OpIndia", "Newsmax"}
VERY_HIGH = {"Reuters", "Associated Press", "AFP", "BBC News", "BBC World", "NPR", "PBS NewsHour",
             "C-SPAN", "Bloomberg", "Financial Times", "The Economist", "The Wall Street Journal",
             "Christian Science Monitor", "ProPublica", "Nature News", "Science", "Deutsche Welle",
             "Kyodo News", "Axios", "Tagesschau", "NOS", "Yle News", "SWI swissinfo", "ABC News Australia",
             "CBC News", "Radio-Canada", "RNZ", "The Conversation", "Nikkei Asia", "The Hindu",
             "The Indian Express", "Alt News", "BOOM", "Le Monde", "Neue Zuercher Zeitung"}
VERY_LOW = {"The Gateway Pundit", "One America News", "RT", "Press TV", "Global Times", "OpIndia"}

OWNER_TYPE = [  # (keyword in owner, new type)
    ("Comcast", "telecom"), ("Bell Media", "telecom"),
    ("Walt Disney", "conglomerate"), ("Paramount", "conglomerate"), ("Warner Bros", "conglomerate"),
    ("Alibaba", "conglomerate"), ("Reliance", "conglomerate"), ("Adani", "conglomerate"),
    ("Essel", "conglomerate"), ("Grupo Aval", "conglomerate"), ("Sonae", "conglomerate"),
    ("Grupo Gilinski", "conglomerate"), ("Living Media", "corporate"),
    ("Alden Global", "private_equity"), ("Apollo", "private_equity"), ("McClatchy", "private_equity"),
    ("Integrated Whale", "private_equity"), ("Regent", "private_equity"),
]


def main():
    for f in sorted(SRC.glob("*.csv")):
        if f.name == "sources_checked.csv":
            continue
        rows = list(csv.DictReader(f.open(encoding="utf-8")))
        cols = list(rows[0].keys())
        for r in rows:
            n = r["name"]
            if n in FAR_LEFT:
                r["bias"] = "FL"
            if n in FAR_RIGHT:
                r["bias"] = "FR"
            if n in VERY_HIGH:
                r["fact"] = "VH"
            if n in VERY_LOW:
                r["fact"] = "VL"
            for key, t in OWNER_TYPE:
                if key in r["owner"]:
                    r["owner_type"] = t
        with f.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print(f.name, len(rows))


if __name__ == "__main__":
    main()
