"""Post the next India in numbers Reel. Standard library only.

  python post.py              post one Reel if it is due (does nothing unless config.json says "live": true)
  python post.py --dry-run    say what would be posted; calls nothing
  python post.py --early      don't wait for the evening (still one a day)
  python post.py --now ISO    pretend it is this time (tests)

Same Meta route as Five Minute AI (graph.facebook.com, system-user token in INSTAGRAM_TOKEN). Errors never hold a URL
or a token."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://graph.facebook.com/v26.0"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
COVER_MS = 2500
WAIT_TRIES, WAIT_SECONDS = 40, 15


class PostError(Exception):
    pass


class Http:
    def call(self, method: str, url: str, params: dict) -> tuple[int, dict]:
        body = urllib.parse.urlencode(params)
        req = (urllib.request.Request(url, data=body.encode(), method="POST") if method == "POST"
               else urllib.request.Request(f"{url}?{body}"))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except ValueError:
                return e.code, {}

    def size(self, url: str) -> int | None:
        """Bytes of the file at url, or None when it is not there."""
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
                return int(r.headers.get("Content-Length") or 0)
        except urllib.error.HTTPError:
            return None


def api(http, method: str, path: str, what: str, **params) -> dict:
    try:
        code, body = http.call(method, f"{API}/{path}", params)
    except Exception as e:  # noqa: BLE001 - the message can hold the URL, and the URL the token
        raise PostError(f"{what}: {type(e).__name__}") from None
    if code >= 400 or not isinstance(body, dict) or "error" in body:
        err = body.get("error") if isinstance(body, dict) else None
        err = err if isinstance(err, dict) else {}
        msg = re.sub(r"https?://\S+|[A-Za-z0-9_\-]{24,}", "...", str(err.get("message") or ""))[:160]
        raise PostError(f"{what}: HTTP {code} (Meta error {err.get('code')}) {msg}".strip())
    return body


def find_posted(http, ig: str, token: str, caption: str) -> dict | None:
    rows = api(http, "GET", f"{ig}/media", "recent posts", fields="id,caption,permalink", limit="25",
               access_token=token).get("data") or []
    return next((m for m in rows if (m.get("caption") or "").strip() == caption.strip()), None)


def reconcile(http, ig: str, token: str, queue: list[dict]) -> list[str]:
    """Mark Reels that are already on the page (the Cloudflare poster, or Pavan by hand, put them there)."""
    rows = api(http, "GET", f"{ig}/media", "recent posts", fields="id,caption,permalink,timestamp", limit="25",
               access_token=token).get("data") or []
    found = []
    for q in queue:
        m = next((m for m in rows if q["status"] != "posted" and m.get("timestamp")
                  and (m.get("caption") or "").strip() == q["caption"].strip()), None)
        if m:
            at = dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(IST)
            q.update(status="posted", posted_at=at.isoformat(timespec="seconds"), media_id=m["id"],
                     permalink=m.get("permalink"), error=None)
            found.append(q["slug"])
    return found


def prepare(http, ig: str, token: str, url: str, item: dict, pic: dict, sleep) -> str:
    """Ask Instagram to make the Reel and wait until it is ready; the container id."""
    cid = api(http, "POST", f"{ig}/media", "reel", media_type="REELS", video_url=url, caption=item["caption"],
              share_to_feed="true", is_ai_generated="true", access_token=token, **pic)["id"]
    for _ in range(WAIT_TRIES):
        st = api(http, "GET", cid, "status", fields="status_code", access_token=token).get("status_code")
        if st == "FINISHED":
            return cid
        if st in ("ERROR", "EXPIRED"):
            raise PostError(f"Instagram could not prepare the video ({st})")
        sleep(WAIT_SECONDS)
    raise PostError("Instagram was still preparing the video after 10 minutes")


def publish(http, cfg: dict, token: str, item: dict, sleep=time.sleep) -> dict:
    ig, url = cfg["instagram_id"], f"{cfg['media_base'].rstrip('/')}/{item['slug']}.mp4"
    found = find_posted(http, ig, token, item["caption"])    # always first: a lost record must not post twice
    if found:
        return found
    try:
        size = http.size(url)
    except Exception as e:  # noqa: BLE001
        raise PostError(f"video check: {type(e).__name__}") from None
    if size is None:
        raise PostError("the video is not on the media site yet")
    if size != item["bytes"]:
        raise PostError(f"the video on the media site is not the checked file ({size} bytes, expected {item['bytes']})")
    pics = [{"thumb_offset": str(COVER_MS)}]                  # a frame of the video ...
    if item.get("cover"):                                    # ... after the Reel's own cover, if Instagram takes it
        pics.insert(0, {"cover_url": url[:-4] + ".jpg"})
    for i, pic in enumerate(pics):
        try:
            cid = prepare(http, ig, token, url, item, pic, sleep)
            break
        except PostError:
            if i == len(pics) - 1:
                raise
    found = find_posted(http, ig, token, item["caption"])    # Cloudflare may have posted it while we waited
    if found:
        return found
    mid = api(http, "POST", f"{ig}/media_publish", "publish", creation_id=cid, access_token=token)["id"]
    try:
        link = api(http, "GET", mid, "link", fields="permalink", access_token=token).get("permalink", "")
    except PostError:
        link = ""                                            # it is live; a missing link is not a failure
    return {"id": mid, "permalink": link}


def due(queue: list[dict], cfg: dict, now: dt.datetime, early: bool = False) -> tuple[dict | None, str]:
    """The Reel to post now, or None and why not."""
    now = now.astimezone(IST)
    if not early and now.strftime("%H:%M") < cfg["post_after"]:
        return None, f"before {cfg['post_after']} India time"
    if any((q.get("posted_at") or "")[:10] == now.date().isoformat() for q in queue):
        return None, "today's Reel is already out"
    item = next((q for q in queue if q["status"] == "ready"), None)
    return item, "" if item else "no Reel is ready"


def run(root: Path, http, token: str, now: dt.datetime, dry: bool = False, sleep=time.sleep,
        early: bool = False) -> tuple[int, str]:
    cfg = json.loads((root / "config.json").read_text(encoding="utf-8"))
    qpath = root / "queue.json"
    queue = json.loads(qpath.read_text(encoding="utf-8"))
    item, why = due(queue, cfg, now, early)
    left = sum(q["status"] == "ready" for q in queue)
    if dry:
        return 0, (f"DRY RUN: would post {item['slug']}" if item else f"DRY RUN: nothing ({why})") + f"; {left} ready"
    if not cfg["live"]:
        return 0, "switched off (config.json live: false)"
    needs, msg, code = [], why, 0
    if item and cfg["instagram_id"] and token:
        try:
            there = reconcile(http, cfg["instagram_id"], token, queue)
        except PostError:
            there = []                                       # publish() checks again, and reports what is wrong
        if there:
            qpath.write_text(json.dumps(queue, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            left = sum(q["status"] == "ready" for q in queue)
            item, why = due(queue, cfg, now, early)
            msg = f"already on Instagram: {', '.join(there)}" + (f"; {why}" if why else "")
    if item:
        try:
            if not (cfg["instagram_id"] and token):
                raise PostError("instagram_id or INSTAGRAM_TOKEN is not set")
            got = publish(http, cfg, token, item, sleep)
            item.update(status="posted", posted_at=now.astimezone(IST).isoformat(timespec="seconds"),
                        media_id=got.get("id"), permalink=got.get("permalink"), error=None)
            left -= 1
            msg = f"posted {item['slug']} {got.get('permalink') or ''}"
        except PostError as e:
            item["error"], msg, code = str(e), f"FAILED {item['slug']}: {e}", 1
            needs.append(f"**{item['slug']} did not post:** {e}. It tries again every half hour until 22:35, then tomorrow.")
        qpath.write_text(json.dumps(queue, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if left < cfg["low_stock"]:
        needs.append(f"**Only {left} Reels left.** New scripts need your sign-off.")
    if needs:
        (root / "needs-you.md").write_text("\n\n".join(needs) + "\n", encoding="utf-8")
    return code, msg


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--early", action="store_true")
    p.add_argument("--now")
    a = p.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now) if a.now else dt.datetime.now(IST)
    code, msg = run(ROOT, Http(), os.environ.get("INSTAGRAM_TOKEN", ""), now, a.dry_run, early=a.early)
    print(msg)
    return code


if __name__ == "__main__":
    sys.exit(main())
