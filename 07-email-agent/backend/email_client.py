"""
Email Client — IMAP fetching + SMTP sending.

Supports:
  - Fetching unseen / recent messages
  - Fetching full message details (body, attachments, headers)
  - Sending replies and drafts
  - IMAP folder management (list, move, label)
  - Email threading via References / In-Reply-To headers (RFC 2822)
"""

from __future__ import annotations

import email
import imaplib
import os
import re
import smtplib
from datetime import datetime
from email.header import decode_header
from email.message import EmailMessage as EmailMsg
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, parsedate_to_datetime
from typing import Any, Optional

from dotenv import load_dotenv
from loguru import logger

from .models import AttachmentInfo, EmailAddress, EmailMessage, EmailThread

load_dotenv()

# ── Defaults ────────────────────────────────────────────────────────────

IMAP_HOST = os.getenv("IMAP_HOST", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS", "")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "")


# ── Client ──────────────────────────────────────────────────────────────


class EmailClient:
    """Low-level IMAP / SMTP client wrapper."""

    def __init__(
        self,
        address: str = EMAIL_ADDRESS,
        password: str = EMAIL_PASSWORD,
    ):
        self.address = address
        self.password = password
        self._imap: imaplib.IMAP4_SSL | None = None
        self._smtp: smtplib.SMTP | None = None

    # ── Connection management ───────────────────────────────────────

    def connect_imap(self) -> None:
        """Open an IMAPS connection and log in."""
        if self._imap is not None:
            return
        logger.info("Connecting to IMAP {}:{}", IMAP_HOST, IMAP_PORT)
        self._imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        self._imap.login(self.address, self.password)
        logger.info("IMAP connected.")

    def disconnect_imap(self) -> None:
        if self._imap:
            try:
                self._imap.logout()
            except Exception:
                pass
            self._imap = None

    def connect_smtp(self) -> None:
        """Open an SMTP connection and log in (STARTTLS)."""
        if self._smtp is not None:
            return
        logger.info("Connecting to SMTP {}:{}", SMTP_HOST, SMTP_PORT)
        self._smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
        self._smtp.starttls()
        self._smtp.login(self.address, self.password)
        logger.info("SMTP connected.")

    def disconnect_smtp(self) -> None:
        if self._smtp:
            try:
                self._smtp.quit()
            except Exception:
                pass
            self._smtp = None

    def disconnect(self) -> None:
        self.disconnect_imap()
        self.disconnect_smtp()

    # ── Context manager support ─────────────────────────────────────

    def __enter__(self) -> "EmailClient":
        self.connect_imap()
        self.connect_smtp()
        return self

    def __exit__(self, *args: Any) -> None:
        self.disconnect()

    # ── Fetch messages ──────────────────────────────────────────────

    def fetch_emails(
        self,
        folder: str = "INBOX",
        limit: int = 20,
        unseen_only: bool = False,
    ) -> list[EmailMessage]:
        """Fetch recent emails from *folder*."""
        self.connect_imap()
        assert self._imap is not None

        self._imap.select(folder)

        search_criteria = "UNSEEN" if unseen_only else "ALL"
        _ok, msg_ids = self._imap.search(None, search_criteria)
        ids = msg_ids[0].split() if msg_ids[0] else []
        # Take the most recent *limit* messages
        ids = ids[-limit:]

        messages: list[EmailMessage] = []
        for uid in ids:
            _ok, data = self._imap.fetch(uid, "(RFC822)")
            if data[0] is None:
                continue
            raw_email = data[0][1]
            msg = self._parse_raw_email(uid.decode(), raw_email)
            messages.append(msg)

        # Thread grouping — assign thread_id based on References / In-Reply-To
        self._assign_thread_ids(messages)

        return messages

    def fetch_threads(
        self,
        folder: str = "INBOX",
        limit: int = 50,
    ) -> list[EmailThread]:
        """Fetch emails and group into threads."""
        emails = self.fetch_emails(folder, limit=limit)

        threads: dict[str, list[EmailMessage]] = {}
        for msg in emails:
            tid = msg.thread_id or msg.id
            threads.setdefault(tid, []).append(msg)

        result: list[EmailThread] = []
        for tid, msgs in threads.items():
            msgs.sort(key=lambda m: m.date or "")
            participants = list({m.sender.email for m in msgs})
            result.append(
                EmailThread(
                    thread_id=tid,
                    subject=msgs[0].subject,
                    messages=msgs,
                    latest_date=msgs[-1].date,
                    message_count=len(msgs),
                    participants=participants,
                )
            )
        result.sort(key=lambda t: t.latest_date or "", reverse=True)
        return result

    # ── Send / reply / draft ────────────────────────────────────────

    def send_email(
        self,
        to: list[EmailAddress],
        subject: str,
        body_text: str,
        body_html: str = "",
        cc: list[EmailAddress] | None = None,
        in_reply_to: str | None = None,
        references: list[str] | None = None,
    ) -> str:
        """Send an email via SMTP. Returns the message-id."""
        self.connect_smtp()
        assert self._smtp is not None

        msg = MIMEMultipart("alternative") if body_html else EmailMsg()
        msg["Subject"] = subject
        msg["From"] = formataddr((self.address, self.address))
        msg["To"] = ", ".join(formataddr((a.name, a.email)) for a in to)

        if cc:
            msg["Cc"] = ", ".join(formataddr((a.name, a.email)) for a in cc)

        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = " ".join(references)

        msg.attach(MIMEText(body_text, "plain"))
        if body_html:
            msg.attach(MIMEText(body_html, "html"))

        self._smtp.send_message(msg)
        logger.info("Sent email '{}' to {}", subject, [a.email for a in to])
        return msg["Message-ID"] or ""

    def draft_reply(
        self,
        original: EmailMessage,
        reply_text: str,
    ) -> EmailMessage:
        """Create a reply email message without sending it (draft)."""
        subject = f"Re: {original.subject}" if not original.subject.startswith("Re:") else original.subject

        return EmailMessage(
            id=f"draft-{datetime.utcnow().timestamp()}",
            subject=subject,
            sender=EmailAddress(email=self.address),
            recipients=[original.sender],
            body_text=reply_text,
            in_reply_to=original.id,
            references=original.references + [original.id] if original.id else [],
        )

    # ── Folder / label operations ───────────────────────────────────

    def list_folders(self) -> list[str]:
        """Return a list of available IMAP folders (mailboxes)."""
        self.connect_imap()
        assert self._imap is not None
        _ok, raw = self._imap.list()
        folders: list[str] = []
        for entry in raw:
            match = re.search(r'"/"\s+"(.*)"$', entry.decode())
            if match:
                folders.append(match.group(1))
        return folders

    def move_email(self, email_id: str, destination: str) -> bool:
        """Move *email_id* to *destination* folder."""
        self.connect_imap()
        assert self._imap is not None
        self._imap.select("INBOX")
        try:
            self._imap.uid("COPY", email_id, destination)
            self._imap.uid("STORE", email_id, "+FLAGS", "(\\Deleted)")
            self._imap.expunge()
            logger.info("Moved {} -> {}", email_id, destination)
            return True
        except Exception as exc:
            logger.error("Move failed: {}", exc)
            return False

    def add_labels(self, email_id: str, labels: list[str]) -> bool:
        """Add IMAP flags / keywords as labels."""
        self.connect_imap()
        assert self._imap is not None
        self._imap.select("INBOX")
        flag_str = " ".join(f"\\Flagged" if lbl == "starred" else lbl for lbl in labels)
        try:
            self._imap.uid("STORE", email_id, "+FLAGS", f"({flag_str})")
            return True
        except Exception as exc:
            logger.error("Add labels failed: {}", exc)
            return False

    # ── Internal helpers ────────────────────────────────────────────

    @staticmethod
    def _parse_raw_email(uid: str, raw: bytes) -> EmailMessage:
        """Parse a raw RFC 2822 byte string into an ``EmailMessage``."""
        parsed = email.message_from_bytes(raw)

        def _decode(s: str | None) -> str:
            if not s:
                return ""
            parts = decode_header(s)
            return " ".join(
                p.decode(charset or "utf-8", errors="replace") if isinstance(p, bytes) else p
                for p, charset in parts
            )

        def _addr_list(header: str) -> list[EmailAddress]:
            raw_addrs = parsed.get_all(header, [])
            result: list[EmailAddress] = []
            for hdr in raw_addrs:
                for addr in email.utils.getaddresses([hdr]):
                    result.append(EmailAddress(name=_decode(addr[0]), email=addr[1]))
            return result

        def _body_text() -> str:
            parts: list[str] = []
            if parsed.is_multipart():
                for part in parsed.walk():
                    ct = part.get_content_type()
                    if ct == "text/plain":
                        try:
                            payload = part.get_payload(decode=True) or b""
                            charset = part.get_content_charset() or "utf-8"
                            parts.append(payload.decode(charset, errors="replace"))
                        except Exception:
                            pass
            else:
                try:
                    payload = parsed.get_payload(decode=True) or b""
                    charset = parsed.get_content_charset() or "utf-8"
                    parts.append(payload.decode(charset, errors="replace"))
                except Exception:
                    pass
            return "\n".join(parts)

        def _attachments() -> list[AttachmentInfo]:
            result: list[AttachmentInfo] = []
            if not parsed.is_multipart():
                return result
            for part in parsed.walk():
                if part.get_content_maintype() == "multipart":
                    continue
                filename = part.get_filename()
                if filename:
                    result.append(
                        AttachmentInfo(
                            filename=_decode(filename),
                            mime_type=part.get_content_type(),
                            size_bytes=len(part.get_payload(decode=True) or b""),
                        )
                    )
            return result

        date_str = parsed.get("Date", "")
        date_parsed = None
        try:
            date_parsed = parsedate_to_datetime(date_str).isoformat()
        except Exception:
            date_parsed = date_str

        refs_str = parsed.get("References", "")
        references = [r.strip() for r in refs_str.split() if r.strip()] if refs_str else []

        return EmailMessage(
            id=uid,
            subject=_decode(parsed.get("Subject", "")),
            sender=_addr_list("From")[0] if _addr_list("From") else EmailAddress(),
            recipients=_addr_list("To"),
            cc=_addr_list("Cc"),
            body_text=_body_text(),
            attachments=_attachments(),
            in_reply_to=parsed.get("In-Reply-To"),
            references=references,
            date=date_parsed,
        )

    @staticmethod
    def _assign_thread_ids(messages: list[EmailMessage]) -> None:
        """Assign ``thread_id`` based on References / In-Reply-To per RFC 2822."""
        id_map: dict[str, EmailMessage] = {m.id: m for m in messages}

        for msg in messages:
            if msg.in_reply_to and msg.in_reply_to in id_map:
                parent = id_map[msg.in_reply_to]
                msg.thread_id = parent.thread_id or parent.id
            elif msg.references:
                # Walk references to find the root
                for ref in reversed(msg.references):
                    if ref in id_map:
                        msg.thread_id = id_map[ref].thread_id or id_map[ref].id
                        break
            if not msg.thread_id:
                msg.thread_id = msg.id
