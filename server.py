#!/usr/bin/env python3
"""Read-only API over the waste feed. Sources are refreshed daily, never on a request.

GET /waste/municipalities.json   all municipalities (slug, name, villages)
GET /waste/<slug>.json           one municipality
GET /waste/health                state and age of the data
"""
import json
import os
import sys
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from build import DATASET, documents, index_entry, national
from extras import EXTRAS, rows

CACHE = os.path.join(os.environ.get("CACHE_DIR", "cache"), "feed.json")
MUNICIPALITIES = 100  # Luxembourg since the 2023 mergers
DAY = 24 * 3600
MAX_AGE = 2 * DAY
PER_MINUTE = 60


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load():
    try:
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def save(cache):
    os.makedirs(os.path.dirname(CACHE) or ".", exist_ok=True)
    with open(CACHE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(CACHE + ".tmp", CACHE)


def extra(commune, now):
    source, fetch = EXTRAS[commune]
    docs = documents(rows(commune, fetch()), now, source, "unspecified")
    if not docs:
        raise RuntimeError("no upcoming dates")
    return docs


def refresh(cache):
    """Refresh every source; a source that fails keeps its last good data. Returns the names that failed."""
    failed = []
    for name in ["national", *EXTRAS]:
        now = now_iso()
        try:
            docs = national(now) if name == "national" else extra(name, now)
            cache[name] = {"at": time.time(), "docs": docs}
        except Exception as e:
            print(f"refresh of {name} failed: {e!r}", file=sys.stderr, flush=True)
            failed.append(name)
    save(cache)
    return failed


def snapshot(cache):
    """Every valid path -> response body. Health is computed per request because it reports ages."""
    docs = {}
    # The national feed goes last: it wins if a municipality joins it later
    for name in [*EXTRAS, "national"]:
        docs.update({d["slug"]: d for d in cache.get(name, {}).get("docs", [])})
    ordered = [docs[s] for s in sorted(docs)]
    pages = {f"/waste/{d['slug']}.json": d for d in ordered}
    pages["/waste/municipalities.json"] = {
        "updated": max((d["updated"] for d in ordered), default=None),
        "source": DATASET, "licence": "CC0 for municipalities with this source; see each file for the others",
        "communes": [index_entry(d) for d in ordered],
    }
    return {path: encode(body) for path, body in pages.items()}


def encode(body):
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()


def health(cache):
    soon = (date.today() + timedelta(days=30)).isoformat()
    ages, stale, slugs = {}, [], set()
    for name in ["national", *EXTRAS]:
        entry = cache.get(name)
        if entry is None:
            stale.append(name)
            continue
        ages[name] = int(time.time() - entry["at"])
        slugs |= {d["slug"] for d in entry["docs"]}
        last = max(d for doc in entry["docs"] for z in doc["zones"] for d, _ in z["dates"])
        if ages[name] > MAX_AGE or last < soon:
            stale.append(name)
    main = cache.get("national")
    return {
        "ok": not stale and len(slugs) == MUNICIPALITIES,
        "updated": main["docs"][0]["updated"] if main else None,
        "age_seconds": max(ages.values(), default=None),
        "municipalities": len(slugs),
        "stale": stale,
    }


class State:
    cache = {}
    pages = {}


def refresh_forever():
    while True:
        cache = dict(State.cache)
        failed = refresh(cache)
        State.cache, State.pages = cache, snapshot(cache)
        print(f"refreshed, failed: {failed or 'none'}", flush=True)
        time.sleep(3600 if failed else DAY)


class Limiter:
    """Fixed one-minute window per client; the counter is dropped every minute, so it stays small."""

    def __init__(self):
        self.lock, self.window, self.hits = threading.Lock(), 0, Counter()

    def allow(self, client):
        with self.lock:
            window = int(time.time() // 60)
            if window != self.window:
                self.window, self.hits = window, Counter()
            self.hits[client] += 1
            return self.hits[client] <= PER_MINUTE


class Handler(BaseHTTPRequestHandler):
    limiter = Limiter()
    timeout = 10
    server_version, sys_version = "waste", ""

    def reply(self, code, body, cache="no-store", **headers):
        self.send_response(code)
        for k, v in {"Content-Type": "application/json; charset=utf-8", "Content-Length": len(body),
                     "Cache-Control": cache, "Access-Control-Allow-Origin": "*",
                     "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex", **headers}.items():
            self.send_header(k, str(v))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        # Only Caddy can reach this port, and it sets the last X-Forwarded-For entry itself
        client = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[-1].strip()
        if not self.limiter.allow(client):
            return self.reply(429, encode({"error": "too many requests"}), **{"Retry-After": 60})
        path = self.path.split("?")[0]
        if path == "/waste/health":
            return self.reply(200, encode(health(State.cache)))
        body = State.pages.get(path)  # exact match against known paths, never a file name
        if body is None:
            return self.reply(404, encode({"error": "not found"}))
        self.reply(200, body, "public, max-age=3600")

    do_HEAD = do_GET

    def not_allowed(self):
        self.close_connection = True  # the request body is not read
        self.reply(405, encode({"error": "method not allowed"}), Allow="GET, HEAD", Connection="close")

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = not_allowed

    def log_message(self, *args):
        pass  # Caddy is the front door; nothing about clients is logged here


if __name__ == "__main__":
    State.cache = load()
    State.pages = snapshot(State.cache)
    threading.Thread(target=refresh_forever, daemon=True).start()
    ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), 8080), Handler).serve_forever()
