// Put the Cloudflare poster up, or refresh its queue and videos: node cloud/deploy.mjs (after `npx wrangler login`)
// Node, not Python: the Store's Python can't see Wrangler's sign-in.
import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const here = path.dirname(fileURLToPath(import.meta.url)), root = path.dirname(here), site = path.join(here, "site");
fs.rmSync(site, { recursive: true, force: true }); fs.mkdirSync(site);
for (const n of ["queue.json", "config.json"]) fs.copyFileSync(path.join(root, n), path.join(site, n));
for (const q of JSON.parse(fs.readFileSync(path.join(root, "queue.json"), "utf8"))) {
  if (q.status === "posted") continue;
  const v = path.join(root, "media", `${q.slug}.mp4`), size = fs.statSync(v).size;
  if (size !== q.bytes || size >= 25 * 2 ** 20) throw new Error(`${q.slug}: wrong size`);
  fs.copyFileSync(v, path.join(site, `${q.slug}.mp4`));
  if (q.cover) {                                             // the Reel's own cover image
    const c = path.join(root, "media", `${q.slug}.jpg`);
    if (fs.statSync(c).size !== q.cover) throw new Error(`${q.slug}: wrong cover size`);
    fs.copyFileSync(c, path.join(site, `${q.slug}.jpg`));
  }
}
const W = "npx --yes wrangler@4.159.0 deploy";
const go = (a) => execSync(`${W} ${a}`, { cwd: here, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] });
const out = process.env.WORKER_URL ? "" : go("");
const url = process.env.WORKER_URL || out.match(/https:\/\/[\w.-]+\.workers\.dev/)?.[0];
if (!url) throw new Error("no workers.dev address");
console.log(go(`--var BASE:${url}`));
console.log(await (await fetch(`${url}/status`)).text());
