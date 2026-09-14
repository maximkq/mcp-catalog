"""python3 test_catalog.py"""
from catalog import infer_domains, usefulness_score
from crawl import is_generic_awesome_list


def test_infer_does_not_match_ui_inside_words():
    assert "design" not in infer_domains("buildkite/buildkite-mcp-server Official MCP Server for Buildkite.")
    assert "ops" in infer_domains("buildkite/buildkite-mcp-server Official MCP Server for Buildkite.")
    assert "design" not in infer_domains("osaurus-ai/osaurus Built in Swift. Fully offline harness")
    assert "design" not in infer_domains("AterDev/Perigon.CLI well-designed project architecture with IDE MCP support")
    assert "ops" not in infer_domains(
        "yogsoth-ai/de-anthropocentric-research-engine Non-linear orchestration with backtracking"
    )


def test_infer_real_design():
    assert "design" in infer_domains("figma mcp-server-guide A guide on how to use the Figma MCP server")
    assert "data" in infer_domains("sbroenne/mcp-server-excel Automate Microsoft Excel spreadsheets")
    assert "research" in infer_domains("blazickjp/arxiv-mcp-server searching and analyzing arXiv papers")
    assert "data" in infer_domains("StarRocks/mcp-server-starrocks StarRocks MCP Server")
    assert "ops" in infer_domains("taazkareem/clickup-mcp-server ClickUp project management")
    assert "ops" in infer_domains("jerhadf/linear-mcp-server A server that integrates Linear's project management")
    assert "ops" not in infer_domains(
        "marvkr/better-design 31 brand-grade themes (Linear, Stripe, Vercel, Notion)"
    )
    assert "writing" in infer_domains("DeepL/deepl-mcp-server translation capabilities using the DeepL API")
    assert "design" in infer_domains("oaslananka/kicad-mcp-pro AI-ready MCP server for KiCad PCB")
    assert "design" in infer_domains("uxuiprinciples/agent-skills SKILL.md files that give AI agents UX expertise")
    assert "data" in infer_domains("pgEdge/pgedge-postgres-mcp A PostgreSQL MCP server with a Natural Language Agent CLI and Web UI.")
    assert "design" not in infer_domains("pgEdge/pgedge-postgres-mcp A PostgreSQL MCP server with a Natural Language Agent CLI and Web UI.")
    assert "data" in infer_domains("neondatabase/mcp-server-neon Neon Management API and databases")
    assert "video" in infer_domains("yueying Let AI watch videos: local files or YouTube URLs")
    assert "writing" in infer_domains("makenotion/notion-mcp-server Official Notion MCP Server")
    assert "data" in infer_domains("grafana/mcp-grafana MCP server for Grafana")
    assert "ops" in infer_domains("korotovsky/slack-mcp-server The most powerful MCP Slack Server")


def test_usefulness_prefers_installed():
    installed = {
        "id": "mcp:figma",
        "name": "Figma",
        "kind": "mcp",
        "kind_label": "MCP",
        "summary": "MCP for Figma",
        "installed": 1,
        "stars": 0,
        "domains": ["design"],
    }
    popular = {
        "id": "repo:foo/awesome-mcp-servers",
        "name": "foo/awesome-mcp-servers",
        "kind": "repo",
        "kind_label": "репозиторий",
        "summary": "A curated list of MCP servers",
        "installed": 0,
        "stars": 90000,
        "domains": ["programming"],
    }
    assert usefulness_score(installed, "design", "figma") > usefulness_score(popular, "design", "figma")


def test_unofficial_is_not_official():
    unofficial = {
        "id": "repo:ffroliva/gflow-cli",
        "name": "ffroliva/gflow-cli",
        "kind": "repo",
        "summary": "Unofficial Google Flow MCP. Veo video generation.",
        "installed": 0,
        "stars": 125,
        "domains": ["video"],
    }
    officialish = {
        "id": "repo:artokun/comfyui-mcp",
        "name": "artokun/comfyui-mcp",
        "kind": "repo",
        "summary": "Local-first MCP server that generates images, video and audio.",
        "installed": 0,
        "stars": 660,
        "domains": ["video"],
    }
    assert usefulness_score(officialish, "video", "video") > usefulness_score(unofficial, "video", "video")


def test_niche_awesome_lists_are_kept():
    assert is_generic_awesome_list("punkpeye/awesome-mcp-servers", "A collection of MCP servers.")
    assert is_generic_awesome_list("punkpeye/awesome-remote-mcp-servers", "A collection of remote MCP servers.")
    assert is_generic_awesome_list("MobinX/awesome-mcp-list", "A curated list of MCP servers")
    assert not is_generic_awesome_list(
        "RankSpotAI/awesome-seo-mcp",
        "A curated list of MCP servers for SEO.",
    )
    assert not is_generic_awesome_list(
        "BlockRunAI/awesome-finance-mcp",
        "A curated list of MCP servers for AI finance agents",
    )


if __name__ == "__main__":
    test_infer_does_not_match_ui_inside_words()
    test_infer_real_design()
    test_usefulness_prefers_installed()
    test_unofficial_is_not_official()
    test_niche_awesome_lists_are_kept()
    print("ok")
