from mcp.server.fastmcp import FastMCP

mcp = FastMCP("scouter")

@mcp.tool()
def scout_site(url: str) -> str:
    """URL을 진단해서 접근 방법, 차단 여부, 대안 경로를 알려줍니다"""
    from scouter import scout
    from report_text import format_report
    report = scout(url)
    return format_report(report)

if __name__ == "__main__":
    mcp.run()
