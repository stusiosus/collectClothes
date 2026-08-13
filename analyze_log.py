"""Evaluates the shadow log so thresholds can be tuned on data.

    python analyze_log.py            # summary
    python analyze_log.py --near     # rejected items closest to the threshold
    python analyze_log.py --search "Fred Perry Jacken"

The interesting question is always the same: what did the bot throw away, and
was it right to? '--near' lists exactly the borderline cases - if those look
good to you, lower QUIET_THRESHOLD, if they look like junk, raise it.
"""

import collections
import csv
import statistics
import sys

from config import LOUD_THRESHOLD, QUIET_THRESHOLD, SHADOW_LOG_FILE


def load(path, search_filter=None):
    try:
        with open(path, newline="") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as err:
        print(f"Kein Shadow-Log lesbar: {err}")
        return []
    if search_filter:
        rows = [r for r in rows if search_filter.lower() in r["search"].lower()]
    for row in rows:
        try:
            row["score"] = int(row["score"])
        except (TypeError, ValueError):
            row["score"] = 0
    return rows


def summary(rows):
    verdicts = collections.Counter(r["verdict"] for r in rows)
    total = len(rows)
    print(f"{total} Entscheidungen | Schwellen: laut >= {LOUD_THRESHOLD}, "
          f"leise >= {QUIET_THRESHOLD}\n")
    for verdict in ("loud", "quiet", "reject"):
        count = verdicts.get(verdict, 0)
        share = f"{count / total:.0%}" if total else "-"
        print(f"  {verdict:<7} {count:>5}  {share:>5}")

    scores = [r["score"] for r in rows]
    if scores:
        print(f"\nScore: min {min(scores)} | median {statistics.median(scores):.0f} "
              f"| max {max(scores)}")

    print("\nPro Suche (laut/leise/verworfen):")
    per_search = collections.defaultdict(collections.Counter)
    for row in rows:
        per_search[row["search"]][row["verdict"]] += 1
    for name, counter in sorted(per_search.items()):
        print(f"  {name:<26} {counter['loud']:>4} / {counter['quiet']:>4} / "
              f"{counter['reject']:>5}")

    print("\nWas die verworfenen Artikel Punkte gekostet hat:")
    penalties = collections.Counter()
    for row in rows:
        if row["verdict"] != "reject":
            continue
        for penalty in (row.get("penalties") or "").split("; "):
            # strip the concrete numbers so the reasons group together
            key = penalty.split("(")[0].strip()
            key = "".join(c for c in key if not c.isdigit()).strip(" .,-")
            if key:
                penalties[key[:44]] += 1
    for penalty, count in penalties.most_common(12):
        print(f"  {count:>5}  {penalty}")


def near_threshold(rows, window=12):
    candidates = [r for r in rows if r["verdict"] == "reject"
                  and QUIET_THRESHOLD - window <= r["score"] < QUIET_THRESHOLD]
    print(f"{len(candidates)} knapp verworfene Artikel "
          f"(Score {QUIET_THRESHOLD - window} bis {QUIET_THRESHOLD - 1}):\n")
    for row in sorted(candidates, key=lambda r: -r["score"])[:40]:
        print(f"  {row['score']:>4} | {row['price'] or '?':>8} € | "
              f"{str(row['delta_pct']) + '%':>7} | {row['search'][:20]:20} | "
              f"{row['title'][:34]:34}")
        print(f"       {row['reasons'][:110]}")


def main():
    search_filter = None
    if "--search" in sys.argv:
        search_filter = sys.argv[sys.argv.index("--search") + 1]

    rows = load(SHADOW_LOG_FILE, search_filter)
    if not rows:
        return 1
    if "--near" in sys.argv:
        near_threshold(rows)
    else:
        summary(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
