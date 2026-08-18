---
name: catalog-router
description: >-
  Ranks installed skills and MCPs for the current task by domain
  (design, writing/text, programming, video, automation, research, data, ops).
  Use at the start of non-trivial work before choosing tools. Call the
  mcp-catalog rank_for_task tool, then read the named skills.
---

# Catalog router

Before a non-trivial task:

1. Call MCP `mcp-catalog` tool `rank_for_task` with the user's request.
2. Note which **domains** matched (design / writing / programming / …).
3. Prefer **already installed** items.
4. Read the listed skills (`SKILL.md`) before using their MCPs.
5. Do not install new MCPs without asking.

Skip this for one-line questions.

If the MCP is unavailable, open `data/seed.json` or run `python catalog.py` and use domain tags there.
