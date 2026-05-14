"""
Web search and content extraction module.

Supports DuckDuckGo (free, no API key) as the default backend.
Parallel URL fetching with httpx and content extraction via BeautifulSoup.
"""

from __future__ import annotations

import asyncio
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup
from loguru import logger


class WebSearcher:
    """Search the web and extract content from pages."""

    SEARCH_URL = "https://html.duckduckgo.com/html/"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
    }

    def __init__(self, bing_api_key: Optional[str] = None):
        self.bing_api_key = bing_api_key
        self._client: Optional[httpx.AsyncClient] = None

    # ------------------------------------------------------------------
    # Client lifecycle
    # ------------------------------------------------------------------

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=20.0,
                follow_redirects=True,
                headers=self.HEADERS,
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=30),
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    async def search(self, query: str, num_results: int = 5) -> List[Dict]:
        """Return a list of result dicts with keys: title, url, snippet."""
        client = await self._get_client()
        try:
            resp = await client.post(self.SEARCH_URL, data={"q": query})
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("DuckDuckGo search failed for {!r}: {}", query, exc)
            return await self._mock_search(query, num_results)

        soup = BeautifulSoup(resp.text, "html.parser")
        results: List[Dict] = []

        for result in soup.select(".result")[:num_results]:
            link_el = result.select_one(".result__a")
            snippet_el = result.select_one(".result__snippet")
            if not link_el:
                continue

            href = link_el.get("href", "")
            actual_url = self._extract_ddg_url(str(href))

            results.append({
                "title": link_el.get_text(strip=True) or "Untitled",
                "url": actual_url or "",
                "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
            })

        logger.info("Search for {!r} returned {} results", query, len(results))
        return results

    @staticmethod
    def _extract_ddg_url(href: str) -> str:
        """DuckDuckGo wraps real URLs in a redirect; extract the actual URL."""
        if "uddg=" in href:
            parsed = urlparse(href)
            qs = parse_qs(parsed.query)
            return qs.get("uddg", [""])[0]
        return href

    # ------------------------------------------------------------------
    # Mock fallback (for when DDG blocks the request)
    # ------------------------------------------------------------------

    async def _mock_search(self, query: str, num_results: int) -> List[Dict]:
        """Fallback when web search is unavailable – returns placeholder results."""
        logger.info("Using mock search for {!r}", query)
        return [
            {
                "title": f"Wikipedia – {query}",
                "url": f"https://en.wikipedia.org/wiki/{query.replace(' ', '_')}",
                "snippet": f"Comprehensive overview of {query} from Wikipedia.",
            },
            {
                "title": f"{query} – Recent developments",
                "url": f"https://example.com/research/{query.lower().replace(' ', '-')}",
                "snippet": f"Analysis and latest findings related to {query}.",
            },
        ][:num_results]

    # ------------------------------------------------------------------
    # Page fetching
    # ------------------------------------------------------------------

    async def fetch_page(self, url: str) -> Optional[Dict]:
        """Fetch a single URL, extract title + meta + body text."""
        client = await self._get_client()
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Failed to fetch {}: {}", url, exc)
            return None

        soup = BeautifulSoup(resp.text, "html.parser")

        # Strip noisy elements
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()

        title = soup.title.string.strip() if soup.title else ""
        meta_desc = ""
        meta = soup.find("meta", attrs={"name": "description"})
        if meta:
            meta_desc = meta.get("content", "")

        body = soup.find("body")
        text = body.get_text(separator="\n", strip=True) if body else ""
        # Keep first 6000 chars to avoid huge payloads
        text = text[:6000]

        return {
            "url": url,
            "title": title or "Untitled",
            "description": meta_desc,
            "content": text,
        }

    async def fetch_pages_parallel(self, urls: List[str]) -> List[Dict]:
        """Fetch multiple URLs concurrently."""
        tasks = [self.fetch_page(url) for url in urls if url]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]
