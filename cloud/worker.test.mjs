import test from "node:test";
import assert from "node:assert/strict";
import { run, next, Clock } from "./worker.mjs";


const NOW = Date.parse("2026-12-12T13:30:00Z");            // 19:00 India time
function world({ page = [], github = true, live = true, assetOk = true, status = "FINISHED", queue, late, coverOk = true } = {}) {
  const calls = [];
  const files = { "config.json": { live, instagram_id: "1", media_base: "https://gh" },
    "queue.json": queue || [{ slug: "h", caption: "H", bytes: 5, status: "hold" }, { slug: "a", caption: "A", bytes: 5, status: "ready" }, { slug: "b", caption: "B", bytes: 5, status: "ready" }] };
  const js = (d, s = 200) => new Response(JSON.stringify(d), { status: s });
  const f = async (url, init = {}) => {
    url = String(url); calls.push([init.method || "GET", url, String(init.body || "")]);
    if (url.startsWith("https://raw.")) { if (!github) throw new Error("down"); return js(files[url.split("/").pop()]); }
    if (url.includes("/1/media?")) { const n = calls.filter((c) => c[1].includes("/1/media?")).length; return js({ data: late && n > 1 ? late : page }); }
    if (url.endsWith("media_publish")) return js({ id: "M" });
    if (url.endsWith("/1/media")) { if (!coverOk && calls.at(-1)[2].includes("cover_url")) return js({ error: { code: 9004 } }, 400);
      if (!assetOk && calls.at(-1)[2].includes("cf%2F")) return js({ error: { code: 9004 } }, 400); return js({ id: "C" }); }
    return js({ status_code: status });
  };
  const env = { INSTAGRAM_TOKEN: "SECRET", BASE: "https://cf", ASSETS: { fetch: async (r) => js(files[new URL(r.url).pathname.slice(1)]) } };
  return { go: (now = NOW) => run(env, f, now, async () => {}), calls, pub: () => calls.filter((c) => c[1].endsWith("media_publish")).length };
}
test("posts the first ready Reel, skips a held one, labels it AI, keeps the token out of URLs", async () => {
  const w = world(); assert.equal(await w.go(), "posted a"); assert.equal(w.pub(), 1);
  const c = w.calls.find((c) => c[0] === "POST" && c[1].endsWith("/1/media"))[2];
  assert.match(c, /is_ai_generated=true/); assert.match(c, /cf%2Fa\.mp4/);
  assert.ok(w.calls.every((c) => !(c[1] + c[2]).includes("SECRET")));
});
test("GitHub completely down: still posts, from the copy here", async () => { const w = world({ github: false }); assert.equal(await w.go(), "posted a"); });
test("our video missing: uses GitHub's", async () => { const w = world({ assetOk: false }); await w.go(); assert.ok(w.calls.some((c) => c[2].includes("gh%2Fa.mp4"))); });
test("already out today: nothing", async () => { const w = world({ page: [{ caption: "A", timestamp: "2026-12-11T20:00:00+0000" }] }); await w.go(); assert.equal(w.pub(), 0); });   // 01:30 on the 12th in India
test("out yesterday: the next one, even from an old queue", async () => { const w = world({ page: [{ caption: "A", timestamp: "2026-12-11T13:30:00+0000" }] }); assert.equal(await w.go(), "posted b"); });
test("switched off: nothing", async () => { const w = world({ live: false }); await w.go(); assert.equal(w.pub(), 0); });
test("GitHub posted it while we waited: nothing", async () => { const w = world({ late: [{ caption: "A", timestamp: "2026-12-12T13:31:00+0000" }] }); await w.go(); assert.equal(w.pub(), 0); });
test("a bad video is an error, never a publish", async () => { const w = world({ status: "ERROR" }); await assert.rejects(w.go()); assert.equal(w.pub(), 0); });
test("ten days away: ten different Reels, GitHub down throughout", async () => {
  const page = [], queue = [...Array(13)].map((_, i) => ({ slug: `s${i}`, caption: `C${i}`, bytes: 5, status: "ready" }));
  const out = [];
  for (let d = 0; d < 11; d++) { const now = NOW + d * 86400e3, r = await world({ page, github: false, queue }).go(now);
    out.push(r); page.unshift({ caption: `C${r.match(/\d+/)[0]}`, timestamp: new Date(now).toISOString() }); }
  assert.equal(new Set(out).size, 11);
});

test("the timer: 19:00, then 19:15, then tomorrow 19:00, India time", () => {
  const z = (s) => Date.parse(s), n = (s) => new Date(next(z(s))).toISOString();
  assert.equal(n("2026-12-12T00:00:00Z"), "2026-12-12T13:30:00.000Z");
  assert.equal(n("2026-12-12T13:30:00Z"), "2026-12-12T13:45:00.000Z");
  assert.equal(n("2026-12-12T13:45:01Z"), "2026-12-13T13:30:00.000Z");
});
test("a failed run never stops the timer", async () => {
  const m = new Map(); let alarm;
  const storage = { setAlarm: async (t) => { alarm = t; }, put: async (k, v) => m.set(k, v) };
  globalThis.fetch = async () => { throw new Error("offline"); };
  await new Clock({ storage }, { ASSETS: { fetch: async () => { throw new Error("x"); } } }).alarm().catch(() => assert.fail("threw"));
  assert.ok(alarm > Date.now() && /FAILED/.test(m.get("last")));
});

// Pavan, 10 Dec 2026: "every reel should have interesting thumbnail"
const covered = [{ slug: "a", caption: "A", bytes: 5, cover: 3, status: "ready" }];
test("a Reel with a cover sends our cover, not a frame", async () => {
  const w = world({ queue: covered }); assert.equal(await w.go(), "posted a");
  const c = w.calls.find((c) => c[0] === "POST" && c[1].endsWith("/1/media"))[2];
  assert.match(c, /cover_url=https%3A%2F%2Fcf%2Fa\.jpg/); assert.doesNotMatch(c, /thumb_offset/);
});
test("a cover Instagram can't fetch anywhere: still posts, with a frame", async () => {
  const w = world({ queue: covered, coverOk: false }); assert.equal(await w.go(), "posted a");
  const made = w.calls.filter((c) => c[0] === "POST" && c[1].endsWith("/1/media")).map((c) => c[2]);
  assert.equal(made.length, 3); assert.match(made[2], /thumb_offset=2500/); assert.equal(w.pub(), 1);
});
test("no cover: a frame, as before", async () => {
  const w = world(); await w.go();
  assert.match(w.calls.find((c) => c[0] === "POST" && c[1].endsWith("/1/media"))[2], /thumb_offset=2500/);
});
