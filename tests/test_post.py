import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import post as P  # noqa: E402

T = dt.datetime(2026, 12, 12, 19, 5, tzinfo=P.IST)


class Fake:
    """Meta, with each call recorded. recent: what is already on the page; fail: the call that errors."""
    def __init__(self, recent=(), size=100, fail=None):
        self.recent, self.bytes, self.fail, self.calls = list(recent), size, fail, []

    def call(self, method, url, params):
        path = url[len(P.API) + 1:]
        self.calls.append((method, path, params))
        if self.fail and self.fail in path:
            return 400, {"error": {"code": 200, "message": "blocked https://x/?t=" + "S" * 40}}
        if method == "GET" and path.endswith("/media"):
            return 200, {"data": self.recent}
        if path.endswith("media_publish"):
            return 200, {"id": "M1"}
        if method == "POST":
            return 200, {"id": "C1"}
        return 200, {"status_code": "FINISHED", "permalink": "https://www.instagram.com/reel/x/"}

    def size(self, url):
        return self.bytes

    def published(self):
        return sum(p.endswith("media_publish") for _, p, _ in self.calls)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"live": True, "instagram_id": "1", "media_base": "https://m",
                                                      "post_after": "19:00", "low_stock": 1}))
    (tmp_path / "queue.json").write_text(json.dumps(
        [{"slug": s, "caption": f"cap {s}", "bytes": 100, "status": st}
         for s, st in [("held", "hold"), ("a", "ready"), ("b", "ready"), ("c", "ready")]]))
    return tmp_path


def go(root, http, now=T, token="TOKEN"):
    return P.run(root, http, token, now, sleep=lambda s: None)


def status(root):
    return {q["slug"]: q["status"] for q in json.loads((root / "queue.json").read_text(encoding="utf-8"))}


def test_one_reel_a_day_in_order_and_a_held_one_is_skipped(root):
    h = Fake()
    assert go(root, h)[0] == 0 and status(root) == {"held": "hold", "a": "posted", "b": "ready", "c": "ready"}
    go(root, h, T + dt.timedelta(minutes=30))
    assert h.published() == 1                                         # the later tries post nothing
    go(root, h, T + dt.timedelta(days=5))                              # days missed: one Reel, not a burst
    assert h.published() == 2 and status(root)["c"] == "ready"


def test_it_waits_for_the_time_and_the_day_is_the_india_day(root):
    h = Fake()
    go(root, h, T.replace(hour=18, minute=59))
    assert h.calls == []
    go(root, h, dt.datetime(2026, 12, 12, 13, 35, tzinfo=dt.timezone.utc))      # 19:05 in India
    assert h.published() == 1


def test_already_on_the_page_is_recorded_not_posted_twice(root):
    h = Fake(recent=[{"id": "9", "caption": "cap a", "permalink": "https://p"}])
    go(root, h)
    assert h.published() == 0 and status(root)["a"] == "posted"


def test_if_the_page_cannot_be_read_nothing_is_posted(root):
    h = Fake(fail="1/media")
    assert go(root, h)[0] == 1 and h.published() == 0


@pytest.mark.parametrize("size", [None, 99])
def test_a_missing_or_different_video_is_refused(root, size):
    h = Fake(size=size)
    code, msg = go(root, h)
    assert code == 1 and h.published() == 0 and status(root)["a"] == "ready"
    assert (root / "needs-you.md").exists()


def test_a_failure_keeps_the_reel_and_leaks_nothing(root):
    h = Fake(fail="media_publish")
    code, msg = go(root, h)
    assert code == 1 and status(root)["a"] == "ready"
    text = msg + (root / "needs-you.md").read_text() + (root / "queue.json").read_text()
    assert "https://x" not in text and "SSSS" not in text and "TOKEN" not in text


def test_every_reel_carries_the_ai_label(root):
    h = Fake()
    go(root, h)
    made = [p for m, path, p in h.calls if m == "POST" and path == "1/media"]
    assert made[0]["is_ai_generated"] == "true"


def test_switched_off_or_dry_calls_nothing(root):
    h = Fake()
    P.run(root, h, "t", T, dry=True)
    c = json.loads((root / "config.json").read_text())
    (root / "config.json").write_text(json.dumps({**c, "live": False}))
    go(root, h)
    assert h.calls == [] and status(root)["a"] == "ready"


def test_low_stock_asks_for_more(root):
    c = json.loads((root / "config.json").read_text())
    (root / "config.json").write_text(json.dumps({**c, "low_stock": 5}))
    go(root, Fake())
    assert "Only 2 Reels left" in (root / "needs-you.md").read_text()


def test_early_skips_the_wait_but_never_the_one_a_day_rule():
    import datetime as dt
    import post
    now = dt.datetime(2026, 12, 9, 2, 0, tzinfo=post.IST)
    q = [{"slug": "a", "status": "ready"}]
    assert post.due(q, {"post_after": "19:00"}, now)[0] is None
    assert post.due(q, {"post_after": "19:00"}, now, early=True)[0]["slug"] == "a"
    q.insert(0, {"slug": "b", "status": "posted", "posted_at": "2026-12-09T01:00:00+05:30"})
    assert post.due(q, {"post_after": "19:00"}, now, early=True)[0] is None


def test_a_reel_cloudflare_already_posted_today_means_nothing_more_goes_out(root):
    h = Fake(recent=[{"id": "9", "caption": "cap a", "permalink": "p", "timestamp": "2026-12-12T13:30:40+0000"}])
    code, msg = go(root, h)
    assert code == 0 and "already on Instagram: a" in msg and h.published() == 0
    assert status(root)["a"] == "posted" and status(root)["b"] == "ready"


def test_a_reel_cloudflare_posted_yesterday_is_recorded_and_the_next_goes_out(root):
    h = Fake(recent=[{"id": "9", "caption": "cap a", "permalink": "p", "timestamp": "2026-12-11T13:30:40+0000"}])
    assert go(root, h)[0] == 0 and h.published() == 1
    assert status(root) == {"held": "hold", "a": "posted", "b": "posted", "c": "ready"}


def test_a_reel_posted_elsewhere_while_instagram_prepares_ours_is_not_posted_again(root):
    h = Fake()

    def wait(_):
        h.recent = [{"id": "9", "caption": "cap a", "permalink": "p"}]
    real, states = h.call, iter(["IN_PROGRESS", "FINISHED"])

    def call(method, url, params):
        return (200, {"status_code": next(states)}) if url.endswith("/C1") else real(method, url, params)
    h.call = call
    assert P.run(root, h, "TOKEN", T, sleep=wait)[0] == 0
    assert h.published() == 0 and status(root)["a"] == "posted"


def test_stats_say_unknown_when_views_cannot_be_read():
    import stats
    h = Fake(recent=[{"id": "9", "permalink": "p", "like_count": 2, "comments_count": 0}], fail="insights")
    r = stats.results(h, "1", "T", T)[0]
    assert r["views"] is None and r["likes"] == 2 and r["as_of"].endswith("+05:30") and h.published() == 0


def _with_cover(root):
    q = json.loads((root / "queue.json").read_text(encoding="utf-8"))
    for r in q:
        r["cover"] = 50
    (root / "queue.json").write_text(json.dumps(q))


def test_a_reel_with_a_cover_sends_it_and_no_frame(root):
    # Pavan, 10 Dec 2026: "every reel should have interesting thumbnail"
    _with_cover(root)
    h = Fake()
    go(root, h)
    made = [p for m, path, p in h.calls if m == "POST" and path == "1/media"]
    assert made[0]["cover_url"] == "https://m/a.jpg" and "thumb_offset" not in made[0]


def test_a_cover_instagram_refuses_still_posts_with_a_frame(root):
    _with_cover(root)

    class Refuses(Fake):
        def call(self, method, url, params):
            if method == "GET" and url.endswith("/C1"):
                return 200, {"status_code": "ERROR"}
            if method == "POST" and "cover_url" not in params and url.endswith("1/media"):
                self.calls.append((method, url[len(P.API) + 1:], params))
                return 200, {"id": "C2"}
            return super().call(method, url, params)
    h = Refuses()
    go(root, h)
    made = [p for m, path, p in h.calls if m == "POST" and path == "1/media"]
    assert "cover_url" in made[0] and made[1]["thumb_offset"] and h.published() == 1


def test_a_reel_without_a_cover_keeps_the_frame(root):
    h = Fake()
    go(root, h)
    made = [p for m, path, p in h.calls if m == "POST" and path == "1/media"]
    assert "cover_url" not in made[0] and made[0]["thumb_offset"]


def test_stats_add_watch_time_and_stay_unknown_when_refused():
    import stats

    class H:
        def __init__(self, ok):
            self.ok = ok

        def call(self, method, url, params):
            assert method == "GET"
            if url.endswith("/media"):
                return 200, {"data": [{"id": "9", "permalink": "p"}]}
            if params["metric"] == "views":
                return 200, {"data": [{"name": "views", "values": [{"value": 7}]}]}
            if not self.ok:
                return 400, {"error": {"code": 100, "message": "no"}}
            return 200, {"data": [{"name": "ig_reels_avg_watch_time", "values": [{"value": 8100}]},
                                  {"name": "shares", "values": [{"value": 2}]}]}
    r = stats.results(H(True), "1", "T", T)[0]
    assert (r["views"], r["avg_watch_ms"], r["shares"], r["reach"]) == (7, 8100, 2, None)
    r = stats.results(H(False), "1", "T", T)[0]
    assert r["views"] == 7 and r["avg_watch_ms"] is None


def test_the_look_test_pairs_neighbours_and_waits_for_the_same_age():
    import look_test as K
    q = [{"slug": s, "look": l, "permalink": s, "status": "posted", "posted_at": f"2026-12-{d}T19:00:00+05:30"}
         for s, l, d in (("a", "night", 16), ("b", "ledger", 17), ("c", "night", 18), ("d", "ledger", 19))]
    hist = [("a", "2026-12-17T16:00:00+05:30", {"views": 1}), ("a", "2026-12-18T16:00:00+05:30", {"views": 100}),
            ("a", "2026-12-30T16:00:00+05:30", {"views": 900}), ("b", "2026-12-19T16:00:00+05:30", {"views": 150}),
            ("c", "2026-12-20T16:00:00+05:30", {"views": 90})]
    s = K.scores(q, hist)
    assert s["a"]["views"] == 100 and "d" not in s        # 36 h old at first, not the early or the latest count
    assert K.pairs(q, s) == [("a", "b")]
    held = [{"slug": "x", "look": "night", "status": "posted"}, {"slug": "y", "look": "ledger", "status": "hold"}, *q]
    assert K.pairs(held, s) == [("a", "b")]               # measles, held 17 Dec 2026
    assert K.verdict([(100, 150)] * 5).startswith("too early")
    assert K.verdict([(100, 150)] * 9 + [(150, 100)] * 2).startswith("ledger")
    assert K.verdict([(100, 110)] * 11).startswith("no clear")
