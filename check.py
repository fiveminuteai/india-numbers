"""Connection check: which Instagram account can the saved token reach? Posts nothing and never prints the token."""
import os
import sys

import requests

G, T = "https://graph.facebook.com/v26.0", os.environ["INSTAGRAM_TOKEN"].strip()
H = {"Authorization": f"Bearer {T}"}


def get(path, **p):
    r = requests.get(f"{G}/{path}", params=p, headers=H, timeout=30)
    try:
        d = r.json()
    except ValueError:
        sys.exit(f"{path}: HTTP {r.status_code}, not JSON")
    if "error" in d:
        e = d["error"]
        print(path, "error", e.get("code"), e.get("error_subcode"), str(e.get("message")).replace(T, "[token]"))
        return {}
    return d


# the token goes in a POST body, so it can't land in a URL or a log
r = requests.post(f"{G}/debug_token", data={"input_token": T, "method": "get"}, headers=H, timeout=30).json()
d = r.get("data", {})
print("app", d.get("application"), "| valid", d.get("is_valid"), "| expires", d.get("expires_at"), "| scopes", d.get("scopes"))
if "error" in r:
    print("debug_token error", r["error"].get("code"), str(r["error"].get("message")).replace(T, "[token]"))
ids = {i for g in d.get("granular_scopes", []) if g["scope"].startswith("instagram") for i in g.get("target_ids", [])}
ids |= {a["id"] for a in get("me/assigned_instagram_accounts").get("data", [])} if not ids else set()
print("candidate ids", sorted(ids))
for i in sorted(ids):
    a = get(i, fields="id,username,media_count")
    print("account", a)
    if a:
        print("limit", get(f"{i}/content_publishing_limit", fields="quota_usage,config"))
import json  # noqa: E402
q = json.load(open("queue.json", encoding="utf-8"))
for i in sorted(ids):
    for m in get(f"{i}/media", fields="caption,timestamp,permalink", limit="5").get("data", []):
        print(m["timestamp"], m["permalink"], "caption matches:", [x["slug"] for x in q if x["caption"].strip() == m["caption"].strip()])
