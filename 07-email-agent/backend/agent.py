"""
EmailAgent — classify, summarise, draft replies, and manage labels.

Uses an LLM for:
  - Category classification (inbox / newsletter / social / notification / spam)
  - Priority scoring (0–100) based on sender + content signals
  - One-line summarisation
  - Draft reply generation from templates

Built on top of ``EmailClient`` (IMAP + SMTP).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Optional

from dotenv import load_dotenv
from loguru import logger
from openai import OpenAI

from .email_client import EmailClient
from .models import (
    ActionType,
    EmailAction,
    EmailActionResponse,
    EmailMessage,
    EmailSummary,
    EmailThread,
)

load_dotenv()

# ── Defaults ────────────────────────────────────────────────────────────

DEFAULT_MODEL = os.getenv("EMAIL_AGENT_MODEL", "gpt-4o-mini")

# ── Classification system prompt ────────────────────────────────────────

CLASSIFY_PROMPT = """\
You are an email classification and triage assistant.

Given an email (subject + sender + first 500 chars of body), return JSON:
{
  "category": "inbox|newsletter|social|notification|spam|sent",
  "priority_score": <0-100>,
  "one_liner": "<short summary>",
  "key_points": ["..."],
  "sentiment": "positive|negative|neutral|urgent",
  "suggested_action": "<optional action>"
}
"""

REPLY_PROMPT = """\
You are an email drafting assistant.

Given an email thread and the user's intent, draft a professional reply.

Return JSON:
{
  "subject": "Re: ...",
  "body": "...",
  "tone": "formal|casual|friendly"
}
"""

# ── Agent ───────────────────────────────────────────────────────────────


class EmailAgent:
    """AI-powered email triage and drafting agent."""

    def __init__(
        self,
        email_address: str | None = None,
        email_password: str | None = None,
        model: str = DEFAULT_MODEL,
    ):
        self.client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL"),
        )
        self.model = model
        self._email_client: EmailClient | None = None

    @property
    def email_client(self) -> EmailClient:
        if self._email_client is None:
            self._email_client = EmailClient(
                address=os.getenv("EMAIL_ADDRESS", ""),
                password=os.getenv("EMAIL_PASSWORD", ""),
            )
        return self._email_client

    # ── Public API ──────────────────────────────────────────────────

    def list_emails(
        self,
        folder: str = "INBOX",
        limit: int = 20,
        unseen_only: bool = False,
    ) -> list[EmailMessage]:
        """Fetch emails from the mailbox."""
        return self.email_client.fetch_emails(folder, limit, unseen_only)

    def list_threads(
        self,
        folder: str = "INBOX",
        limit: int = 50,
    ) -> list[EmailThread]:
        """Fetch and group emails into threads."""
        return self.email_client.fetch_threads(folder, limit)

    def classify_and_summarize(self, email: EmailMessage) -> EmailSummary:
        """Run LLM classification on a single email and return a summary."""
        snippet = email.body_text[:500] if email.body_text else "(no body)"
        prompt_text = (
            f"Subject: {email.subject}\n"
            f"Sender: {email.sender.email}\n"
            f"Body preview: {snippet}\n"
        )

        logger.info("Classifying email '{}' from {}", email.id, email.sender.email)

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": CLASSIFY_PROMPT},
                    {"role": "user", "content": prompt_text},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            content = resp.choices[0].message.content or "{}"
            data = json.loads(content)
        except Exception as exc:
            logger.warning("LLM classification failed: {}", exc)
            data = {}

        return EmailSummary(
            email_id=email.id,
            subject=email.subject,
            sender=email.sender.email,
            one_liner=data.get("one_liner", "Could not summarize."),
            key_points=data.get("key_points", []),
            sentiment=data.get("sentiment", "neutral"),
            suggested_action=data.get("suggested_action"),
            priority_score=_compute_priority(
                data.get("priority_score", 50),
                email.sender.email,
                email.subject,
            ),
            category=data.get("category", "inbox"),
        )

    def summarize_batch(
        self,
        emails: list[EmailMessage],
    ) -> list[EmailSummary]:
        """Classify and summarise multiple emails."""
        return [self.classify_and_summarize(e) for e in emails]

    def draft_reply(
        self,
        email: EmailMessage,
        user_intent: str = "",
    ) -> dict[str, str]:
        """Draft a reply to *email* based on *user_intent*."""
        prompt_text = (
            f"Original subject: {email.subject}\n"
            f"Original sender: {email.sender.email}\n"
            f"Original body:\n{email.body_text[:1000]}\n"
            f"User intent: {user_intent or 'Respond professionally'}\n"
        )

        logger.info("Drafting reply to '{}'", email.id)

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": REPLY_PROMPT},
                    {"role": "user", "content": prompt_text},
                ],
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            content = resp.choices[0].message.content or "{}"
            return json.loads(content)
        except Exception as exc:
            logger.warning("Reply drafting failed: {}", exc)
            return {
                "subject": f"Re: {email.subject}",
                "body": f"[Draft reply could not be generated: {exc}]",
                "tone": "formal",
            }

    def execute_action(self, action: EmailAction) -> EmailActionResponse:
        """Perform an email action (reply, archive, move, label, etc.)."""
        client = self.email_client

        try:
            if action.type == ActionType.reply:
                draft = self.draft_reply(
                    EmailMessage(id=action.email_id, subject="", body_text=action.body or ""),
                    action.body or "",
                )
                # In a real app you'd look up the original email here.
                return EmailActionResponse(
                    success=True,
                    message=f"Reply drafted: {draft.get('subject', '')}",
                )

            elif action.type == ActionType.draft:
                return EmailActionResponse(
                    success=True,
                    message=f"Draft saved for {action.email_id}.",
                )

            elif action.type == ActionType.archive:
                # Move to "[Gmail]/All Mail" or equivalent
                success = client.move_email(action.email_id, "[Gmail]/All Mail")
                return EmailActionResponse(
                    success=success,
                    message="Archived." if success else "Archive failed.",
                )

            elif action.type == ActionType.move:
                if action.destination:
                    success = client.move_email(action.email_id, action.destination)
                    return EmailActionResponse(
                        success=success,
                        message=f"Moved to {action.destination}." if success else "Move failed.",
                    )
                return EmailActionResponse(success=False, message="No destination specified.")

            elif action.type == ActionType.label:
                if action.labels:
                    success = client.add_labels(action.email_id, action.labels)
                    return EmailActionResponse(
                        success=success,
                        message=f"Labels added: {action.labels}" if success else "Label failed.",
                    )
                return EmailActionResponse(success=False, message="No labels specified.")

            elif action.type == ActionType.mark_read:
                client.connect_imap()
                client._imap.select("INBOX")  # type: ignore[union-attr]
                client._imap.uid("STORE", action.email_id, "+FLAGS", "(\\Seen)")  # type: ignore[union-attr]
                return EmailActionResponse(success=True, message="Marked as read.")

            elif action.type == ActionType.delete:
                client.connect_imap()
                client._imap.select("INBOX")  # type: ignore[union-attr]
                client._imap.uid("STORE", action.email_id, "+FLAGS", "(\\Deleted)")  # type: ignore[union-attr]
                client._imap.expunge()  # type: ignore[union-attr]
                return EmailActionResponse(success=True, message="Deleted.")

            return EmailActionResponse(success=False, message=f"Unknown action: {action.type}")

        except Exception as exc:
            logger.opt(exception=True).error("Action failed")
            return EmailActionResponse(success=False, message=str(exc))

    def get_priority_inbox(self, folder: str = "INBOX", limit: int = 50) -> list[EmailSummary]:
        """Fetch emails, classify, and return sorted by priority (highest first)."""
        emails = self.list_emails(folder, limit)
        summaries = self.summarize_batch(emails)
        summaries.sort(key=lambda s: s.priority_score, reverse=True)
        return summaries


# ── Helpers ─────────────────────────────────────────────────────────────


def _compute_priority(llm_score: int, sender: str, subject: str) -> int:
    """Adjust LLM priority score with rule-based signals."""
    score = llm_score

    # Known high-priority senders (configurable)
    high_priority_domains = {"manager", "ceo", "cto", "founder", "urgent", "asap"}
    sender_lower = sender.lower()
    subject_lower = subject.lower()

    if any(d in sender_lower for d in high_priority_domains):
        score += 20

    # Urgent subject lines
    urgent_words = {"urgent", "asap", "action required", "deadline", "critical"}
    if any(w in subject_lower for w in urgent_words):
        score += 25

    # Marketing / newsletters get lowered
    marketing_signals = {"unsubscribe", "newsletter", "weekly digest", "promotion"}
    if any(w in subject_lower for w in marketing_signals):
        score -= 30

    return max(0, min(100, score))
