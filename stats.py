"""Views, likes and comments of the last ten Reels, into results.json. Reads only; posts nothing."""
import datetime as dt
import json
import os

import post as P


def results(http, ig: str, token: str, now: dt.datetime) -> list[dict]:
    rows = P.api(http, "GET", f"{ig}/media", "recent posts", fields="id,permalink,like_count,comments_count", limit="10",
                 access_token=token).get("data") or []
    out = []
    for m in rows:
        try:
            d = P.api(http, "GET", f"{m['id']}/insights", "views", metric="views", access_token=token)["data"]
            views = d[0]["values"][0]["value"]
        except (P.PostError, KeyError, IndexError):
            views = None                                     # unknown, never zero
        out.append({"url": m.get("permalink"), "as_of": now.astimezone(P.IST).isoformat(timespec="seconds"),
                    "views": views, "likes": m.get("like_count"), "comments": m.get("comments_count")})
    return out


if __name__ == "__main__":
    cfg = json.loads((P.ROOT / "config.json").read_text(encoding="utf-8"))
    try:
        got = results(P.Http(), cfg["instagram_id"], os.environ["INSTAGRAM_TOKEN"].strip(), dt.datetime.now(P.IST))
    except P.PostError as e:
        raise SystemExit(str(e)) from None
    (P.ROOT / "results.json").write_text(json.dumps(got, indent=1) + "\n", encoding="utf-8")
    print(got)
