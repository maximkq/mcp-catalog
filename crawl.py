"""Weekly GitHub ingest for useful MCP / skill / agent repos.  py -3 crawl.py"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from catalog import (
    DISCOVERED_PATH,
    ensure_db,
    infer_domains,
    upsert_item,
    write_discovered,
    write_tops,
)

ROOT = Path(__file__).resolve().parent
REPORT_PATH = ROOT / "data" / "last-crawl.json"

# Keep queries few: unauthenticated search is 10 req/min.
QUERIES = [
    "mcp-server in:name archived:false fork:false stars:>=10",
    "topic:mcp-server stars:>=10",
    'model context protocol in:description archived:false stars:>=15',
    "cursor SKILL.md stars:>=5 archived:false",
    "awesome mcp servers in:name,description stars:>=50",
    "figma mcp stars:>=20 archived:false fork:false",
    "linear mcp stars:>=15 archived:false fork:false",
    "video mcp-server stars:>=5 archived:false fork:false",
]

USEFUL = re.compile(
    r"mcp|model context protocol|cursor|claude|llm|agent skill|ai agent|langgraph|mcp-server|skill\.md",
    re.I,
)
SKIP = re.compile(
    r"homework|my-first|test-repo|untitled|demo-only|coursework|assignment"
    r"|pentest|penetration testing|offensive-security|exploit kit|reverse engineering"
    r"|reconnaissance|pentesting|free.proxy.list|proxy checker"
    r"|owasp zap|mass-unfollow|no-watermark video",
    re.I,
)
def is_generic_awesome_list(name: str, desc: str) -> bool:
    n = (name or "").lower()
    d = (desc or "").lower().strip()
    if re.search(
        r"osint|medical|trading|devops|legal|gamedev|commerce|devtools|registry|seo|finance",
        f"{n} {d}",
    ):
        return False
    if re.search(r"awesome[-_ ].*mcp[-_ ](servers?|list)", n) or "awesome-mcp-zh" in n:
        return True
    if n.endswith("mcp-hub") or n.endswith("/mcp-hub"):
        return True
    if re.match(
        r"a (curated|comprehensive) (list|collection) of (the )?(best )?(awesome )?(model context protocol( \(mcp\))?|mcp) servers",
        d,
    ):
        return True
    return False
FRESH_AFTER = datetime.now(timezone.utc) - timedelta(days=540)


def _token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def github_search(query: str, per_page: int = 20) -> list[dict]:
    params = urllib.parse.urlencode(
        {"q": query, "sort": "updated", "order": "desc", "per_page": per_page}
    )
    req = urllib.request.Request(
        f"https://api.github.com/search/repositories?{params}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "mcp-catalog-weekly-crawler",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {_token()}"} if _token() else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:300]
        print(f"search failed ({exc.code}) for {query!r}: {detail}")
        return []
    return payload.get("items") or []


def is_useful(repo: dict, existing: dict[str, dict] | None = None) -> str | None:
    name = repo.get("full_name") or repo.get("name") or ""
    desc = repo.get("description") or ""
    blob = f"{name} {desc}"
    if SKIP.search(blob):
        return "skip-pattern"
    if not desc.strip():
        return "no-description"
    if not USEFUL.search(blob):
        return "not-relevant"
    pushed = repo.get("pushed_at")
    if pushed:
        try:
            when = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
            if when < FRESH_AFTER:
                return "stale"
        except ValueError:
            pass
    if (repo.get("stargazers_count") or 0) < 5:
        return "too-few-stars"
    if is_generic_awesome_list(name, desc):
        item_id = f"repo:{name.lower()}"
        already = existing or {}
        if item_id not in already:
            has_generic = any(
                is_generic_awesome_list(v.get("name") or "", v.get("summary") or "")
                for v in already.values()
            )
            if has_generic:
                return "duplicate-awesome-list"
    return None


def to_item(repo: dict) -> dict:
    full = repo.get("full_name") or repo["name"]
    summary = (repo.get("description") or "").strip()[:400]
    domains = infer_domains(f"{full} {summary}")
    return {
        "id": f"repo:{full.lower()}",
        "kind": "repo",
        "name": full,
        "summary": summary,
        "when_to_use": f"Кандидат с GitHub ({repo.get('stargazers_count') or 0}★). Смотреть README, не ставить вслепую.",
        "repo_url": repo.get("html_url"),
        "stars": repo.get("stargazers_count"),
        "installed": 0,
        "install_hint": "review README and license before adding as MCP",
        "domains": domains,
    }


def prune_existing(existing: dict[str, dict]) -> list[dict]:
    awesome = [
        item
        for item in existing.values()
        if is_generic_awesome_list(item.get("name") or "", item.get("summary") or "")
    ]
    keep_awesome = max(awesome, key=lambda x: x.get("stars") or 0)["id"] if awesome else None
    pruned = []
    for item_id, item in list(existing.items()):
        blob = f"{item.get('name','')} {item.get('summary') or ''}"
        if SKIP.search(blob):
            pruned.append({"repo": item.get("name"), "reason": "prune-skip-pattern"})
            del existing[item_id]
            continue
        if is_generic_awesome_list(item.get("name") or "", item.get("summary") or "") and item_id != keep_awesome:
            pruned.append({"repo": item.get("name"), "reason": "prune-duplicate-awesome-list"})
            del existing[item_id]
    return pruned


def load_existing_discovered() -> dict[str, dict]:
    if not DISCOVERED_PATH.exists():
        return {}
    data = json.loads(DISCOVERED_PATH.read_text(encoding="utf-8"))
    return {item["id"]: item for item in data.get("items") or []}


def main() -> None:
    existing = load_existing_discovered()
    skipped = prune_existing(existing)
    seen_urls = {item.get("repo_url") for item in existing.values()}
    added, updated = [], []
    fetched = 0

    for query in QUERIES:
        repos = github_search(query)
        fetched += len(repos)
        for repo in repos:
            reason = is_useful(repo, existing)
            if reason:
                skipped.append({"repo": repo.get("full_name"), "reason": reason})
                continue
            item = to_item(repo)
            prev = existing.get(item["id"])
            if prev:
                if prev.get("stars") != item["stars"] or prev.get("summary") != item["summary"]:
                    existing[item["id"]] = {**prev, **item, "installed": prev.get("installed") or 0}
                    updated.append(item["id"])
                continue
            if item["repo_url"] in seen_urls:
                skipped.append({"repo": item["name"], "reason": "duplicate-url"})
                continue
            existing[item["id"]] = item
            seen_urls.add(item["repo_url"])
            added.append(item)
        time.sleep(2 if not _token() else 0.3)

    items = sorted(existing.values(), key=lambda x: (-(x.get("stars") or 0), x["name"]))
    for item in items:
        item["domains"] = infer_domains(f"{item.get('name','')} {item.get('summary') or ''}")
    write_discovered(items)

    con = ensure_db()
    con.execute("DELETE FROM items WHERE kind='repo'")
    for item in items:
        upsert_item(con, item, item.get("domains") or [])
    con.commit()
    write_tops(con)

    report = {
        "ran_at": datetime.now().isoformat(timespec="seconds"),
        "fetched": fetched,
        "added": [x["id"] for x in added],
        "updated": updated,
        "skipped": skipped[:80],
        "catalog_size": len(items),
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"fetched {fetched}")
    print(f"added {len(added)}")
    print(f"updated {len(updated)}")
    print(f"catalog {len(items)}")
    for item in added[:15]:
        print(f"  + {item['name']}  {item.get('stars')}*  {','.join(item.get('domains') or [])}")


if __name__ == "__main__":
    main()
