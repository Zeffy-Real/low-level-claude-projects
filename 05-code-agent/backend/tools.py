"""
Sandboxed tools for the AI Code Agent.

Provides safe wrappers around:
  - File read / write / list
  - Shell command execution (sandboxed by timeout & blocklist)
  - Code search via regex
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from loguru import logger

# ── Config ──────────────────────────────────────────────────────────────

BLOCKED_COMMANDS: list[str] = [
    "rm -rf /",
    "rm -rf ~",
    "dd if=",
    ":(){ :|:& };:",  # fork bomb
    "wget ",
    "curl ",
    "nc ",
    "ncat ",
    "mkfs",
    "fdisk",
    "dd",
    "shutdown",
    "reboot",
    "init",
    "poweroff",
    "halt",
]

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


# ── File Tools ──────────────────────────────────────────────────────────


def resolve_path(workspace: str, sub_path: str) -> Path:
    """Resolve *sub_path* relative to *workspace*, preventing directory traversal."""
    root = Path(workspace).resolve(strict=False)
    target = (root / sub_path).resolve()
    if not str(target).startswith(str(root)):
        raise PermissionError(f"Path traversal denied: {sub_path}")
    return target


def read_file(workspace: str, path: str) -> str:
    """Return the text content of *path* within *workspace*."""
    full = resolve_path(workspace, path)
    if not full.exists():
        raise FileNotFoundError(str(full))
    if full.stat().st_size > MAX_FILE_SIZE:
        raise MemoryError(f"File too large (> {MAX_FILE_SIZE // 1024 // 1024} MB)")
    return full.read_text(encoding="utf-8")


def write_file(workspace: str, path: str, content: str) -> None:
    """Write *content* to *path* within *workspace* (creates dirs as needed)."""
    full = resolve_path(workspace, path)
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    logger.info("Wrote {} bytes to {}", len(content), full)


def delete_file(workspace: str, path: str) -> None:
    """Delete a file or empty directory."""
    full = resolve_path(workspace, path)
    if full.is_dir():
        full.rmdir()
    else:
        full.unlink()
    logger.info("Deleted {}", full)


def rename_file(workspace: str, path: str, new_path: str) -> None:
    """Rename / move a file."""
    src = resolve_path(workspace, path)
    dst = resolve_path(workspace, new_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    logger.info("Renamed {} -> {}", src, dst)


def list_files(
    workspace: str,
    sub_path: str = ".",
    ignore_gitignore: bool = True,
) -> list[dict]:
    """Recursively list files under *sub_path*.

    When *ignore_gitignore* is True (default) the function reads .gitignore
    patterns and skips matching entries.
    """
    root = resolve_path(workspace, sub_path)
    if not root.is_dir():
        return [{"path": str(root), "type": "file", "size": root.stat().st_size}]

    ignore_patterns = _load_gitignore(root) if ignore_gitignore else []

    result: list[dict] = []
    for entry in root.rglob("*"):
        rel = entry.relative_to(root).as_posix()
        if _is_ignored(rel, ignore_patterns):
            continue
        result.append(
            {
                "path": rel,
                "type": "dir" if entry.is_dir() else "file",
                "size": entry.stat().st_size if entry.is_file() else 0,
            }
        )
    result.sort(key=lambda x: x["path"])
    return result


# ── Shell Tool (sandboxed) ──────────────────────────────────────────────


def run_shell(
    command: str,
    workspace: str,
    timeout_sec: int = 30,
) -> dict:
    """Execute *command* in a subprocess under *workspace*.

    Returns a dict with keys: exit_code, stdout, stderr.
    Raises ``ValueError`` if the command matches a blocked pattern.
    """
    _check_blocked(command)

    logger.info("Running shell command (timeout={}s): {}", timeout_sec, command)

    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return {"exit_code": -1, "stdout": "", "stderr": f"Command timed out after {timeout_sec}s."}
    except Exception as exc:
        return {"exit_code": -2, "stdout": "", "stderr": str(exc)}

    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout[:100_000],
        "stderr": proc.stderr[:100_000],
    }


# ── Code Search ─────────────────────────────────────────────────────────


def search_code(
    workspace: str,
    pattern: str,
    include: str = "*.py",
    max_results: int = 20,
) -> list[dict]:
    """Search files matching *include* for *pattern* (regex).

    Returns up to ``max_results`` matches, each containing ``file``, ``line``,
    and the matching ``content`` line.
    """
    root = Path(workspace).resolve()
    ignore_patterns = _load_gitignore(root)

    matches: list[dict] = []
    compiled = re.compile(pattern, re.IGNORECASE)

    for path in root.rglob(include):
        rel = path.relative_to(root).as_posix()
        if _is_ignored(rel, ignore_patterns):
            continue
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if compiled.search(line):
                matches.append({"file": rel, "line": lineno, "content": line.strip()})
                if len(matches) >= max_results:
                    return matches
    return matches


# ── Internal helpers ────────────────────────────────────────────────────


def _check_blocked(command: str) -> None:
    """Raise ``ValueError`` if *command* looks dangerous."""
    lower = command.lower().strip()
    for blocked in BLOCKED_COMMANDS:
        if lower.startswith(blocked) or blocked in lower:
            raise ValueError(f"Command blocked for safety: {blocked}")


def _load_gitignore(root: Path) -> list[str]:
    """Read .gitignore patterns from *root* (if exists)."""
    gi = root / ".gitignore"
    if not gi.exists():
        return []
    patterns: list[str] = []
    for line in gi.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            patterns.append(line)
    return patterns


def _is_ignored(rel_path: str, patterns: list[str]) -> bool:
    """Check if *rel_path* matches any gitignore-style *patterns*."""
    for pat in patterns:
        # simple fnmatch-style check
        if pat.endswith("/") and rel_path.startswith(pat):
            return True
        if pat.startswith("/"):
            pat = pat[1:]
        if pat in rel_path or rel_path.startswith(pat):
            return True
    return False
