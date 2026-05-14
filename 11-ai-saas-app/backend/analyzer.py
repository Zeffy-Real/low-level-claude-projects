"""
AI Resume Analyzer for "AI简历优化器" (AI Resume Optimizer).
Parses resume text and returns structured feedback via an LLM.
"""

import json
from typing import Optional

from loguru import logger
from openai import AsyncOpenAI


class ResumeAnalyzer:
    """Wrapper around OpenAI GPT that analyses resume text."""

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

    async def analyze(self, resume_text: str) -> dict:
        """Send resume text to the LLM and return a structured JSON analysis."""
        system_prompt = (
            "You are an expert Chinese-English bilingual resume analyst "
            'for "AI简历优化器" (AI Resume Optimizer). '
            "Always respond with valid JSON only."
        )

        user_prompt = f"""Analyze the following resume and provide structured feedback.

Resume:
{resume_text}

Return a JSON object with these exact fields:
- "overall_score": float between 0 and 100
- "section_scores": object with keys "contact_info", "summary", "experience", "education", "skills" (each 0–100)
- "strengths": array of strings describing what the resume does well
- "weaknesses": array of strings describing areas for improvement
- "suggestions": array of concrete, actionable suggestions
- "keywords_found": array of relevant industry keywords present
- "keywords_missing": array of important keywords that are missing
- "format_issues": array of formatting / structure problems"""

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                response_format={"type": "json_object"},
            )

            content = response.choices[0].message.content
            result = json.loads(content)

            logger.info(
                "Resume analysis complete – overall_score={}",
                result.get("overall_score"),
            )
            return result

        except Exception as exc:
            logger.error("Resume analysis failed: {}", exc)
            raise
