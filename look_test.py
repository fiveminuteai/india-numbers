"""Ledger look against night look (Pavan, 16 Dec 2026: "use the first reel format and see the no. of views").

python look_test.py   reads queue.json and results.json's git history; changes nothing.

The first Reel (ledger look, 376 views) beat the next ones (night look, 23-175), but it was also the page's first post,
so that alone proves nothing. From 16 Dec to 6 Jan the looks alternate, one a day, night then ledger: 11 pairs of
neighbouring days, same voice, question hook, band, cover plan, end card and posting time. Each Reel is scored once, on
the first count taken 36 hours or more after it was posted (views here flatten within a day).

Fixed before the test began: a look wins with 8 or more of the 11 pairs AND a median at least 25% higher. Otherwise
there is no clear winner. Nothing is decided before all 11 pairs are in."""
import datetime as dt
import json
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAIRS, WINS, LIFT, AGE_H = 11, 8, 1.25, 36


def history() -> list[tuple[str, str, dict]]:
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    out = []
    for c in git("log", "--reverse", "--format=%h", "--", "results.json").split():
        out += [(r["url"], r["as_of"], r) for r in json.loads(git("show", f"{c}:results.json"))]
    return out


def scores(queue: list[dict], hist: list) -> dict[str, dict]:
    out = {}
    for q in queue:
        if q["status"] != "posted" or not q.get("permalink"):
            continue
        due = dt.datetime.fromisoformat(q["posted_at"]) + dt.timedelta(hours=AGE_H)
        got = next((r for u, at, r in sorted(hist, key=lambda h: h[1]) if u == q["permalink"]
                    and dt.datetime.fromisoformat(at) >= due and r.get("views") is not None), None)
        if got:
            out[q["slug"]] = got
    return out


def pairs(queue: list[dict], s: dict) -> list[tuple[str, str]]:
    """Neighbouring (night, ledger) Reels in queue order, both scored. A held Reel keeps its place, so it can't shift
    the pairs after it."""
    t = [q for q in queue if q.get("look")]
    return [(a["slug"], b["slug"]) for a, b in zip(t[::2], t[1::2])
            if a["look"] == "night" and b["look"] == "ledger" and a["slug"] in s and b["slug"] in s]


def verdict(p: list[tuple[int, int]]) -> str:
    if len(p) < PAIRS:
        return f"too early: {len(p)} of {PAIRS} pairs in"
    n, g = statistics.median(a for a, _ in p), statistics.median(b for _, b in p)
    if sum(b > a for a, b in p) >= WINS and g >= LIFT * n:
        return f"ledger wins: median {g:.0f} views against {n:.0f}"
    if sum(a > b for a, b in p) >= WINS and n >= LIFT * g:
        return f"night wins: median {n:.0f} views against {g:.0f}"
    return f"no clear winner: median ledger {g:.0f}, night {n:.0f}"


def main() -> None:
    q = json.loads((ROOT / "queue.json").read_text(encoding="utf-8"))
    s = scores(q, history())
    for r in q:
        if r["slug"] in s:
            m = s[r["slug"]]
            w = m.get("avg_watch_ms")
            print(f"{r['posted_at'][:10]}  {r['slug']:<20}{r.get('look') or '(before test)':<15}{m['views']:>6} views"
                  + (f"  {w / 1000:.1f} s watched" if w else ""))
    print(verdict([(s[a]["views"], s[b]["views"]) for a, b in pairs(q, s)]))


if __name__ == "__main__":
    main()
