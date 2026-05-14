"""
Simple token-based authentication.
No OAuth – keeps the codebase lean and portfolio-ready.
"""

import hashlib
import secrets
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import User, Session


def hash_password(password: str) -> str:
    """SHA-256 hash of the password."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    """Compare a plain-text password against its stored hash."""
    return hash_password(password) == hashed


def generate_token() -> str:
    """Cryptographically secure random token."""
    return secrets.token_hex(32)


# ---------------------------------------------------------------------------
# Async database helpers
# ---------------------------------------------------------------------------

async def create_user(db: AsyncSession, username: str, email: str, password: str) -> User:
    """Register a new user. Raises on duplicate username/email."""
    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    logger.info("User registered: {}", username)
    return user


async def authenticate_user(db: AsyncSession, username: str, password: str) -> User | None:
    """Verify credentials and return the User if valid."""
    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user and verify_password(password, user.hashed_password):
        return user
    return None


async def create_session(db: AsyncSession, user_id: int) -> Session:
    """Create a new session (token valid for 7 days)."""
    token = generate_token()
    session = Session(
        user_id=user_id,
        token=token,
        expires_at=datetime.utcnow() + timedelta(days=7),
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def get_user_by_token(db: AsyncSession, token: str) -> User | None:
    """Resolve a token to a User if the session is still valid."""
    result = await db.execute(
        select(Session).where(
            Session.token == token,
            Session.expires_at > datetime.utcnow(),
        )
    )
    session = result.scalar_one_or_none()
    if session is None:
        return None
    result = await db.execute(select(User).where(User.id == session.user_id))
    return result.scalar_one_or_none()
