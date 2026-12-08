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

export async function run(env, f = fetch, now = Date.now(), sleep = (ms) => new Promise((r) => setTimeout(r, ms))) {
  const { cfg, item, why } = await plan(env, f, now);
  if (!item) return why;
  const ig = cfg.instagram_id, url = `${env.BASE}/${item.slug}.mp4`;
  const head = await f(url, { method: "HEAD" }).catch(() => null);
  const ours = head?.ok && Number(head.headers.get("content-length")) === item.bytes;
  const { id } = await meta(env, f, "POST", `${ig}/media`, {
    media_type: "REELS", video_url: ours ? url : `${cfg.media_base}/${item.slug}.mp4`, caption: item.caption,
    share_to_feed: "true", thumb_offset: "2500", is_ai_generated: "true" });
  for (let i = 0; ; i++) {
    const s = (await meta(env, f, "GET", id, { fields: "status_code" })).status_code;
    if (s === "FINISHED") break;
    if (s === "ERROR" || s === "EXPIRED") throw new Error(`Instagram could not prepare the video (${s})`);
    if (i >= 19) throw new Error("Instagram was still preparing the video after 5 minutes");
    await sleep(15000);
  }
  if ((await plan(env, f, now)).item?.slug !== item.slug) return "someone else posted it meanwhile";
  await meta(env, f, "POST", `${ig}/media_publish`, { creation_id: id });
  return `posted ${item.slug}`;
}

let seen = { at: 0, text: "" };
export default {
  async scheduled(_c, env, ctx) {
    console.log(await run(env).catch((e) => { console.error(`FAILED ${e.message}`); throw e; }));
  },
  async fetch(req, env) {                       // /status: can it reach Instagram, and what is next? Posts nothing.
    if (new URL(req.url).pathname !== "/status") return new Response("not found", { status: 404 });
    if (Date.now() - seen.at > 300e3) {
      let text;
      try { const p = await plan(env, fetch, Date.now()); text = p.item ? `ok, next: ${p.item.slug}` : `ok, ${p.why}`; }
      catch (e) { text = `problem: ${safe(e.message)}`; }
      seen = { at: Date.now(), text };
    }
    return new Response(seen.text + "\n");
  },
};
