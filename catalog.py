"""SQLite catalog of skills, MCPs, and domain graph."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "catalog.db"
SEED_PATH = ROOT / "data" / "seed.json"
DISCOVERED_PATH = ROOT / "data" / "discovered.json"

KIND_LABEL = {
    "skill": "скилл",
    "mcp": "MCP",
    "plugin": "плагин",
    "rule": "правило",
    "repo": "репозиторий",
}

REL_LABEL = {
    "uses": "использует",
    "requires": "требует",
    "related": "связан",
    "in": "в домене",
}

DOMAIN_HINTS = {
    "design": (
        "figma", "ui", "css", "layout", "diagram", "slides", "motion",
        "design", "visual", "canvas", "figjam", "swiftui", "token",
    ),
    "writing": (
        "text", "caption", "commit message", "rename-chat", "docs",
        "copy", "markdown", "prompt", "writing", "subtitle",
    ),
    "programming": (
        "code", "git", "review", "sdk", "debug", "test", "python",
        "typescript", "hook", "pr", "shell", "compiler",
    ),
    "video": ("vyra", "video", "timeline", "motion graphic", "caption template"),
    "automation": ("automate", "loop", "cron", "workflow", "autopilot", "hook"),
    "research": ("search", "discover", "github", "browser", "catalog", "research"),
    "data": ("sql", "excel", "spreadsheet", "metrics", "chart", "table"),
    "ops": ("linear", "ticket", "release", "sprint", "status", "doctor"),
}


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_schema(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS domains (
          id TEXT PRIMARY KEY,
          label TEXT NOT NULL,
          color TEXT NOT NULL,
          description TEXT
        );
        CREATE TABLE IF NOT EXISTS items (
          id TEXT PRIMARY KEY,
          kind TEXT NOT NULL,
          name TEXT NOT NULL,
          summary TEXT,
          when_to_use TEXT,
          source_path TEXT,
          install_hint TEXT,
          installed INTEGER DEFAULT 0,
          stars INTEGER,
          repo_url TEXT
        );
        CREATE TABLE IF NOT EXISTS item_domains (
          item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
          domain_id TEXT NOT NULL REFERENCES domains(id) ON DELETE CASCADE,
          weight REAL DEFAULT 1,
          PRIMARY KEY (item_id, domain_id)
        );
        CREATE TABLE IF NOT EXISTS edges (
          src TEXT NOT NULL,
          dst TEXT NOT NULL,
          rel TEXT NOT NULL,
          PRIMARY KEY (src, dst, rel)
        );
        CREATE TABLE IF NOT EXISTS outcomes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task TEXT NOT NULL,
          item_id TEXT NOT NULL,
          helpful INTEGER NOT NULL,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    con.commit()


def load_seed(con: sqlite3.Connection, seed_path: Path | None = None) -> None:
    data = json.loads((seed_path or SEED_PATH).read_text(encoding="utf-8"))
    for d in data["domains"]:
        con.execute(
            "INSERT OR REPLACE INTO domains(id,label,color,description) VALUES(?,?,?,?)",
            (d["id"], d["label"], d["color"], d.get("description")),
        )
    for item in data["items"]:
        upsert_item(con, item, item.get("domains") or [])
    for e in data["edges"]:
        con.execute(
            "INSERT OR IGNORE INTO edges(src,dst,rel) VALUES(?,?,?)",
            (e["src"], e["dst"], e["rel"]),
        )
    con.commit()


def load_discovered(con: sqlite3.Connection, path: Path | None = None) -> int:
    discovered = path or DISCOVERED_PATH
    if not discovered.exists():
        return 0
    data = json.loads(discovered.read_text(encoding="utf-8"))
    items = data.get("items") or []
    for item in items:
        upsert_item(con, item, item.get("domains") or infer_domains(f"{item.get('name','')} {item.get('summary') or ''}"))
    con.commit()
    return len(items)


def write_discovered(items: list[dict], path: Path | None = None) -> None:
    discovered = path or DISCOVERED_PATH
    discovered.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "items": items,
    }
    discovered.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def upsert_item(con: sqlite3.Connection, item: dict, domains: list[str]) -> None:
    con.execute(
        """
        INSERT INTO items(id,kind,name,summary,when_to_use,source_path,install_hint,installed,stars,repo_url)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
          kind=excluded.kind,
          name=excluded.name,
          summary=COALESCE(excluded.summary, items.summary),
          when_to_use=COALESCE(excluded.when_to_use, items.when_to_use),
          source_path=COALESCE(excluded.source_path, items.source_path),
          install_hint=COALESCE(excluded.install_hint, items.install_hint),
          installed=MAX(items.installed, excluded.installed),
          stars=COALESCE(excluded.stars, items.stars),
          repo_url=COALESCE(excluded.repo_url, items.repo_url)
        """,
        (
            item["id"],
            item["kind"],
            item["name"],
            item.get("summary"),
            item.get("when_to_use"),
            item.get("source_path"),
            item.get("install_hint"),
            int(item.get("installed") or 0),
            item.get("stars"),
            item.get("repo_url"),
        ),
    )
    for domain_id in domains:
        con.execute(
            "INSERT OR IGNORE INTO item_domains(item_id,domain_id) VALUES(?,?)",
            (item["id"], domain_id),
        )


def infer_domains(text: str) -> list[str]:
    blob = text.lower()
    hits = []
    for domain, hints in DOMAIN_HINTS.items():
        if any(h in blob for h in hints):
            hits.append(domain)
    return hits or ["programming"]


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    raw = parts[1]
    meta: dict[str, str] = {}
    key = None
    chunks: list[str] = []
    for line in raw.splitlines():
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            if key:
                meta[key] = " ".join(chunks).strip().strip("\"'")
            key = m.group(1)
            rest = m.group(2).strip()
            if rest in (">", "|", ">-", "|-"):
                chunks = []
            else:
                chunks = [rest]
        elif key and (line.startswith("  ") or line.startswith("\t") or not line.strip()):
            chunks.append(line.strip())
    if key:
        meta[key] = " ".join(chunks).strip().strip("\"'")
    return meta


def scan_skill_files(con: sqlite3.Connection, roots: list[Path]) -> int:
    added = 0
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("SKILL.md"):
            # skip duplicate openclaw copies
            if ".openclaw" in path.parts:
                continue
            meta = parse_frontmatter(path.read_text(encoding="utf-8", errors="ignore"))
            name = meta.get("name") or path.parent.name
            item_id = f"skill:{name}"
            summary = (meta.get("description") or "")[:400]
            domains = infer_domains(f"{name} {summary}")
            existing = con.execute("SELECT 1 FROM items WHERE id=?", (item_id,)).fetchone()
            upsert_item(
                con,
                {
                    "id": item_id,
                    "kind": "skill",
                    "name": name,
                    "summary": summary or None,
                    "source_path": str(path),
                    "installed": 1,
                },
                [] if existing else domains,
            )
            added += 1
    con.commit()
    return added


def item_domains(con: sqlite3.Connection, item_id: str) -> list[dict]:
    rows = con.execute(
        """
        SELECT d.id, d.label, d.color
        FROM item_domains idm
        JOIN domains d ON d.id = idm.domain_id
        WHERE idm.item_id = ?
        ORDER BY d.label
        """,
        (item_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def list_domains(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute(
        """
        SELECT d.*, COUNT(idm.item_id) AS item_count
        FROM domains d
        LEFT JOIN item_domains idm ON idm.domain_id = d.id
        GROUP BY d.id
        ORDER BY d.label
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_item(con: sqlite3.Connection, item_id: str) -> dict | None:
    row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["domains"] = item_domains(con, item_id)
    item["kind_label"] = KIND_LABEL.get(item["kind"], item["kind"])
    neighbors = con.execute(
        """
        SELECT src, dst, rel FROM edges
        WHERE src=? OR dst=?
        """,
        (item_id, item_id),
    ).fetchall()
    item["edges"] = [
        {
            "src": r["src"],
            "dst": r["dst"],
            "rel": r["rel"],
            "rel_label": REL_LABEL.get(r["rel"], r["rel"]),
        }
        for r in neighbors
    ]
    return item


def graph_payload(con: sqlite3.Connection, domain: str | None = None) -> dict:
    domains = list_domains(con)
    if domain:
        domains = [d for d in domains if d["id"] == domain]
        item_rows = con.execute(
            """
            SELECT DISTINCT i.* FROM items i
            JOIN item_domains idm ON idm.item_id = i.id
            WHERE idm.domain_id = ?
            """,
            (domain,),
        ).fetchall()
        allowed = {r["id"] for r in item_rows} | {f"domain:{domain}"}
    else:
        item_rows = con.execute("SELECT * FROM items").fetchall()
        allowed = None

    nodes = []
    for d in list_domains(con) if not domain else domains:
        nodes.append(
            {
                "id": f"domain:{d['id']}",
                "label": d["label"],
                "kind": "domain",
                "domain": d["id"],
                "color": d["color"],
                "summary": d["description"],
                "count": d["item_count"],
            }
        )
    for row in item_rows:
        ds = item_domains(con, row["id"])
        primary = ds[0] if ds else {"id": "programming", "color": "#7cb87c", "label": "Программирование"}
        nodes.append(
            {
                "id": row["id"],
                "label": row["name"],
                "kind": row["kind"],
                "kind_label": KIND_LABEL.get(row["kind"], row["kind"]),
                "summary": row["summary"],
                "when_to_use": row["when_to_use"],
                "installed": row["installed"],
                "domains": ds,
                "color": primary["color"],
                "domain": primary["id"],
            }
        )

    edges = []
    for d in list_domains(con) if not domain else domains:
        for row in con.execute(
            "SELECT item_id FROM item_domains WHERE domain_id=?", (d["id"],)
        ):
            src, dst = row["item_id"], f"domain:{d['id']}"
            if allowed is None or (src in allowed and dst in allowed):
                edges.append({"from": src, "to": dst, "rel": "in", "rel_label": "в домене"})
    for row in con.execute("SELECT src,dst,rel FROM edges"):
        if allowed is None or (row["src"] in allowed and row["dst"] in allowed):
            edges.append(
                {
                    "from": row["src"],
                    "to": row["dst"],
                    "rel": row["rel"],
                    "rel_label": REL_LABEL.get(row["rel"], row["rel"]),
                }
            )
    return {"domains": list_domains(con), "nodes": nodes, "edges": edges}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-zа-я0-9]{3,}", text.lower()) if t}


def rank_for_task(con: sqlite3.Connection, task: str, k: int = 7) -> dict:
    q = _tokens(task)
    domain_hits = []
    for d in list_domains(con):
        blob = _tokens(f"{d['id']} {d['label']} {d['description'] or ''}")
        if q & blob:
            domain_hits.append(d["id"])
    # extra Russian aliases
    aliases = {
        "design": {"дизайн", "фигма", "макет", "ui", "figma", "экран"},
        "writing": {"текст", "копирайт", "документация", "подпись", "промпт"},
        "programming": {"код", "программирование", "ревью", "git", "баг", "функция"},
        "video": {"видео", "монтаж", "ролик", "таймлайн"},
        "automation": {"автоматизация", "хук", "cron", "расписание"},
        "research": {"найти", "поиск", "github", "исследовать"},
        "data": {"данные", "таблица", "sql", "отчёт"},
        "ops": {"задача", "linear", "тикет", "релиз"},
    }
    for domain_id, words in aliases.items():
        if q & words:
            domain_hits.append(domain_id)
    domain_hits = list(dict.fromkeys(domain_hits))

    scored = []
    for row in con.execute("SELECT * FROM items"):
        item = dict(row)
        ds = item_domains(con, item["id"])
        domain_ids = {d["id"] for d in ds}
        blob = _tokens(
            f"{item['name']} {item['summary'] or ''} {item['when_to_use'] or ''} {' '.join(domain_ids)}"
        )
        overlap = len(q & blob)
        domain_bonus = 2 * len(set(domain_hits) & domain_ids)
        installed_bonus = 1 if item["installed"] else 0
        score = overlap + domain_bonus + installed_bonus
        if score <= 0:
            continue
        item["domains"] = ds
        item["kind_label"] = KIND_LABEL.get(item["kind"], item["kind"])
        item["score"] = score
        scored.append(item)
    scored.sort(key=lambda x: (-x["score"], -x["installed"], x["name"]))
    return {
        "task": task,
        "domains": domain_hits,
        "recommend": scored[:k],
    }


def search(con: sqlite3.Connection, query: str, kind: str | None = None, limit: int = 20) -> list[dict]:
    like = f"%{query}%"
    sql = """
        SELECT * FROM items
        WHERE (name LIKE ? OR summary LIKE ? OR when_to_use LIKE ?)
    """
    args: list = [like, like, like]
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    sql += " ORDER BY installed DESC, name LIMIT ?"
    args.append(limit)
    out = []
    for row in con.execute(sql, args):
        item = dict(row)
        item["domains"] = item_domains(con, item["id"])
        item["kind_label"] = KIND_LABEL.get(item["kind"], item["kind"])
        out.append(item)
    return out


def record_outcome(con: sqlite3.Connection, task: str, item_id: str, helpful: bool) -> None:
    con.execute(
        "INSERT INTO outcomes(task,item_id,helpful) VALUES(?,?,?)",
        (task, item_id, int(helpful)),
    )
    con.commit()


def ensure_db() -> sqlite3.Connection:
    con = connect()
    init_schema(con)
    if con.execute("SELECT COUNT(*) FROM domains").fetchone()[0] == 0:
        load_seed(con)
    load_discovered(con)
    return con


if __name__ == "__main__":
    con = ensure_db()
    load_seed(con)
    load_discovered(con)
    home = Path.home()
    scan_skill_files(
        con,
        [
            home / ".cursor" / "skills",
            home / ".cursor" / "skills-cursor",
            home / ".cursor" / "plugins" / "cache",
            home / ".claude" / "plugins" / "cache",
            ROOT / ".cursor" / "skills",
        ],
    )
    print("domains", con.execute("SELECT COUNT(*) FROM domains").fetchone()[0])
    print("items", con.execute("SELECT COUNT(*) FROM items").fetchone()[0])
    print("edges", con.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
