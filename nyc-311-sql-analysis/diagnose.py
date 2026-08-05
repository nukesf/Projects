#!/usr/bin/env python3
"""
Isolates why the Socrata fetch is refused. Run:  python diagnose.py

Tests four request shapes against a 1-row query and reports which succeed, so you
know whether the problem is the token, the headers, or the network.
"""

import os

import requests

URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
PARAMS = {"$limit": 1}
UA = "nyc311-sql-analysis/1.0 (+https://github.com/nukesf)"

raw = os.environ.get("SODA_APP_TOKEN")
token = (raw or "").strip().strip('"').strip("'")

print("=" * 62)
print("Token in environment :", "yes" if raw else "NO")
if raw:
    print("  raw length         :", len(raw))
    print("  cleaned length     :", len(token))
    print("  cleaned ends with  :", "..." + token[-4:] if len(token) >= 4 else "(too short)")
    if raw != token:
        print("  ! Quotes or spaces were included — that alone can cause 403.")
print("=" * 62)

cases = [
    ("no token, no custom UA", {}),
    ("no token, custom UA", {"User-Agent": UA}),
]
if token:
    cases += [
        ("token, no custom UA", {"X-App-Token": token}),
        ("token + custom UA", {"X-App-Token": token, "User-Agent": UA}),
    ]

results = {}
for label, headers in cases:
    try:
        r = requests.get(URL, params=PARAMS, headers=headers, timeout=60)
        ok = r.ok
        note = "OK" if ok else f"HTTP {r.status_code}: {r.text[:160]}"
    except Exception as exc:
        ok, note = False, f"EXCEPTION: {type(exc).__name__}: {exc}"
    results[label] = ok
    print(f"{'PASS' if ok else 'FAIL'}  {label:24s}  {note}")

print("=" * 62)
any_no_token = any(v for k, v in results.items() if k.startswith("no token"))
any_token = any(v for k, v in results.items() if k.startswith("token"))

if not any(results.values()):
    print("Nothing worked. This is network-level — VPN, corporate proxy, firewall, or\n"
          "DNS filtering. Try a different network or disable the VPN and re-run.")
elif any_no_token and token and not any_token:
    print("Requests work WITHOUT the token and fail WITH it. Your token is invalid.\n"
          "Fix: run  Remove-Item Env:SODA_APP_TOKEN  then re-run the fetch, or\n"
          "generate a fresh token at\n"
          "https://data.cityofnewyork.us/profile/edit/developer_settings\n"
          "(copy the App Token, not the Secret Token).")
elif results.get("no token, custom UA") and not results.get("no token, no custom UA"):
    print("The custom User-Agent is what makes it work — the default python-requests\n"
          "UA is being blocked. The patched run.py already sends one.")
else:
    print("Requests succeed. Re-run:  python run.py --fetch")
print("=" * 62)
