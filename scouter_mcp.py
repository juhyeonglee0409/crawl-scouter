"""Charles/CrawlScouter MCP server."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("scouter")


@mcp.tool()
def scout_site(url: str) -> str:
    """Return the human-readable text scout report."""
    from report_text import format_report
    from scouter import scout

    report = scout(url)
    return format_report(report)


@mcp.tool()
def scout_json(url: str) -> dict[str, Any]:
    """Return the full JSON scout report."""
    from scouter import report_to_json, scout

    report = scout(url)
    return report_to_json(report)


@mcp.tool()
def scout_protocol(url: str) -> dict[str, Any]:
    """Return the ExecutionProtocol JSON contract for Arthur."""
    from scouter import scout

    report = scout(url)
    if report.protocol is None:
        return {"protocol": None, "error": "protocol generation disabled or unavailable"}
    return report.protocol.to_dict()


if __name__ == "__main__":
    mcp.run()
