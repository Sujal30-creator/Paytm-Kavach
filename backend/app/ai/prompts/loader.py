"""Version-controlled prompt templates.

Prompts live as files under ``app/ai/prompts/<version>/``. A released version is never edited:
a behavioural change creates a new version directory. Loaded prompts are cached.
"""

import re
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import COMPLAINT_PROMPT_NAMESPACE as COMPLAINT_NAMESPACE
from app.core.config import PROMPTS_DIR

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
NONCE_TOKEN = "{{NONCE}}"
MESSAGE_TOKEN = "{{MESSAGE}}"
REQUIRED_FILES = ("system.md", "text_task.md", "image_task.md")


class PromptError(Exception):
    """A prompt version or template is missing or invalid. Raised at startup, never per request."""


@dataclass(frozen=True)
class PromptSet:
    version: str
    system: str
    text_task: str
    image_task: str


def _read(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromptError(f"prompt template is missing: {path.parent.name}/{path.name}") from None
    if not text.strip():
        raise PromptError(f"prompt template is empty: {path.parent.name}/{path.name}")
    return text


@lru_cache(maxsize=16)
def _load_cached(prompts_dir: Path, version: str) -> PromptSet:
    if not _VERSION_RE.match(version):
        raise PromptError("prompt version is not a valid directory name")
    directory = prompts_dir / version
    if not directory.is_dir():
        raise PromptError(f"prompt version '{version}' does not exist")
    system = _read(directory / "system.md")
    text_task = _read(directory / "text_task.md")
    for token in (NONCE_TOKEN, MESSAGE_TOKEN):
        if token not in text_task:
            raise PromptError(f"text_task.md must contain the {token} placeholder")
    image_task = _read(directory / "image_task.md")
    return PromptSet(version=version, system=system, text_task=text_task, image_task=image_task)


def load_prompts(version: str, prompts_dir: Path | None = None) -> PromptSet:
    """Load and validate a prompt version. Results are cached per directory and version."""
    return _load_cached(Path(prompts_dir or PROMPTS_DIR), version)


def new_nonce() -> str:
    return secrets.token_hex(8)


def render_text_task(prompts: PromptSet, message: str, nonce: str) -> str:
    """Fill the task template. The nonce is substituted first, so message text is never re-scanned.

    The nonce is random per request, so message text cannot forge the closing delimiter.
    """
    rendered = prompts.text_task.replace(NONCE_TOKEN, nonce)
    return rendered.replace(MESSAGE_TOKEN, message)


# ---- complaint prompts ---------------------------------------------------------------------------
# The complaint task has its own namespace (``prompts/complaint/<version>``) and its own loader, so
# analysis prompt versions and their startup validation are untouched.

COMPLAINT_FILES = ("system.md", "draft_task.md")
DRAFT_TOKENS = ("{{LANGUAGE}}", "{{CATEGORY}}", "{{DRAFT_KIND}}", "{{PLACEHOLDERS}}")


@dataclass(frozen=True)
class ComplaintPromptSet:
    version: str
    system: str
    draft_task: str


@lru_cache(maxsize=8)
def _load_complaint_cached(prompts_dir: Path, version: str) -> ComplaintPromptSet:
    if not _VERSION_RE.match(version):
        raise PromptError("complaint prompt version is not a valid directory name")
    directory = prompts_dir / COMPLAINT_NAMESPACE / version
    if not directory.is_dir():
        raise PromptError(f"complaint prompt version '{version}' does not exist")
    system = _read(directory / "system.md")
    task = _read(directory / "draft_task.md")
    for token in DRAFT_TOKENS:
        if token not in task:
            raise PromptError(f"draft_task.md must contain the {token} placeholder")
    return ComplaintPromptSet(version=version, system=system, draft_task=task)


def load_complaint_prompts(version: str, prompts_dir: Path | None = None) -> ComplaintPromptSet:
    """Load and validate a complaint prompt version. Cached per directory and version."""
    return _load_complaint_cached(Path(prompts_dir or PROMPTS_DIR), version)


def render_draft_task(
    prompts: ComplaintPromptSet, *, language: str, category: str, draft_kind: str, placeholders: str
) -> str:
    """Fill the task template with enum values and placeholder names only (no customer text)."""
    rendered = prompts.draft_task
    for token, value in zip(
        DRAFT_TOKENS, (language, category, draft_kind, placeholders), strict=True
    ):
        rendered = rendered.replace(token, value)
    return rendered
