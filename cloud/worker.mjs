// India in numbers, the first poster: a Cloudflare Worker that puts out one Reel at 19:00 India time (19:15 if that
// failed). GitHub (post.py) is the backup from 19:35. It keeps no record of its own: Instagram is the record, so the
// two can't post the same Reel. Queue and off switch come from GitHub when it answers, else from the copy deployed here.
const API = "https://graph.facebook.com/v26.0";
const RAW = "https://raw.githubusercontent.com/fiveminuteai/india-numbers/main/";
const day = (t) => new Date(t + 5.5 * 3600e3).toISOString().slice(0, 10);          // the date in India
const safe = (s) => String(s || "").replace(/https?:\/\/\S+|[\w-]{24,}/g, "...").slice(0, 160);

export async function meta(env, f, method, path, params = {}) {
  const url = `${API}/${path}`, p = new URLSearchParams(params);
  const init = { method, headers: { Authorization: `Bearer ${env.INSTAGRAM_TOKEN}` } };
  if (method === "POST") init.body = p;
  let r, d;
  try {
    r = await f(method === "POST" ? url : `${url}?${p}`, init);
    d = await r.json();
  } catch (e) { throw new Error(`${path.split("/").pop()}: no answer`); }
  if (!r.ok || d.error) throw new Error(`${path.split("/").pop()}: HTTP ${r.status} (Meta ${d.error?.code}) ${safe(d.error?.message)}`);
  return d;
}

async function file(env, f, name) {
  try {
    const r = await f(RAW + name, { signal: AbortSignal.timeout(8000) });
    if (r.ok) return await r.json();
  } catch { /* GitHub is down: use our own copy */ }
  return (await env.ASSETS.fetch(new Request(`https://assets.local/${name}`))).json();
}

// What to post now: {item} or {why}
export async function plan(env, f, now) {
  const [cfg, queue] = [await file(env, f, "config.json"), await file(env, f, "queue.json")];
  if (!cfg.live) return { why: "switched off" };
  const page = (await meta(env, f, "GET", `${cfg.instagram_id}/media`, { fields: "id,caption,timestamp", limit: "50" })).data || [];
  const when = (q) => page.find((m) => (m.caption || "").trim() === q.caption.trim())?.timestamp;
  const iso = (s) => Date.parse(s.replace(/\+0000$/, "Z"));
  // GitHub's record counts too: Instagram can be slow to list a new post
  if (queue.some((q) => (when(q) && day(iso(when(q))) === day(now)) || (q.posted_at || "").startsWith(day(now))))
    return { cfg, why: "today's Reel is already out" };
  const item = queue.find((q) => q.status === "ready" && !when(q));
  return item ? { cfg, item } : { cfg, why: "no Reel is ready" };
}

async function prepare(env, f, ig, item, video_url, sleep, cover_url) {
  const pic = cover_url ? { cover_url } : { thumb_offset: "2500" };   // our cover, else a frame 2.5 s in
  const { id } = await meta(env, f, "POST", `${ig}/media`, {
    media_type: "REELS", video_url, caption: item.caption, share_to_feed: "true", ...pic, is_ai_generated: "true" });
  for (let i = 0; i < 12; i++) {                             // 3 minutes; a Worker may make only 50 calls
    const s = (await meta(env, f, "GET", id, { fields: "status_code" })).status_code;
    if (s === "FINISHED") return id;
    if (s === "ERROR" || s === "EXPIRED") throw new Error(`Instagram could not prepare the video (${s})`);
    await sleep(15000);
  }
  throw new Error("Instagram was still preparing the video after 3 minutes");
}

export async function run(env, f = fetch, now = Date.now(), sleep = (ms) => new Promise((r) => setTimeout(r, ms))) {
  const { cfg, item, why } = await plan(env, f, now);
  if (!item) return why;
  const ig = cfg.instagram_id;
  let id, bad;
  // our copy of the video, else GitHub's; with the Reel's cover, and last of all without it
  const tries = [env.BASE, cfg.media_base].map((b) => [b, item.cover ? `${b}/${item.slug}.jpg` : undefined]);
  if (item.cover) tries.push([cfg.media_base, undefined]);
  for (const [base, cover] of tries) {
    try { id = await prepare(env, f, ig, item, `${base}/${item.slug}.mp4`, sleep, cover); break; } catch (e) { bad = e; }
  }
  if (!id) throw bad;
  if ((await plan(env, f, now)).item?.slug !== item.slug) return "someone else posted it meanwhile";
  await meta(env, f, "POST", `${ig}/media_publish`, { creation_id: id });
  return `posted ${item.slug}`;
}

// The next 19:00 or 19:15 in India after t
export const next = (t) => {
  const d0 = Math.floor(t / 86400e3) * 86400e3;
  return [13.5, 13.75, 37.5].map((h) => d0 + h * 3600e3).find((x) => x > t);
};

// The timer is an alarm that sets the next one before it works. (The account's 5 free cron triggers are all taken.)
export class Clock {
  constructor(state, env) { this.state = state; this.env = env; }
  async alarm() {
    const st = this.state.storage;
    await st.setAlarm(next(Date.now()));
    let r;
    try { r = await run(this.env); } catch (e) { r = `FAILED ${safe(e.message)}`; }   // never throw: 19:15 retries, then GitHub
    console.log(r);
    await st.put("last", `${new Date().toISOString()} ${r}`);
  }
  async fetch(req) {
    if (new URL(req.url).pathname === "/rehearse") return this.rehearse();
    return this.status();
  }
  // Only when deployed with --var REHEARSE:yes, once in ten minutes: the next Reel, all the way except publishing.
  async rehearse() {
    const st = this.state.storage;
    if (Date.now() - ((await st.get("rehearsed")) || 0) < 600e3) return new Response("wait\n", { status: 429 });
    await st.put("rehearsed", Date.now());
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    try {
      const { cfg, item } = await plan(this.env, fetch, Date.now() + 86400e3);    // what tomorrow would post
      const out = [];
      for (const base of [this.env.BASE, cfg.media_base]) {
        const t = Date.now();
        try { await prepare(this.env, fetch, cfg.instagram_id, item, `${base}/${item.slug}.mp4`, sleep); out.push(`${item.slug} from ${base === this.env.BASE ? "Cloudflare" : "GitHub"}: ready in ${Math.round((Date.now() - t) / 1000)} s`); }
        catch (e) { out.push(`FAILED: ${safe(e.message)}`); }
      }
      return new Response(out.join("\n") + "\nnothing published\n");
    } catch (e) { return new Response(`FAILED: ${safe(e.message)}\n`); }
  }
  async status() {                              // status: posts nothing; starts the timer if it isn't running
    const st = this.state.storage;
    let at = await st.getAlarm();
    if (!at) await st.setAlarm(at = next(Date.now()));
    const seen = (await st.get("seen")) || { at: 0 };
    if (Date.now() - seen.at > 300e3) {
      seen.at = Date.now();
      try { const p = await plan(this.env, fetch, Date.now()); seen.text = p.item ? `ok, next: ${p.item.slug}` : `ok, ${p.why}`; }
      catch (e) { seen.text = `problem: ${safe(e.message)}`; }
      await st.put("seen", seen);
    }
    return new Response(`${seen.text}
alarm ${new Date(at).toISOString()}
last ${(await st.get("last")) || "none yet"}
`);
  }
}

export default {
  async fetch(req, env) {
    const path = new URL(req.url).pathname;
    if (path !== "/status" && !(path === "/rehearse" && env.REHEARSE === "yes")) return new Response("not found", { status: 404 });
    return env.CLOCK.get(env.CLOCK.idFromName("clock")).fetch(req);
  },
};
