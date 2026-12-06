"""End-to-end check of a running deployment.

    python scripts/smoke.py https://text-analyzer-beige.vercel.app

Logs in as SMOKE_EMAIL / SMOKE_PASSWORD (signs up on first run), submits the
sample texts, then checks the analysis, history, detail, cookie flags and logout.
Exits non-zero on the first failure. Each run makes one real AI call.
"""
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).parents[1]


def check(ok: bool, label: str, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + label + (f"  ({detail})" if detail != "" else ""))
    if not ok:
        sys.exit(1)


def main(base: str) -> None:
    email, password = os.environ["SMOKE_EMAIL"], os.environ["SMOKE_PASSWORD"]
    samples = json.loads((ROOT / "app" / "static" / "samples.json").read_text())
    c = httpx.Client(base_url=base, timeout=90)

    check(c.get("/health").json() == {"status": "ok"}, "health")
    check(c.get("/docs").status_code == 200, "swagger at /docs")
    check(c.get("/submissions").status_code == 401, "history needs login")

    r = c.post("/auth/login", json={"email": email, "password": password})
    if r.status_code == 401:
        r = c.post("/auth/signup", json={"email": email, "password": password})
    check(r.status_code in (200, 201), "login or signup", r.status_code)
    cookie = r.headers.get("set-cookie", "")
    if base.startswith("https"):
        check("httponly" in cookie.lower() and "secure" in cookie.lower(), "cookie is HttpOnly + Secure")

    r = c.post("/submissions", json={"texts": samples})
    check(r.status_code == 201, "submit 10 texts", f"{r.status_code} {r.text[:200]}")
    sub = r.json()
    analysis = sub["analysis"]
    words = len(analysis["analysis_text"].split())
    check(words <= 100 and words == analysis["word_count"], "analysis within 100 words", words)
    check(len(sub["items"]) == 10, "10 items stored")
    print("     model:", analysis["model_used"], "| from_cache:", analysis["from_cache"])
    print("     analysis:", analysis["analysis_text"])

    again = c.post("/submissions", json={"texts": samples})
    check(again.status_code == 201 and again.json()["analysis"]["from_cache"], "identical resubmit reuses analysis (no AI call)")

    history = c.get("/submissions").json()
    check(history["items"][0]["id"] == again.json()["id"], "newest submission first in history")
    check(c.get(f"/submissions/{sub['id']}").json()["id"] == sub["id"], "detail view")

    check(c.post("/auth/logout").status_code == 204, "logout")
    check(c.get("/submissions").status_code == 401, "history locked after logout")


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000")
