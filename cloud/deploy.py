"""Put the Cloudflare poster up (or refresh it): python cloud/deploy.py. Needs `npx wrangler login` once."""
import json, re, shutil, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent; SITE = HERE / "site"
WRANGLER = "wrangler@4.159.0"
shutil.rmtree(SITE, ignore_errors=True); SITE.mkdir()
for n in ("queue.json", "config.json"):
    shutil.copy2(ROOT / n, SITE / n)
for q in json.loads((ROOT / "queue.json").read_text(encoding="utf-8")):
    if q["status"] != "posted":
        v = ROOT / "media" / f"{q['slug']}.mp4"
        assert v.stat().st_size == q["bytes"] < 25 * 2**20, f"{v.name}: wrong size"
        shutil.copy2(v, SITE / v.name)
def deploy(*a):
    r = subprocess.run(["npx.cmd" if sys.platform == "win32" else "npx", "--yes", WRANGLER, "deploy", *a], cwd=HERE,
                       stdout=subprocess.PIPE, stderr=sys.stderr, text=True, encoding="utf-8", errors="replace")
    print(r.stdout)
    if r.returncode: sys.exit(r.returncode)
    m = re.search(r"https://[\w.-]+\.workers\.dev", r.stdout)
    return m and m.group(0)
url = deploy()
if not url: sys.exit("no workers.dev address in the output")
deploy("--var", f"BASE:{url}")
print("Up at", url)
