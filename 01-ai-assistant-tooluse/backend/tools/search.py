"""Web search tool using DuckDuckGo (no API key required)."""

from __future__ import annotations

import httpx
from loguru import logger

from tools import registry


@registry.register(
    name="web_search",
    description="Search the web for current information. Returns title, snippet, and URL for each result.",
    cache_ttl=120.0,
    timeout=15.0,
)
async def web_search(query: str, max_results: int = 5) -> str:
    logger.info("Searching web for: {}", query)
    url = "https://html.duckduckgo.com/html/"
    params = {"q": query}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.post(url, data=params, headers=headers)
        resp.raise_for_status()

    # Simple HTML parsing for results
    import re

    results = []
    # Match result snippets in DuckDuckGo HTML
    for block in re.finditer(
        r'<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>'
        r'.*?<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
        resp.text,
        re.DOTALL,
    ):
        href = block.group(1)
        title = re.sub(r"<[^>]+>", "", block.group(2)).strip()
        snippet = re.sub(r"<[^>]+>", "", block.group(3)).strip()
        results.append(f"- [{title}]({href})\n  {snippet}")

    if not results:
        return "No results found."

    output = f"Web search results for '{query}':\n\n" + "\n\n".join(results[:max_results])
    return output
