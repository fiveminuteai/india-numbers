"""Views, likes, comments, and (when Instagram gives them) watch time, reach, shares and saves of the last 25 Reels,
into results.json. Reads only; posts nothing. look_test.py compares the two looks from this file's history."""
import datetime as dt
import json
import os

import post as P


EXTRA = {"ig_reels_avg_watch_time": "avg_watch_ms", "reach": "reach", "shares": "shares", "saved": "saves"}


def extra(http, media: str, token: str) -> dict:
    """Why a Reel did well or badly. One call; None for all of them if Instagram refuses it, never zero."""
    try:
        rows = P.api(http, "GET", f"{media}/insights", "watch time", metric=",".join(EXTRA), access_token=token)["data"]
        got = {r["name"]: r["values"][0]["value"] for r in rows}
    except (P.PostError, KeyError, IndexError, TypeError):
        got = {}
    return {short: got.get(name) for name, short in EXTRA.items()}


def results(http, ig: str, token: str, now: dt.datetime) -> list[dict]:
    rows = P.api(http, "GET", f"{ig}/media", "recent posts", fields="id,permalink,like_count,comments_count", limit="25",
                 access_token=token).get("data") or []
    out = []
    for m in rows:
        try:
            d = P.api(http, "GET", f"{m['id']}/insights", "views", metric="views", access_token=token)["data"]
            views = d[0]["values"][0]["value"]
        except (P.PostError, KeyError, IndexError):
            views = None                                     # unknown, never zero
        out.append({"url": m.get("permalink"), "as_of": now.astimezone(P.IST).isoformat(timespec="seconds"),
                    "views": views, "likes": m.get("like_count"), "comments": m.get("comments_count"),
                    **extra(http, m["id"], token)})
    return out


if __name__ == "__main__":
    cfg = json.loads((P.ROOT / "config.json").read_text(encoding="utf-8"))
    try:
        got = results(P.Http(), cfg["instagram_id"], os.environ["INSTAGRAM_TOKEN"].strip(), dt.datetime.now(P.IST))
    except P.PostError as e:
        raise SystemExit(str(e)) from None
    (P.ROOT / "results.json").write_text(json.dumps(got, indent=1) + "\n", encoding="utf-8")
    print(got)
