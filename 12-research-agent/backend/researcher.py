"""
ResearchAgent with a Plan-Search-Read-Analyze-Report pipeline.

Each phase is implemented as a separate async method, making it easy to
stream progress updates to the client.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

from loguru import logger
from openai import AsyncOpenAI

from searcher import WebSearcher


class ResearchAgent:
    """Orchestrates the 5-phase research pipeline."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        base_url: Optional[str] = None,
    ):
        client_kwargs: dict = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self.client = AsyncOpenAI(**client_kwargs)
        self.model = model
        self.searcher = WebSearcher()

    # ------------------------------------------------------------------
    # Phase 1 – Plan
    # ------------------------------------------------------------------

    async def plan(self, topic: str) -> List[str]:
        """Decompose the research topic into 4-6 focused subtopics."""
        system_msg = "You are a research planning expert. Return only valid JSON."
        user_msg = (
            f'Research topic: "{topic}"\n\n'
            "Decompose this topic into 4-6 key subtopics that need to be investigated "
            "to produce a comprehensive report. "
            'Return a JSON object with a single key "subtopics" containing an array of strings.'
        )

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )

        result = json.loads(response.choices[0].message.content)
        subtopics = result.get("subtopics", [])
        logger.info("Phase 1 – Plan: {} subtopics generated", len(subtopics))
        return subtopics

    # ------------------------------------------------------------------
    # Phase 2 – Search
    # ------------------------------------------------------------------

    async def search(self, subtopics: List[str]) -> List[Dict[str, Any]]:
        """Parallel search for each subtopic; return up to 15 sources total."""
        tasks = [self.searcher.search(st, num_results=3) for st in subtopics]
        results = await asyncio.gather(*tasks)

        all_sources: list = []
        for idx, sources in enumerate(results):
            for src in sources:
                src["subtopic"] = subtopics[idx]
                all_sources.append(src)

        logger.info("Phase 2 – Search: {} sources collected", len(all_sources))
        return all_sources[:15]

    # ------------------------------------------------------------------
    # Phase 3 – Read
    # ------------------------------------------------------------------

    async def read(self, sources: List[Dict]) -> List[Dict]:
        """Fetch and extract content from the top source URLs in parallel."""
        urls = [s["url"] for s in sources if s.get("url")]
        contents = await self.searcher.fetch_pages_parallel(urls[:10])
        logger.info("Phase 3 – Read: {} pages fetched", len(contents))
        return contents

    # ------------------------------------------------------------------
    # Phase 4 – Analyze
    # ------------------------------------------------------------------

    async def analyze(
        self, subtopics: List[str], contents: List[Dict]
    ) -> Dict[str, List[str]]:
        """Extract key findings per subtopic from the fetched content."""
        context_parts = []
        for c in contents[:10]:
            title = c.get("title", "Untitled")
            url = c.get("url", "")
            text = (c.get("content") or "")[:2000]
            context_parts.append(f"Source: {title}\nURL: {url}\nContent: {text}")

        context = "\n\n".join(context_parts)

        system_msg = "You are a research analysis expert. Return only valid JSON."
        user_msg = (
            f"Research subtopics: {json.dumps(subtopics)}\n\n"
            f"Extracted content from sources:\n{context}\n\n"
            "For each subtopic, extract the key findings, facts, and insights "
            "from the provided content. "
            "Return a JSON object where keys are subtopic names and values are "
            "arrays of finding strings."
        )

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )

        findings = json.loads(response.choices[0].message.content)
        logger.info("Phase 4 – Analyze: findings extracted for {} subtopics", len(findings))
        return findings

    # ------------------------------------------------------------------
    # Phase 5 – Report
    # ------------------------------------------------------------------

    async def generate_report(
        self,
        topic: str,
        subtopics: List[str],
        findings: Dict,
        sources: List[Dict],
    ) -> str:
        """Generate a structured markdown research report with citations."""
        sources_text = "\n".join(
            f"{i+1}. [{s.get('title', 'Untitled')}]({s.get('url', '')})"
            for i, s in enumerate(sources[:20])
        )

        system_msg = "You are a research report writer. Generate thorough, well-structured markdown reports."
        user_msg = (
            f"Research topic: {topic}\n\n"
            f"Subtopics investigated: {json.dumps(subtopics)}\n\n"
            f"Findings per subtopic:\n{json.dumps(findings, indent=2, ensure_ascii=False)}\n\n"
            f"Sources:\n{sources_text}\n\n"
            "Generate a comprehensive, well-structured markdown research report with:\n"
            "1. A title (##-level heading) and an executive summary\n"
            "2. One ##-level section per subtopic with detailed findings\n"
            "3. Conclusions and key insights\n"
            "4. A references section numbered to match the sources above\n\n"
            "Use proper markdown: headings, bullet points, bold for emphasis, "
            "and inline citations like [1], [2]."
        )

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.5,
        )

        report = response.choices[0].message.content
        logger.info("Phase 5 – Report: {} chars generated", len(report))
        return report

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    async def close(self) -> None:
        await self.searcher.close()
